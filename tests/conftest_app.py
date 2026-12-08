# -*- coding: utf-8 -*-
"""测试夹具：所有涉及 QWidget 的测试必须建 QtWidgets.QApplication。"""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtWidgets import QApplication  # noqa: E402

_app = None


def get_app():
    global _app
    if _app is None:
        _app = QApplication.instance() or QApplication(sys.argv[:1])
    return _app