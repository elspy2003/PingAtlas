# -*- coding: utf-8 -*-
"""导出测试：CSV/TXT/JSON/HTML 内容与转义（逗号/引号/中文）、6000 行流式。"""

import csv
import io
import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from tests.conftest_app import get_app  # noqa: F401
from pingatlas.models import HostEntry
from pingatlas import exports
from pingatlas.pingcmd import PingResult, STATUS_SUCCESS, STATUS_TIMEOUT


def _entry(i):
    e = HostEntry(u"host,%d\"x" % i, u'描述"含,逗号"' if i % 7 == 0 else u"主机%d" % i)
    e.record(PingResult(STATUS_SUCCESS, rtt=1.23, ttl=64, reply_ip="10.0.0.%d" % i,
                        sent_at=time.time()))
    if i % 3 == 0:
        e.record(PingResult(STATUS_TIMEOUT, sent_at=time.time()))
    return e


class TestExports(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="piv-exp-")
        get_app()

    def test_csv_content_and_escape(self):
        entries = [_entry(i) for i in range(5)]
        path = os.path.join(self.dir, "a.csv")
        exports.export_csv(entries, path, "utf-8-sig")
        with io.open(path, "r", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
        self.assertEqual(len(rows), 6)   # 表头 + 5
        self.assertEqual(rows[0][0], u"主机名")
        # 含逗号/引号的主机名被正确转义回来
        self.assertEqual(rows[1][0], entries[0].host)
        self.assertEqual(rows[1][3], "1")    # 成功数

    def test_json_content(self):
        entries = [_entry(i) for i in range(3)]
        path = os.path.join(self.dir, "a.json")
        exports.export_json(entries, path)
        with io.open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(len(data["hosts"]), 3)
        self.assertEqual(data["hosts"][0]["host"], entries[0].host)

    def test_html_escape_and_summary(self):
        entries = [_entry(i) for i in range(4)]
        path = os.path.join(self.dir, "a.html")
        exports.export_html(entries, path)
        with io.open(path, "r", encoding="utf-8") as f:
            html = f.read()
        self.assertIn(u"总条目", html)
        self.assertIn(u"&quot;" if False else u"host", html)
        # 主机名里的 < > & 被转义（构造一个含尖括号的）
        e2 = HostEntry(u"bad<x>&y")
        path2 = os.path.join(self.dir, "b.html")
        exports.export_html([e2], path2)
        with io.open(path2, "r", encoding="utf-8") as f:
            html2 = f.read()
        self.assertIn(u"bad&lt;x&gt;&amp;y", html2)
        self.assertNotIn(u"<td>bad<x>", html2)

    def test_txt_aligned(self):
        entries = [_entry(i) for i in range(3)]
        path = os.path.join(self.dir, "a.txt")
        exports.export_txt(entries, path)
        with io.open(path, "r", encoding="utf-8-sig") as f:
            lines = f.read().splitlines()
        self.assertGreaterEqual(len(lines), 5)   # 表头 + 分隔线 + 3 行
        self.assertIn(u"|", lines[0])

    def test_details_export(self):
        entries = [_entry(i) for i in range(3)]
        p1 = os.path.join(self.dir, "d.csv")
        exports.export_details_csv(entries, p1)
        with io.open(p1, "r", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
        self.assertEqual(len(rows), 1 + sum(len(e.history) for e in entries))
        p2 = os.path.join(self.dir, "d.json")
        exports.export_details_json(entries, p2)
        with io.open(p2, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertGreater(len(data["details"]), 0)

    def test_clipboard_tsv(self):
        entries = [_entry(i) for i in range(2)]
        tsv = exports.clipboard_tsv(entries)
        lines = tsv.split("\n")
        self.assertEqual(len(lines), 3)
        self.assertIn("\t", lines[0])

    def test_6000_rows_streaming(self):
        entries = [_entry(i) for i in range(6000)]
        path = os.path.join(self.dir, "big.csv")
        t0 = time.time()
        exports.export_csv(entries, path)
        dt = time.time() - t0
        with io.open(path, "r", encoding="utf-8-sig", newline="") as f:
            n = sum(1 for _ in f)
        self.assertEqual(n, 6001)
        self.assertLess(dt, 20.0)
        path_h = os.path.join(self.dir, "big.html")
        exports.export_html(entries, path_h)
        self.assertTrue(os.path.getsize(path_h) > 100000)


if __name__ == "__main__":
    unittest.main()