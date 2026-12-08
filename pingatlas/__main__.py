# -*- coding: utf-8 -*-
"""入口：argparse 分发（正常启动 / --selftest / --stress / --screenshot 等）。"""

import argparse
import os
import random
import sys
import tempfile
import time

from . import __version__


def parse_args(argv=None):
    ap = argparse.ArgumentParser(prog="pingatlas",
                                 description=u"PingAtlas · 网络连通性监视")
    ap.add_argument("--config", default=None, help="配置文件路径")
    ap.add_argument("--selftest", action="store_true",
                    help=u"离屏自检：构造窗口、注入假数据、断言并输出预览图")
    ap.add_argument("--screenshot", default=None, metavar="DIR",
                    help=u"自检预览图输出目录")
    ap.add_argument("--platform", default=None,
                    help=u"自检 Qt 平台（默认 offscreen；预览图无文字时可用 windows）")
    ap.add_argument("--stress", type=int, default=0, metavar="N",
                    help=u"压力测试：注入 N 台主机的假结果")
    ap.add_argument("--rate", type=int, default=1000, metavar="R",
                    help=u"压力测试每秒结果数（默认 1000）")
    ap.add_argument("--minimized", action="store_true", help=u"启动时最小化")
    ap.add_argument("--version", action="store_true", help=u"打印版本并退出")
    return ap.parse_args(argv)


# ---------------------------------------------------------------- 正常启动

def run_normal(args):
    from PyQt5.QtWidgets import QApplication
    from .app import (SingleInstance, setup_hidpi, install_exception_hook,
                      apply_platform_env)
    from .theme import apply_theme
    from .config import ConfigStore
    from .models import PingOptions
    from .mainwindow import MainWindow

    apply_platform_env()
    setup_hidpi()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("PingAtlas")
    app.setApplicationVersion(__version__)
    install_exception_hook(app)

    guard = SingleInstance()
    if not guard.acquire():
        return 0    # 已有实例在运行

    config = ConfigStore(args.config)
    config.load()
    opts = _options_from_config(config)
    palette_name = opts.theme
    apply_theme(app, palette_name)

    win = MainWindow(config, opts)
    guard.window = win
    win.restore_geometry()
    if args.minimized:
        win.hide()
    else:
        win.show()
    rc = app.exec_()
    guard.release()
    return rc


def _options_from_config(config):
    from .models import PingOptions
    opts = PingOptions()
    for k, v in config.options().items():
        if hasattr(opts, k):
            setattr(opts, k, v)
    opts.clamp()
    return opts


# ---------------------------------------------------------------- 自检

def _fake_result(status, rtt=None, ttl=None, reply_ip="10.0.0.1"):
    from .pingcmd import PingResult
    return PingResult(status, rtt=rtt, ttl=ttl, reply_ip=reply_ip,
                      sent_at=time.time(), message="")


