# -*- coding: utf-8 -*-
"""统计测试：计数、失败百分比、平均 RTT 只算成功、时间戳、重置。"""

import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from tests.conftest_app import get_app  # noqa: F401
from pingatlas.models import HostEntry, fmt_percent, fmt_rtt
from pingatlas.pingcmd import PingResult, STATUS_SUCCESS, STATUS_TIMEOUT


def ok(rtt=10.0, ttl=64, ip="10.0.0.1", sent=None):
    return PingResult(STATUS_SUCCESS, rtt=rtt, ttl=ttl, reply_ip=ip,
                      sent_at=sent or time.time())


def fail(sent=None):
    return PingResult(STATUS_TIMEOUT, sent_at=sent or time.time())


class TestStats(unittest.TestCase):
    def test_counts_and_percent(self):
        e = HostEntry("h1")
        for _ in range(3):
            e.record(ok())
        e.record(fail())
        self.assertEqual(e.success, 3)
        self.assertEqual(e.fail, 1)
        self.assertEqual(fmt_percent(3, 1), "25.00%")
        self.assertEqual(fmt_percent(5, 0), "0%")
        self.assertEqual(fmt_percent(0, 0), "0%")
        self.assertEqual(fmt_percent(1, 2), "66.67%")

    def test_avg_rtt_only_success(self):
        e = HostEntry("h2")
        e.record(ok(rtt=10.0))
        e.record(ok(rtt=20.0))
        e.record(fail())
        e.record(fail())
        self.assertAlmostEqual(e.avg_rtt, 15.0)
        self.assertEqual(e.last_status, STATUS_TIMEOUT)
        # 成功后平均仍只算成功
        e.record(ok(rtt=30.0))
        self.assertAlmostEqual(e.avg_rtt, 20.0)

    def test_last_times(self):
        e = HostEntry("h3")
        t1 = time.time() - 10
        t2 = time.time() - 5
        e.record(ok(sent=t1))
        e.record(fail(sent=t2))
        self.assertEqual(e.last_success_at, t1)
        self.assertEqual(e.last_fail_at, t2)
        self.assertEqual(e.last_ttl, 64)
        self.assertEqual(e.reply_ip, "10.0.0.1")

    def test_history_limit(self):
        e = HostEntry("h4")
        for i in range(150):
            e.record(ok(sent=time.time()), history_limit=100)
        self.assertEqual(len(e.history), 100)

    def test_reset(self):
        e = HostEntry("h5")
        e.record(ok())
        e.record(fail())
        e.reset_stats()
        self.assertEqual(e.success, 0)
        self.assertEqual(e.fail, 0)
        self.assertEqual(len(e.history), 0)
        self.assertIsNone(e.last_success_at)

    def test_fmt_rtt(self):
        self.assertEqual(fmt_rtt(None), "")
        self.assertIn("ms", fmt_rtt(0.5))
        self.assertEqual(fmt_rtt(12.4), "12 ms")


if __name__ == "__main__":
    unittest.main()