# -*- coding: utf-8 -*-
"""配置测试：读写往返（含 6000 主机）、损坏回退、记忆列表开关。"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pingatlas.config import ConfigStore, _merge_defaults


class TestConfig(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="piv-cfg-")
        self.path = os.path.join(self.dir, "config.json")

    def test_roundtrip(self):
        cfg = ConfigStore(self.path)
        cfg.load()
        cfg.data["hosts"] = [{"host": "h1", "desc": u"网关", "ip": "",
                              "enabled": True, "interval": None}]
        cfg.data["options"]["interval"] = 2.5
        cfg.data["filter"] = {"statuses": ["fail"], "search": "abc"}
        self.assertTrue(cfg.save())
        cfg2 = ConfigStore(self.path)
        cfg2.load()
        self.assertEqual(cfg2.data["hosts"][0]["host"], "h1")
        self.assertEqual(cfg2.options()["interval"], 2.5)
        self.assertEqual(cfg2.data["filter"]["statuses"], ["fail"])

    def test_roundtrip_6000_hosts(self):
        cfg = ConfigStore(self.path)
        cfg.load()
        cfg.data["hosts"] = [
            {"host": "host-%05d" % i, "desc": u"主机%d" % i, "ip": "",
             "enabled": True, "interval": None}
            for i in range(6000)]
        self.assertTrue(cfg.save())
        size = os.path.getsize(self.path)
        cfg2 = ConfigStore(self.path)
        cfg2.load()
        self.assertEqual(len(cfg2.hosts()), 6000)
        self.assertLess(size, 4 * 1024 * 1024)   # 6000 主机 ≈ 1–2MB 量级

    def test_corrupt_fallback(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{not valid json !!!")
        cfg = ConfigStore(self.path)
        cfg.load()
        self.assertTrue(os.path.exists(self.path + ".bak"))
        self.assertEqual(cfg.data["options"]["interval"], 1.0)

    def test_missing_fields_merged(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"hosts": []}, f)
        cfg = ConfigStore(self.path)
        cfg.load()
        self.assertIn("interval", cfg.options())
        self.assertIn("column_order", cfg.data["ui"])

    def test_remember_hosts_off(self):
        cfg = ConfigStore(self.path)
        cfg.load()
        cfg.data["options"]["remember_hosts"] = False
        cfg.data["hosts"] = [{"host": "x"}]
        cfg.save()
        # 记忆关闭时 collect 逻辑会清空 hosts（由主窗口实现），
        # 存储层仍保留写入内容；这里验证开关字段往返
        cfg2 = ConfigStore(self.path)
        cfg2.load()
        self.assertFalse(cfg2.options()["remember_hosts"])

    def test_foreign_schema_ignored(self):
        # 旧项目 v1 schema（无 filter 键）：视为无配置，不混入
        legacy = {"version": 1, "hosts": [{"host": "old"}],
                  "options": {"interval": 9.9}, "advanced": {},
                  "ui": {"sort_column": 3}}
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(legacy, f)
        cfg = ConfigStore(self.path)
        cfg.load()
        self.assertEqual(cfg.options()["interval"], 1.0)   # 默认值，未被 9.9 污染
        self.assertEqual(cfg.hosts(), [])
        cfg.data["hosts"] = [{"host": "new"}]
        self.assertTrue(cfg.save())
        self.assertTrue(os.path.exists(self.path + ".pre-v1.bak"))
        cfg2 = ConfigStore(self.path)
        cfg2.load()
        self.assertEqual(cfg2.hosts()[0]["host"], "new")

    def test_own_schema_roundtrip_after_guard(self):
        # 本 schema（version 1.0.0 + filter）正常加载
        cfg = ConfigStore(self.path)
        cfg.load()
        cfg.data["hosts"] = [{"host": "h"}]
        cfg.save()
        cfg2 = ConfigStore(self.path)
        cfg2.load()
        self.assertEqual(len(cfg2.hosts()), 1)
        self.assertFalse(os.path.exists(self.path + ".pre-v1.bak"))


if __name__ == "__main__":
    unittest.main()