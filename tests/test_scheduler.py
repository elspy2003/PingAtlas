# -*- coding: utf-8 -*-
"""调度测试（用假 runner，不真 ping）：派发、背压、单主机在途去重、批量插入、总量裁剪。"""

import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from tests.conftest_app import get_app  # noqa: F401
from pingatlas.engine import PingEngine
from pingatlas.models import (HostEntry, PingOptions, HostTableModel,
                                 COLUMN_IDS)
from pingatlas.pingcmd import PingResult, STATUS_SUCCESS


def _ok_result(rtt=1.0):
    return PingResult(STATUS_SUCCESS, rtt=rtt, ttl=64, reply_ip="10.0.0.1",
                      sent_at=time.time())


class FakeRunner(object):
    """可配置时延的假 runner，记录并发与每主机并发。"""

    def __init__(self, delay=0.0):
        self.delay = delay
        self.lock = threading.Lock()
        self.current = 0
        self.max_current = 0
        self.per_host = {}
        self.per_host_max = {}
        self.count = 0

    def __call__(self, host, opts):
        with self.lock:
            self.current += 1
            self.count += 1
            self.max_current = max(self.max_current, self.current)
            self.per_host[host] = self.per_host.get(host, 0) + 1
            self.per_host_max[host] = max(self.per_host_max.get(host, 0),
                                          self.per_host[host])
        try:
            if self.delay:
                time.sleep(self.delay)
            return _ok_result()
        finally:
            with self.lock:
                self.current -= 1
                self.per_host[host] -= 1


class TestScheduler(unittest.TestCase):
    def _opts(self, **kw):
        o = PingOptions()
        o.interval = kw.pop("interval", 0.5)
        o.threads = kw.pop("threads", 32)
        o.max_inflight = kw.pop("max_inflight", 256)
        for k, v in kw.items():
            setattr(o, k, v)
        o.clamp()
        return o

    def test_dispatch_and_poll(self):
        runner = FakeRunner()
        eng = PingEngine(runner=runner)
        eng.configure(self._opts(interval=0.5))
        hosts = [HostEntry("h%d" % i) for i in range(5)]
        eng.start(hosts)
        time.sleep(1.6)
        results = eng.poll()
        eng.stop()
        self.assertGreaterEqual(len(results), 5)
        for entry, res in results:
            self.assertEqual(res.status, STATUS_SUCCESS)
            self.assertFalse(entry.in_flight)

    def test_max_inflight_backpressure(self):
        runner = FakeRunner(delay=0.4)
        eng = PingEngine(runner=runner)
        eng.configure(self._opts(interval=0.5, max_inflight=3))
        hosts = [HostEntry("h%d" % i) for i in range(12)]
        eng.start(hosts)
        time.sleep(2.5)
        eng.stop()
        self.assertLessEqual(runner.max_current, 3,
                             "在途超过上限: %d" % runner.max_current)

    def test_single_inflight_per_host(self):
        runner = FakeRunner(delay=1.0)
        eng = PingEngine(runner=runner)
        eng.configure(self._opts(interval=0.5, threads=64))
        hosts = [HostEntry("h%d" % i) for i in range(6)]
        eng.start(hosts)
        time.sleep(3.0)
        eng.stop()
        for host, mx in runner.per_host_max.items():
            self.assertLessEqual(mx, 1,
                                 "主机 %s 出现多个在途: %d" % (host, mx))

    def test_backlog_reported(self):
        runner = FakeRunner(delay=0.5)
        eng = PingEngine(runner=runner)
        eng.configure(self._opts(interval=0.5, max_inflight=2))
        hosts = [HostEntry("h%d" % i) for i in range(10)]
        eng.start(hosts)
        seen_backlog = 0
        t_end = time.time() + 2.0
        while time.time() < t_end:
            seen_backlog = max(seen_backlog, eng.backlog())
            time.sleep(0.1)
        eng.stop()
        self.assertGreater(seen_backlog, 0, u"背压时状态栏应报告等待数")

    def test_interval_override(self):
        runner = FakeRunner()
        eng = PingEngine(runner=runner)
        eng.configure(self._opts(interval=2.0))
        fast = HostEntry("fast")
        fast.interval_override = 0.5
        slow = HostEntry("slow")
        eng.start([fast, slow])
        time.sleep(2.2)
        results = eng.poll()
        eng.stop()
        fast_n = sum(1 for e, _r in results if e.host == "fast")
        slow_n = sum(1 for e, _r in results if e.host == "slow")
        self.assertGreater(fast_n, slow_n)

    def test_stop_clears_inflight(self):
        runner = FakeRunner(delay=2.0)
        eng = PingEngine(runner=runner)
        eng.configure(self._opts())
        hosts = [HostEntry("h%d" % i) for i in range(4)]
        eng.start(hosts)
        time.sleep(0.5)
        eng.stop()
        for h in hosts:
            self.assertFalse(h.in_flight)

    def test_incremental_add_while_running(self):
        # 运行中新增主机立即生效（无需停止重启）
        runner = FakeRunner()
        eng = PingEngine(runner=runner)
        eng.configure(self._opts(interval=0.5))
        hosts = [HostEntry("a"), HostEntry("b")]
        eng.start(hosts)
        time.sleep(1.2)
        eng.poll()
        extra = [HostEntry("c"), HostEntry("d")]
        n = eng.add_hosts(extra)
        self.assertEqual(n, 2)
        time.sleep(1.5)
        results = eng.poll()
        eng.stop()
        keys = set(e.host for e, _r in results)
        self.assertIn("c", keys)
        self.assertIn("d", keys)
        # 重复添加被忽略
        self.assertEqual(eng.add_hosts([HostEntry("c")]), 0)

    def test_incremental_remove_while_running(self):
        runner = FakeRunner()
        eng = PingEngine(runner=runner)
        eng.configure(self._opts(interval=0.5))
        hosts = [HostEntry("a"), HostEntry("b"), HostEntry("c")]
        eng.start(hosts)
        time.sleep(1.0)
        eng.poll()          # 排空首轮结果，避免移除前已入队的结果干扰断言
        eng.remove_hosts([HostEntry("c")])
        time.sleep(1.2)
        results = eng.poll()
        eng.stop()
        keys = set(e.host for e, _r in results)
        self.assertNotIn("c", keys)
        self.assertIn("a", keys)


class TestSyncTargetList(unittest.TestCase):
    """Ping 选项全量同步：增/删/描述（反馈#5）。"""

    def setUp(self):
        get_app()
        import tempfile
        from pingatlas.config import ConfigStore
        from pingatlas.mainwindow import MainWindow
        self.tmp = os.path.join(tempfile.mkdtemp(prefix="piv-sync-"), "c.json")
        self.win = MainWindow(ConfigStore(self.tmp))
        self.win.opts.sound_fail = False

    def tearDown(self):
        self.win.opts.confirm_on_close = False
        self.win.opts.show_tray = False
        self.win._closing = True
        self.win.close()

    def test_sync_add_remove_desc(self):
        from pingatlas.models import HostEntry
        e1 = HostEntry("a.test", u"旧描述")
        e2 = HostEntry("b.test")
        e3 = HostEntry("c.test")
        self.win.model.add_hosts([e1, e2, e3])
        # 对话框列表：删 b、留 a（改描述）、留 c、加 d
        self.win._sync_target_list(
            [("a.test", u"新描述"), ("c.test", ""), ("d.test", u"新增")])
        keys = sorted(e.key() for e in self.win.model.entries())
        self.assertEqual(keys, ["a.test", "c.test", "d.test"])
        a = self.win.model.index_of(self.win.model.entries()[0])
        self.assertEqual(self.win.model.entry_at(a).desc, u"新描述")
        # 空列表 = 清空
        self.win._sync_target_list([])
        self.assertEqual(self.win.model.rowCount(), 0)


class TestModelBatch(unittest.TestCase):
    def test_batch_insert_6000(self):
        get_app()
        m = HostTableModel()
        entries = [HostEntry("h%05d" % i) for i in range(6000)]
        # 批内重复
        entries.append(HostEntry("h00000"))
        n = m.add_hosts(entries)
        self.assertEqual(n, 6000)
        self.assertEqual(m.rowCount(), 6000)
        # 重复添加被去重
        n2 = m.add_hosts([HostEntry("h00000"), HostEntry("new1")])
        self.assertEqual(n2, 1)
        self.assertEqual(m.rowCount(), 6001)

    def test_global_detail_trim(self):
        # 全局明细总量上限裁剪（借 MainWindow 的逻辑路径，独立验证算法）
        get_app()
        from pingatlas.mainwindow import MainWindow
        import tempfile
        from pingatlas.config import ConfigStore
        tmp = os.path.join(tempfile.mkdtemp(prefix="piv-trim-"), "config.json")
        win = MainWindow(ConfigStore(tmp))
        win.opts.global_detail_limit = 5000
        win.opts.sound_fail = False
        entries = []
        for i in range(100):
            e = HostEntry("h%d" % i)
            for _ in range(100):
                e.record(_ok_result())
            entries.append(e)
        win.model.add_hosts(entries)
        win._trim_global_details()
        total = sum(len(e.history) for e in entries)
        self.assertLessEqual(total, 5100)   # 允许最后一轮的少量超出
        win.close()


if __name__ == "__main__":
    unittest.main()