def run_selftest(args):
    if args.platform:
        os.environ["QT_QPA_PLATFORM"] = args.platform
    else:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt5.QtWidgets import QApplication
    from .theme import apply_theme
    from .config import ConfigStore
    from .mainwindow import MainWindow
    from .pingcmd import (STATUS_SUCCESS, STATUS_TIMEOUT, STATUS_UNREACHABLE,
                          STATUS_DNS_FAIL)
    from .models import HostEntry
    from .dialogs import PingOptionsDialog, AdvancedOptionsDialog

    # 隔离配置：临时空配置，断言不受用户真实 config 影响（v2）
    tmpdir = tempfile.mkdtemp(prefix="pingatlas-selftest-")
    cfg_path = os.path.join(tmpdir, "config.json")
    shot_dir = args.screenshot or os.path.join(tmpdir, "shots")
    os.makedirs(shot_dir, exist_ok=True)

    app = QApplication(sys.argv[:1])
    apply_theme(app, "dark")
    config = ConfigStore(cfg_path)
    config.load()
    win = MainWindow(config)
    win.resize(1080, 680)
    win.show()
    app.processEvents()

    # 注入 16 台主机：8 成功 / 4 失败（2 超时+1 不可达+1 DNS）/ 3 未Ping / 1 在途
    hosts = []
    for i in range(16):
        hosts.append(HostEntry(u"host-%02d" % (i + 1), u"测试主机%d" % (i + 1)))
    win.model.add_hosts(hosts)
    results = []
    for i, e in enumerate(hosts[:8]):
        results.append((e, _fake_result(STATUS_SUCCESS, rtt=1.5 + i, ttl=64,
                                        reply_ip="10.0.0.%d" % (i + 1))))
    for i, e in enumerate(hosts[8:10]):
        results.append((e, _fake_result(STATUS_TIMEOUT)))
    results.append((hosts[10], _fake_result(STATUS_UNREACHABLE)))
    results.append((hosts[11], _fake_result(STATUS_DNS_FAIL)))
    hosts[12].in_flight = True
    win.apply_results(results)
    win._on_ui_tick()
    app.processEvents()

    # ---- 断言 ----
    counts = {"success": 0, "fail": 0, "unpinged": 0, "inflight": 0}
    from .models import category_of
    for e in hosts:
        counts[category_of(e)] += 1
    assert counts == {"success": 8, "fail": 4, "unpinged": 3, "inflight": 1}, counts
    assert win.model.rowCount() == 16

    # 主表状态列不显示“Ping中”（R5：与 last_status 解耦）
    row_inflight = win.model.index_of(hosts[12])
    from PyQt5.QtCore import Qt
    status_col = win.model.column_order().index("status")
    idx = win.model.index(row_inflight, status_col)
    assert win.model.data(idx, Qt.DisplayRole) == u"未Ping", \
        win.model.data(idx, Qt.DisplayRole)

    win.grab().save(os.path.join(shot_dir, "01-主界面.png"))

    # 筛选“失败”→ 4 行
    win.chipbar.set_selected(["fail"])
    win._on_filter_statuses(["fail"])
    app.processEvents()
    assert win.proxy.rowCount() == 4, win.proxy.rowCount()
    win.grab().save(os.path.join(shot_dir, "02-筛选生效.png"))

    # 多选并集：失败 + 未Ping = 7
    win.chipbar.set_selected(["fail", "unpinged"])
    win._on_filter_statuses(["fail", "unpinged"])
    app.processEvents()
    assert win.proxy.rowCount() == 7, win.proxy.rowCount()
    win.chipbar.clear_filters()
    win._on_filter_statuses([])

    # 搜索
    win.proxy.set_search_text("host-1")
    app.processEvents()
    # "host-1" 子串命中：host-10..host-16 共 7 台（host-01 不含该子串）
    assert win.proxy.rowCount() == 7, win.proxy.rowCount()
    win.proxy.set_search_text("")

    # 对话框预览
    dlg1 = PingOptionsDialog(win.opts, win.model.entries(), win)
    dlg1.grab().save(os.path.join(shot_dir, "03-Ping选项.png"))
    dlg1.close()
    dlg2 = AdvancedOptionsDialog(win.opts, win)
    dlg2.grab().save(os.path.join(shot_dir, "04-高级选项.png"))
    dlg2.close()

    # 明细颜色（R6）：成功行圆点 + 状态列同色
    win.view.selectRow(0)
    app.processEvents()
    assert win.detail_model.rowCount() >= 1

    print(u"自检通过：chip 计数/筛选并集/搜索/状态列解耦/明细 全部断言 OK")
    print(u"预览图目录：%s" % shot_dir)
    win.opts.confirm_on_close = False
    win.opts.show_tray = False
    win._closing = True          # 直接关闭，避免模态确认框阻塞
    win.close()
    return 0


# ---------------------------------------------------------------- 压力测试

def run_stress(args):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import queue as _queue
    import threading
    from PyQt5.QtCore import QTimer
    from PyQt5.QtWidgets import QApplication
    from .theme import apply_theme
    from .config import ConfigStore
    from .mainwindow import MainWindow
    from .models import HostEntry, category_of
    from .pingcmd import PingResult, STATUS_SUCCESS, STATUS_TIMEOUT

    n = args.stress
    rate = max(1, args.rate)
    tmpdir = tempfile.mkdtemp(prefix="pingatlas-stress-")
    app = QApplication(sys.argv[:1])
    apply_theme(app, "dark")
    config = ConfigStore(os.path.join(tmpdir, "config.json"))
    config.load()
    win = MainWindow(config)
    win.opts.sound_fail = False
    win.resize(1280, 720)
    win.show()

    # 负载：n 台主机，含重复描述/超长描述边界用例
    hosts = []
    for i in range(n):
        desc = u"负载主机%d" % i
        if i % 1000 == 999:
            desc = u"超长描述" * 60
        hosts.append(HostEntry(u"stress-%05d" % i, desc))
    t0 = time.time()
    added = win.model.add_hosts(hosts)
    load_time = time.time() - t0
    assert added == n, (added, n)

    # 假结果生成线程（GUI 线程外）
    q = _queue.Queue()
    stop = threading.Event()
    rnd = random.Random(42)
    gen_count = [0]

    def generator():
        # Windows 系统定时器分辨率 ~15.6ms，逐条 wait 不可行；
        # 改为按“已用时间 × rate”自适应补量，切片等待摊销开销。
        i = 0
        produced = 0
        t_start = time.monotonic()
        next_slice = t_start + 0.02
        while not stop.is_set():
            target = int(rate * (time.monotonic() - t_start))
            while produced < target:
                e = hosts[i % n]
                i += 1
                status = STATUS_SUCCESS if rnd.random() < 0.85 else STATUS_TIMEOUT
                res = PingResult(
                    status,
                    rtt=rnd.uniform(0.5, 30.0) if status == STATUS_SUCCESS else None,
                    ttl=64 if status == STATUS_SUCCESS else None,
                    reply_ip="10.%d.%d.%d" % (i % 250, (i // 250) % 250, i % 251)
                    if status == STATUS_SUCCESS else "",
                    sent_at=time.time())
                q.put((e, res))
                produced += 1
            gen_count[0] = produced
            now = time.monotonic()
            if now < next_slice:
                stop.wait(next_slice - now)
            next_slice = time.monotonic() + 0.02

    gen = threading.Thread(target=generator, daemon=True)
    gen.start()

    # UI 延迟探针：50ms 周期，记录事件循环滞后
    lags = []
    last = [time.monotonic()]

    def probe():
        now = time.monotonic()
        lags.append((now - last[0]) * 1000.0 - 50.0)
        last[0] = now

    probe_timer = QTimer()
    probe_timer.setInterval(50)
    probe_timer.timeout.connect(probe)
    probe_timer.start()

    # 结果注入（GUI 线程，100ms 批量）
    injected = [0]

    def inject():
        batch = []
        while len(batch) < 4000:
            try:
                batch.append(q.get_nowait())
            except _queue.Empty:
                break
        if batch:
            win.apply_results(batch)
            injected[0] += len(batch)
        win._on_ui_tick()

    inject_timer = QTimer()
    inject_timer.setInterval(100)
    inject_timer.timeout.connect(inject)
    inject_timer.start()

    duration = 10.0
    t_start = time.time()
    while time.time() - t_start < duration:
        app.processEvents()
        time.sleep(0.01)

    stop.set()
    gen.join(timeout=3)
    probe_timer.stop()
    inject_timer.stop()

    # ---- 断言 ----
    print(u"诊断：生成 %d 条 / 注入 %d 条 / 队列剩余 %d" %
          (gen_count[0], injected[0], q.qsize()))
    counts = {"success": 0, "fail": 0, "unpinged": 0, "inflight": 0}
    for e in hosts:
        counts[category_of(e)] += 1
    assert sum(counts.values()) == n, counts
    assert counts["success"] + counts["fail"] == n, \
        u"所有主机都应已收到至少一个结果: %s" % counts
    assert injected[0] > rate * duration * 0.5, \
        u"注入量过低: %d" % injected[0]

    lags.sort()
    p99 = lags[int(len(lags) * 0.99)] if lags else 0.0
    max_lag = lags[-1] if lags else 0.0
    print(u"压力测试通过：%d 台 / 目标 %d 结果每秒 / 实际注入 %d 条" %
          (n, rate, injected[0]))
    print(u"  批量载入耗时 %.2fs；UI 探针延迟 p99=%.1fms max=%.1fms（断言 <200ms）" %
          (load_time, p99, max_lag))
    assert max_lag < 200.0, u"UI 延迟超标: %.1fms" % max_lag
    print(u"  chip 计数: %s" % counts)
    win.opts.confirm_on_close = False
    win.opts.show_tray = False
    win._closing = True
    win.close()
    return 0


# ---------------------------------------------------------------- main

def main(argv=None):
    args = parse_args(argv)
    if args.version:
        print(__version__)
        return 0
    if args.selftest:
        return run_selftest(args)
    if args.stress:
        return run_stress(args)
    return run_normal(args)


if __name__ == "__main__":
    sys.exit(main())