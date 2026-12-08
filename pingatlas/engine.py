# -*- coding: utf-8 -*-
"""PingEngine：调度线程 + 线程池 + 结果队列。

调度要点（6000+ 容量）：
- heapq 最小堆按 next_due 派发，O(log n)；
- 在途上限 max_inflight：超限主机 next_due 后移（背压），执行器队列恒有界；
- 每台主机最多 1 个在途 ping；
- 结果经 queue.Queue 交 GUI 线程 poll()，跨线程不碰控件。
"""

import heapq
import queue
import threading
import time

from concurrent.futures import ThreadPoolExecutor

from . import pingcmd
from .pingcmd import run_ping_sync


class PingEngine(object):
    """不依赖 Qt 事件循环的引擎（QObject 信号由主窗口自行桥接时也可用）。"""

    def __init__(self, runner=None):
        self._opts = None
        self._runner = runner or run_ping_sync
        self._hosts = []                 # list[HostEntry]
        self._by_key = {}                # key -> entry
        self._heap = []                  # (next_due, seq, key)
        self._seq = 0
        self._inflight = {}              # key -> entry（已派发未完成）
        self._done_queue = queue.Queue() # worker -> 调度线程：(key,)
        self._result_queue = queue.Queue()
        self._running = False
        self._stop = threading.Event()
        self._thread = None
        self._pool = None
        self._lock = threading.Lock()    # 保护 _inflight 计数
        self._deferred = set()           # 当前因背压被延后的主机 key（状态栏“N 台等待”）
        self._reset_count = 0

    # ------------------------------------------------------------ 配置
    def configure(self, opts):
        self._opts = opts
        opts.clamp()

    def set_runner(self, runner):
        self._runner = runner

    # ------------------------------------------------------------ 生命周期
    def start(self, hosts):
        """开始监控。hosts 为 HostEntry 列表（模型中的对象，共享引用）。"""
        self.stop()
        self._opts.clamp()
        self._hosts = [h for h in hosts if h.enabled]
        self._by_key = dict((h.key(), h) for h in self._hosts)
        self._inflight = {}
        self._heap = []
        self._seq = 0
        self._deferred = set()
        self._drain_results()
        now = time.monotonic()
        for h in self._hosts:
            self._push(now, h)
        self._stop.clear()
        self._running = True
        self._pool = ThreadPoolExecutor(max_workers=self._opts.threads)
        self._thread = threading.Thread(target=self._schedule_loop, name="ping-scheduler")
        self._thread.daemon = True
        self._thread.start()

    def stop(self):
        if not self._running and self._thread is None:
            return
        self._running = False
        self._stop.set()
        t = self._thread
        self._thread = None
        if t is not None and t.is_alive():
            t.join(timeout=3)
        pool = self._pool
        self._pool = None
        if pool is not None:
            pool.shutdown(wait=False)
        # 清理在途标志
        for h in self._hosts:
            h.in_flight = False
        self._inflight = {}
        self._drain_results()

    def is_running(self):
        return self._running

    def reset(self):
        """清空在途状态（统计清理由 GUI/模型负责）。"""
        self._reset_count += 1
        for h in self._hosts:
            h.in_flight = False
        self._inflight = {}
        self._drain_results()

    def refresh(self):
        """重新解析 IP 后重排调度（反向 DNS 由主窗口完成后调用）。"""
        now = time.monotonic()
        with self._lock:
            self._heap = []
            self._seq = 0
            for h in self._hosts:
                self._push(now, h)

    def add_hosts(self, entries):
        """运行中增量添加主机（无需停止重启）。返回实际新增数。"""
        now = time.monotonic()
        added = []
        with self._lock:
            for h in entries:
                k = h.key()
                if not k or k in self._by_key:
                    continue
                self._hosts.append(h)
                self._by_key[k] = h
                added.append(h)
                if self._running:
                    self._seq += 1
                    heapq.heappush(self._heap,
                                   (now + self._interval_of(h), self._seq, k))
        return len(added)

    def remove_hosts(self, entries):
        """运行中移除主机：清堆/等待集合；在途结果返回后由调用方忽略。"""
        keys = set(e.key() for e in entries)
        with self._lock:
            self._hosts = [h for h in self._hosts if h.key() not in keys]
            for k in keys:
                self._by_key.pop(k, None)
                self._deferred.discard(k)
            if self._heap:
                self._heap = [t for t in self._heap if t[2] not in keys]
                heapq.heapify(self._heap)

    def hosts(self):
        return list(self._hosts)

    def backlog(self):
        return len(self._deferred)

    # ------------------------------------------------------------ 结果
    def poll(self, limit=2000):
        """GUI 定时器批量取结果：[(entry, PingResult), ...]。"""
        out = []
        try:
            while len(out) < limit:
                item = self._result_queue.get_nowait()
                out.append(item)
        except queue.Empty:
            pass
        return out

    def pending_results(self):
        return self._result_queue.qsize()

    def _drain_results(self):
        while True:
            try:
                self._result_queue.get_nowait()
            except queue.Empty:
                return

    # ------------------------------------------------------------ 调度内部
    def _interval_of(self, entry):
        iv = getattr(entry, "interval_override", None)
        if iv:
            return max(0.5, float(iv))
        return self._opts.interval

    def _push(self, now, entry):
        if entry is None:
            return
        self._seq += 1
        heapq.heappush(self._heap, (now + self._interval_of(entry), self._seq, entry.key()))

    def _schedule_loop(self):
        while not self._stop.is_set():
            now = time.monotonic()
            # 1) 处理 worker 完成通知：清在途、重排 next_due
            try:
                while True:
                    key = self._done_queue.get_nowait()
                    with self._lock:
                        self._inflight.pop(key, None)
                    entry = self._by_key.get(key)
                    if entry is not None:
                        entry.in_flight = False
                        with self._lock:
                            self._seq += 1
                            heapq.heappush(self._heap,
                                           (now + self._interval_of(entry),
                                            self._seq, key))
            except queue.Empty:
                pass
            # 2) 派发到期主机
            while self._heap and self._heap[0][0] <= now:
                with self._lock:
                    if not self._heap or self._heap[0][0] > now:
                        break
                    due, _seq, key = heapq.heappop(self._heap)
                if self._stop.is_set():
                    break
                entry = self._by_key.get(key)
                if entry is None or not entry.enabled:
                    self._deferred.discard(key)
                    continue
                with self._lock:
                    if key in self._inflight:
                        # 单主机最多 1 个在途：跳过本次
                        self._seq += 1
                        heapq.heappush(self._heap, (now + self._interval_of(entry),
                                                    self._seq, key))
                        continue
                    if len(self._inflight) >= self._opts.max_inflight:
                        # 背压：next_due 后移，计入等待集合
                        self._deferred.add(key)
                        self._seq += 1
                        heapq.heappush(self._heap, (now + self._interval_of(entry),
                                                    self._seq, key))
                        continue
                    self._inflight[key] = entry
                self._deferred.discard(key)
                entry.in_flight = True
                self._pool.submit(self._worker, entry)
            self._stop.wait(0.05)

    def _worker(self, entry):
        key = entry.key()
        try:
            result = self._runner(entry.host, self._opts)
        except Exception as e:  # 兜底：runner 异常不使线程池崩溃
            result = pingcmd.PingResult(pingcmd.STATUS_ERROR,
                                        message=u"执行错误: %s" % e)
        self._result_queue.put((entry, result))
        self._done_queue.put(key)