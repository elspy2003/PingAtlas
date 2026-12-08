# -*- coding: utf-8 -*-
"""筛选测试：单状态、并集、空集=全部、搜索 AND、计数、in_flight 解耦。"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from tests.conftest_app import get_app  # noqa: F401
from PyQt5.QtCore import Qt
from pingatlas.models import (HostEntry, HostTableModel, FilterProxyModel,
                                 category_of, CATEGORY_TEXT)
from pingatlas.pingcmd import (PingResult, STATUS_SUCCESS, STATUS_TIMEOUT,
                                  STATUS_UNPINGED)

get_app()


class TestFilter(unittest.TestCase):
    def _setup(self):
        self.model = HostTableModel()
        self.entries = []
        for i in range(10):
            e = HostEntry("host-%02d" % i, u"描述%d" % i, ip="10.0.0.%d" % i)
            self.entries.append(e)
        self.model.add_hosts(self.entries)
        self.proxy = FilterProxyModel()
        self.proxy.setSourceModel(self.model)
        return self.entries

    def test_empty_filter_shows_all(self):
        self._setup()
        self.assertEqual(self.proxy.rowCount(), 10)

    def test_single_status(self):
        es = self._setup()
        es[0].record(PingResult(STATUS_SUCCESS, rtt=1, ttl=64, reply_ip="x",
                                sent_at=0))
        es[1].record(PingResult(STATUS_SUCCESS, rtt=1, ttl=64, reply_ip="x",
                                sent_at=0))
        es[2].record(PingResult(STATUS_TIMEOUT, sent_at=0))
        self.proxy.set_status_filter({"success"})
        self.assertEqual(self.proxy.rowCount(), 2)
        self.proxy.set_status_filter({"fail"})
        self.assertEqual(self.proxy.rowCount(), 1)

    def test_union_multiple(self):
        es = self._setup()
        es[0].record(PingResult(STATUS_SUCCESS, rtt=1, sent_at=0))
        es[1].record(PingResult(STATUS_TIMEOUT, sent_at=0))
        # 并集：成功 + 失败 = 2；未Ping = 8
        self.proxy.set_status_filter({"success", "fail"})
        self.assertEqual(self.proxy.rowCount(), 2)
        self.proxy.set_status_filter({"unpinged"})
        self.assertEqual(self.proxy.rowCount(), 8)

    def test_search_and_filter(self):
        es = self._setup()
        es[0].record(PingResult(STATUS_SUCCESS, rtt=1, sent_at=0))
        self.proxy.set_status_filter({"success"})
        self.proxy.set_search_text("host-0")
        # host-00 是成功；host-01..09 未成功 → 只有 1 行
        self.assertEqual(self.proxy.rowCount(), 1)

    def test_inflight_decoupled(self):
        # v2/R5：在途主机按“Ping中”计数/筛选，last_status 不受影响
        es = self._setup()
        es[0].record(PingResult(STATUS_SUCCESS, rtt=1, sent_at=0))
        es[1].in_flight = True
        self.assertEqual(category_of(es[1]), "inflight")
        self.assertEqual(es[1].last_status, STATUS_UNPINGED)
        # R26：Ping中筛选以监视状态为准；运行期=全部启用主机
        self.proxy.set_monitor_running(True)
        self.proxy.set_status_filter({"inflight"})
        self.assertEqual(self.proxy.rowCount(), 10)
        self.proxy.set_status_filter({"unpinged"})
        self.assertEqual(self.proxy.rowCount(), 8)   # 10 - 1成功 - 1在途
        # 主表状态列仍显示上次已完成结果
        row = self.model.index_of(es[1])
        col = self.model.column_order().index("status")
        text = self.model.data(self.model.index(row, col), Qt.DisplayRole)
        self.assertEqual(text, u"未Ping")

    def test_hidden_rows_still_update(self):
        # 筛选只影响显示：隐藏行继续 record
        es = self._setup()
        self.proxy.set_status_filter({"success"})
        es[5].record(PingResult(STATUS_TIMEOUT, sent_at=0))
        self.assertEqual(self.proxy.rowCount(), 0)
        self.assertEqual(es[5].fail, 1)

    def test_counts(self):
        es = self._setup()
        es[0].record(PingResult(STATUS_SUCCESS, rtt=1, sent_at=0))
        es[1].record(PingResult(STATUS_TIMEOUT, sent_at=0))
        es[2].in_flight = True
        counts = {"success": 0, "fail": 0, "unpinged": 0, "inflight": 0}
        for e in es:
            counts[category_of(e)] += 1
        self.assertEqual(counts, {"success": 1, "fail": 1,
                                  "unpinged": 7, "inflight": 1})


class TestInflightSemantics(unittest.TestCase):
    """v2.3/R16-R17：成功在途不显 Ping中；失败在途仍显 Ping中 且入失败筛选。"""

    def _setup(self):
        model = HostTableModel()
        entries = [HostEntry("h%d" % i) for i in range(3)]
        model.add_hosts(entries)
        proxy = FilterProxyModel()
        proxy.setSourceModel(model)
        return model, entries, proxy

    def test_success_inflight_stays_success(self):
        _m, es, proxy = self._setup()
        es[0].record(PingResult(STATUS_SUCCESS, rtt=1, sent_at=0))
        es[0].in_flight = True
        self.assertEqual(category_of(es[0]), "success")
        proxy.set_status_filter({"success"})
        self.assertEqual(proxy.rowCount(), 1)
        # R26：运行期 Ping中筛选=全部启用主机（含成功在途）
        proxy.set_monitor_running(True)
        proxy.set_status_filter({"inflight"})
        self.assertEqual(proxy.rowCount(), 3)

    def test_fail_inflight_in_fail_and_inflight(self):
        _m, es, proxy = self._setup()
        es[0].record(PingResult(STATUS_TIMEOUT, sent_at=0))
        es[0].in_flight = True
        self.assertEqual(category_of(es[0]), "inflight")
        proxy.set_status_filter({"fail"})
        self.assertEqual(proxy.rowCount(), 1)   # 上次失败且在途 → 入失败筛选
        proxy.set_monitor_running(True)
        proxy.set_status_filter({"inflight"})
        self.assertEqual(proxy.rowCount(), 3)   # 运行期=全部启用主机
        proxy.set_status_filter({"success"})
        self.assertEqual(proxy.rowCount(), 0)

    def test_stopped_inflight_empty(self):
        # R26：停止后无主机在 ping → Ping中筛选为空
        _m, es, proxy = self._setup()
        es[0].in_flight = True
        proxy.set_monitor_running(False)
        proxy.set_status_filter({"inflight"})
        self.assertEqual(proxy.rowCount(), 0)
        proxy.set_monitor_running(True)
        self.assertEqual(proxy.rowCount(), 3)   # 运行期=全部启用主机

    def test_unpinged_inflight_only_inflight(self):
        _m, es, proxy = self._setup()
        es[0].in_flight = True
        self.assertEqual(category_of(es[0]), "inflight")
        proxy.set_status_filter({"fail"})
        self.assertEqual(proxy.rowCount(), 0)


class TestLegendAndTitles(unittest.TestCase):
    """v2.3：详情 RTT 列改名“响应时间”；筛选 chip 图例化（圆点图标）。"""

    def test_detail_rtt_column_rename(self):
        from pingatlas.models import DETAIL_COLUMNS
        self.assertEqual(DETAIL_COLUMNS[2][0], "rtt")
        self.assertEqual(DETAIL_COLUMNS[2][1], u"响应时间")

    def test_chip_legend_icons(self):
        # R27：纯图例 chip——只留圆点图标，类别名进 tooltip，无文字
        from pingatlas.widgets import FilterChipBar, CHIP_KINDS
        bar = FilterChipBar()
        for kind in CHIP_KINDS:
            btn = bar._chips[kind]
            self.assertFalse(btn.icon().isNull())
            self.assertEqual(btn.text(), "")
            self.assertEqual(btn.toolTip(), CATEGORY_TEXT[kind])
        # 清空按钮：× 图标，无文字
        self.assertFalse(bar.btn_clear.icon().isNull())
        self.assertEqual(bar.btn_clear.text(), "")
        self.assertEqual(bar.btn_clear.toolTip(), u"清空筛选")


class TestColumnSort(unittest.TestCase):
    """v2.2：点击表头按该列排序（数值列按数值，而非一律主机名）。"""

    def _setup(self):
        model = HostTableModel()
        names = ["b", "a", "c", "d"]
        entries = [HostEntry(n) for n in names]
        model.add_hosts(entries)
        entries[0].record(PingResult(STATUS_SUCCESS, rtt=5, sent_at=100))
        entries[1].record(PingResult(STATUS_SUCCESS, rtt=9, sent_at=100))
        entries[2].record(PingResult(STATUS_SUCCESS, rtt=1, sent_at=100))
        proxy = FilterProxyModel()
        proxy.setSourceModel(model)
        return model, entries, proxy

    def _hosts(self, proxy):
        out = []
        for r in range(proxy.rowCount()):
            src = proxy.mapToSource(proxy.index(r, 0))
            out.append(proxy.sourceModel().entry_at(src.row()).host)
        return out

    def _col(self, model, cid):
        return model.column_order().index(cid)

    def test_sort_success_ascending(self):
        model, entries, proxy = self._setup()
        entries[0].success = 3
        entries[1].success = 1
        entries[2].success = 2
        proxy.sort(self._col(model, "success"), Qt.AscendingOrder)
        # a=1, c=2, b=3, d=0(未Ping 排前) → d, a, c, b
        self.assertEqual(self._hosts(proxy), ["d", "a", "c", "b"])

    def test_sort_rtt_descending(self):
        model, entries, proxy = self._setup()
        proxy.sort(self._col(model, "last_rtt"), Qt.DescendingOrder)
        # rtt: b=5, a=9, c=1, d=None → a, b, c, d
        self.assertEqual(self._hosts(proxy), ["a", "b", "c", "d"])

    def test_sort_host_text(self):
        model, entries, proxy = self._setup()
        proxy.sort(self._col(model, "host"), Qt.AscendingOrder)
        self.assertEqual(self._hosts(proxy), ["a", "b", "c", "d"])


class TestDetailOrder(unittest.TestCase):
    """v2.2：详情倒序（最新在第 0 行），deque 溢出后行数不膨胀。"""

    def test_newest_first(self):
        from pingatlas.models import DetailLogModel
        e = HostEntry("h1")
        e.record(PingResult(STATUS_SUCCESS, rtt=1, sent_at=1))
        e.record(PingResult(STATUS_SUCCESS, rtt=2, sent_at=2))
        m = DetailLogModel()
        m.set_entry(e)
        self.assertEqual(m.rowCount(), 2)
        # 第 0 行 = 最新（rtt 列：2 ms），第 1 行 = 旧（1 ms）
        self.assertEqual(m.data(m.index(0, 2), Qt.DisplayRole), u"2 ms")
        self.assertEqual(m.data(m.index(1, 2), Qt.DisplayRole), u"1 ms")
        # 新增一条 → 插到第 0 行，旧行不下移
        e.record(PingResult(STATUS_SUCCESS, rtt=3, sent_at=3))
        m.append_record(e.history[-1])
        self.assertEqual(m.rowCount(), 3)
        self.assertEqual(m.data(m.index(0, 2), Qt.DisplayRole), u"3 ms")
        self.assertEqual(m.data(m.index(2, 2), Qt.DisplayRole), u"1 ms")

    def test_overflow_layout(self):
        from pingatlas.models import DetailLogModel
        e = HostEntry("h1")
        m = DetailLogModel()
        m.set_entry(e)
        for i in range(3):
            e.record(PingResult(STATUS_SUCCESS, rtt=i, sent_at=i),
                     history_limit=2)
            m.append_record(e.history[-1])
        self.assertEqual(m.rowCount(), 2)   # 溢出后行数受上限控制


if __name__ == "__main__":
    unittest.main()