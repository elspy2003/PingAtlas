# -*- coding: utf-8 -*-
"""语法基线：全源码通过 Python 3.7 ast 校验（麒麟基线）。"""

import ast
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")


def _iter_sources():
    for base, _dirs, files in os.walk(ROOT):
        # 跳过打包产物与缓存
        parts = base.split(os.sep)
        if any(p in ("dist", "build", "__pycache__", ".git") for p in parts):
            continue
        for fn in files:
            if fn.endswith(".py"):
                yield os.path.join(base, fn)


class TestPy37Syntax(unittest.TestCase):
    def test_all_sources_parse_37(self):
        bad = []
        count = 0
        for path in _iter_sources():
            count += 1
            with open(path, "r", encoding="utf-8") as f:
                src = f.read()
            try:
                ast.parse(src, filename=path, feature_version=(3, 7))
            except SyntaxError as e:
                bad.append("%s: %s" % (os.path.relpath(path, ROOT), e))
        self.assertEqual(bad, [], u"Python 3.7 语法不兼容:\n" + "\n".join(bad))
        self.assertGreater(count, 5)


if __name__ == "__main__":
    unittest.main()