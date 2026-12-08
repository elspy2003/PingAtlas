# -*- coding: utf-8 -*-
"""离屏渲染界面预览图（复用 --selftest 的注入与断言逻辑）。

用法：python tools/screenshot.py [输出目录]
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from pingatlas.__main__ import main  # noqa: E402


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "shots")
    sys.exit(main(["--selftest", "--screenshot", out]))