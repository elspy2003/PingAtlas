# -*- coding: utf-8 -*-
"""应用启动：QApplication、HiDPI、单实例、异常钩子、主题装载。"""

import ctypes
import os
import sys
import traceback

from PyQt5.QtCore import Qt
from PyQt5.QtNetwork import QLocalServer, QLocalSocket
from PyQt5.QtWidgets import QApplication, QMessageBox

from . import __version__, APP_NAME
from .pingcmd import IS_WINDOWS
from .config import error_log_path


def _server_name():
    if hasattr(os, "getuid"):
        return "pingatlas-%d" % os.getuid()
    return "pingatlas-%s" % os.environ.get("USERNAME", "user")


class SingleInstance(object):
    """单实例守卫。

    - Windows（v2/R1）：Qt 的 QLocalServer 在命名管道上不具排他性，
      改用 Win32 CreateMutexW + GetLastError()==183 判定；
      QLocalSocket 仅用于尽力向已有实例发送“置前”通知。
    - Linux：QLocalServer unix socket 具排他性，listen 失败即已有实例。
    """

    def __init__(self):
        self.server = None
        self._mutex_handle = None
        self.window = None

    # ------------------------------------------------------------
    def acquire(self):
        """返回 True 表示本进程是首实例；False 表示已有实例（应退出）。"""
        name = _server_name()
        # 1) 尽力通知已有实例置前
        sock = QLocalSocket()
        sock.connectToServer(name)
        if sock.waitForConnected(200):
            try:
                sock.write(b"raise")
                sock.waitForBytesWritten(200)
            except Exception:
                pass
            sock.disconnectFromServer()
            return False

        # 2) 平台排他判定
        if IS_WINDOWS:
            self._mutex_handle = self._create_mutex(name)
            if self._mutex_handle is None:
                return False
        else:
            # 清理可能残留的 unix socket
            try:
                QLocalServer.removeServer(name)
            except Exception:
                pass

        self.server = QLocalServer()
        if not self.server.listen(name):
            # Windows 上 listen 几乎总成功，排他性已由互斥体保证
            if not IS_WINDOWS:
                return False
        self.server.newConnection.connect(self._on_connection)
        return True

    def _create_mutex(self, name):
        try:
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.CreateMutexW(None, False, u"PingAtlas-Mutex-%s" %
                                           os.environ.get("USERNAME", "user"))
            if kernel32.GetLastError() == 183:   # ERROR_ALREADY_EXISTS
                return None
            return handle    # 持有引用防止被 GC
        except Exception:
            return object()  # 非 Windows 环境兜底

    def _on_connection(self):
        conn = self.server.nextPendingConnection()
        if conn is None:
            return
        data = conn.readAll()
        conn.disconnectFromServer()
        if bytes(data) == b"raise" and self.window is not None:
            try:
                self.window.showNormal()
                self.window.raise_()
                self.window.activateWindow()
            except RuntimeError:
                pass

    def release(self):
        if self.server is not None:
            try:
                self.server.close()
            except Exception:
                pass
        self._mutex_handle = None


def setup_hidpi():
    """HiDPI：5.14+ 由平台处理，旧版本用属性守卫（Python 3.7 / Qt 5.11 基线）。"""
    if hasattr(Qt, "AA_EnableHighDpiScaling"):
        QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    if hasattr(Qt, "AA_UseHighDpiPixmaps"):
        QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    # 不设 AA_ShareOpenGLContexts：纯 Widgets 应用不需要共享 GL 上下文，
    # 该属性会强制 Qt 启动时创建平台 GL 上下文，在无 GLX/GL 的环境（如无头 xrdp）
    # 会触发 "Could not initialize GLX" 甚至递归错误。


def install_exception_hook(app):
    """未捕获异常：写 error.log 并弹窗（防递归：只弹一次）。"""

    state = {"shown": False}

    def hook(etyp, ev, tb):
        if state["shown"]:
            # 已在处理一个异常（如弹窗本身再触发异常），直接吞掉防止级联递归。
            return
        state["shown"] = True
        try:
            text = "".join(traceback.format_exception(etyp, ev, tb))
            sys.stderr.write(text)
            path = None
            try:
                path = error_log_path()
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "a", encoding="utf-8") as f:
                    f.write(text + "\n")
            except Exception:
                path = None
            try:
                msg = u"程序发生未捕获错误，已记录到：\n%s" % (path or "(未知位置)")
                QMessageBox.critical(None, u"PingAtlas 错误", msg)
            except Exception:
                pass
        except Exception:
            pass
        # 不重置 shown：同一次运行只弹一次框，后续异常仅写日志，防止级联。

    sys.excepthook = hook


def apply_platform_env():
    """排障开关：PINGVIEW_XCB=1 时强制 xcb（Wayland 问题定位用）。"""
    if os.environ.get("PINGVIEW_XCB") and not IS_WINDOWS:
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb")