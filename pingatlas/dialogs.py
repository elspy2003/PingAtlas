# -*- coding: utf-8 -*-
"""对话框：Ping 选项 / 主机属性 / 高级选项 / 选择列 / 关于。"""

import os

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout,
                             QLabel, QPlainTextEdit, QLineEdit, QSpinBox,
                             QDoubleSpinBox, QCheckBox, QComboBox, QPushButton,
                             QDialogButtonBox, QListWidget, QListWidgetItem,
                             QToolButton, QMessageBox, QFileDialog, QWidget)

from . import __version__
from .models import COLUMNS, COLUMN_TITLE, COLUMN_WIDTH


def parse_target_lines(text, ip_desc_format=False):
    """解析目标列表文本 → [(host, desc), ...]。

    默认每行 `主机` 或 `主机|描述`；勾选 IP-描述格式后解析 `IP-描述`。
    """
    out = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if ip_desc_format and "-" in line:
            ip, desc = line.split("-", 1)
            host, d = ip.strip(), desc.strip()
        elif "|" in line:
            host, d = line.split("|", 1)
            host, d = host.strip(), d.strip()
        else:
            host, d = line, ""
        if host:
            out.append((host, d))
    return out


def format_target_lines(pairs):
    return u"\n".join(u"%s|%s" % (h, d) if d else h for h, d in pairs)


class PingOptionsDialog(QDialog):
    """Ping 选项（F6）：目标列表 + 超时 + 包大小 + 间隔等。"""

    def __init__(self, opts, current_hosts, parent=None):
        QDialog.__init__(self, parent)
        self.setWindowTitle(u"Ping 选项")
        self.resize(520, 460)
        self._opts = opts
        lay = QVBoxLayout(self)

        lay.addWidget(QLabel(u"目标列表（每行一个：主机 或 主机|描述）："))
        self.edit_targets = QPlainTextEdit()
        self.edit_targets.setPlaceholderText(u"192.168.1.1|网关\n10.0.0.1|核心交换机\nbaidu.com")
        if current_hosts:
            self.edit_targets.setPlainText(format_target_lines(
                [(h.host, h.desc) for h in current_hosts]))
        lay.addWidget(self.edit_targets, 1)

        form = QFormLayout()
        self.chk_ipdesc = QCheckBox(u"使用 IP-描述格式（IP-描述）")
        form.addRow(self.chk_ipdesc)

        self.spin_timeout = QSpinBox()
        self.spin_timeout.setRange(100, 60000)
        self.spin_timeout.setSingleStep(100)
        self.spin_timeout.setSuffix(u" ms")
        self.spin_timeout.setValue(opts.timeout_ms)
        form.addRow(u"超时:", self.spin_timeout)

        self.spin_size = QSpinBox()
        self.spin_size.setRange(8, 65500)
        self.spin_size.setSuffix(u" byte")
        self.spin_size.setValue(opts.packet_size)
        form.addRow(u"包大小:", self.spin_size)

        row = QHBoxLayout()
        self.chk_interval = QCheckBox(u"Ping间隔:")
        self.chk_interval.setChecked(True)
        self.spin_interval = QDoubleSpinBox()
        self.spin_interval.setRange(0.5, 3600.0)
        self.spin_interval.setSingleStep(0.5)
        self.spin_interval.setDecimals(1)
        self.spin_interval.setSuffix(u" 秒")
        self.spin_interval.setValue(opts.interval)
        row.addWidget(self.chk_interval)
        row.addWidget(self.spin_interval)
        row.addStretch(1)
        form.addRow(row)

        self.chk_remember = QCheckBox(u"记忆地址列表（退出时保存）")
        self.chk_remember.setChecked(opts.remember_hosts)
        form.addRow(self.chk_remember)

        self.chk_start_now = QCheckBox(u"确定后立即开始")
        self.chk_start_now.setChecked(opts.start_immediately)
        form.addRow(self.chk_start_now)
        lay.addLayout(form)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def values(self):
        """返回 (targets, dict)；targets=[(host, desc)]。"""
        targets = parse_target_lines(self.edit_targets.toPlainText(),
                                     self.chk_ipdesc.isChecked())
        vals = {
            "timeout_ms": self.spin_timeout.value(),
            "packet_size": self.spin_size.value(),
            "interval": self.spin_interval.value() if self.chk_interval.isChecked()
            else self._opts.interval,
            "remember_hosts": self.chk_remember.isChecked(),
            "start_immediately": self.chk_start_now.isChecked(),
        }
        return targets, vals


class HostPropertiesDialog(QDialog):
    """主机属性（Alt+Enter）。"""

    def __init__(self, entry, parent=None):
        QDialog.__init__(self, parent)
        self.setWindowTitle(u"主机属性")
        self.setFixedWidth(400)
        lay = QVBoxLayout(self)
        form = QFormLayout()

        self.edit_host = QLineEdit(entry.host)
        form.addRow(u"主机名/IP:", self.edit_host)
        self.edit_desc = QLineEdit(entry.desc)
        form.addRow(u"描述:", self.edit_desc)
        self.spin_interval = QDoubleSpinBox()
        self.spin_interval.setRange(0.0, 3600.0)
        self.spin_interval.setSingleStep(0.5)
        self.spin_interval.setDecimals(1)
        self.spin_interval.setValue(getattr(entry, "interval_override", 0) or 0.0)
        form.addRow(u"单独间隔(秒, 0=用全局):", self.spin_interval)
        self.chk_enabled = QCheckBox(u"启用")
        self.chk_enabled.setChecked(entry.enabled)
        form.addRow(self.chk_enabled)
        lay.addLayout(form)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def apply_to(self, entry):
        entry.host = self.edit_host.text().strip() or entry.host
        entry.desc = self.edit_desc.text().strip()
        entry.update_lc()
        iv = self.spin_interval.value()
        entry.interval_override = iv if iv > 0 else None
        entry.enabled = self.chk_enabled.isChecked()


class AdvancedOptionsDialog(QDialog):
    """高级选项（F9）。"""

    def __init__(self, opts, parent=None):
        QDialog.__init__(self, parent)
        self.setWindowTitle(u"高级选项")
        self.setFixedWidth(460)
        lay = QVBoxLayout(self)
        form = QFormLayout()

        self.spin_threads = QSpinBox()
        self.spin_threads.setRange(16, 1024)
        self.spin_threads.setSingleStep(16)
        self.spin_threads.setValue(opts.threads)
        form.addRow(u"线程数:", self.spin_threads)

        self.spin_maxinflight = QSpinBox()
        self.spin_maxinflight.setRange(1, 4096)
        self.spin_maxinflight.setValue(opts.max_inflight)
        form.addRow(u"在途上限(背压):", self.spin_maxinflight)

        self.spin_history = QSpinBox()
        self.spin_history.setRange(1, 10000)
        self.spin_history.setValue(opts.history_limit)
        form.addRow(u"单主机明细历史上限:", self.spin_history)

        self.spin_globdetail = QSpinBox()
        self.spin_globdetail.setRange(1000, 5000000)
        self.spin_globdetail.setSingleStep(10000)
        self.spin_globdetail.setValue(opts.global_detail_limit)
        form.addRow(u"全局明细总量上限:", self.spin_globdetail)

        self.combo_time = QComboBox()
        self.combo_time.addItems([u"本地时间", u"GMT 时间"])
        self.combo_time.setCurrentIndex(1 if opts.time_gmt else 0)
        form.addRow(u"时间格式:", self.combo_time)

        self.combo_enc = QComboBox()
        self.combo_enc.addItems([u"UTF-8 (带 BOM)", u"GBK"])
        self.combo_enc.setCurrentIndex(1 if opts.export_encoding == "gbk" else 0)
        form.addRow(u"导出编码:", self.combo_enc)

        row = QHBoxLayout()
        self.edit_pingpath = QLineEdit(opts.ping_path)
        self.edit_pingpath.setPlaceholderText(u"留空自动使用系统 ping")
        btn_browse = QToolButton()
        btn_browse.setText(u"…")
        btn_browse.clicked.connect(self._browse_ping)
        row.addWidget(self.edit_pingpath)
        row.addWidget(btn_browse)
        form.addRow(u"Ping 命令路径:", row)

        self.spin_dnscache = QSpinBox()
        self.spin_dnscache.setRange(0, 86400)
        self.spin_dnscache.setValue(opts.dns_cache_seconds)
        form.addRow(u"DNS 缓存(秒):", self.spin_dnscache)

        self.chk_tray_start = QCheckBox(u"启动最小化到托盘")
        self.chk_tray_start.setChecked(opts.minimize_to_tray)
        form.addRow(self.chk_tray_start)

        self.chk_confirm_close = QCheckBox(u"关闭时确认")
        self.chk_confirm_close.setChecked(opts.confirm_on_close)
        form.addRow(self.chk_confirm_close)

        self.combo_theme = QComboBox()
        self.combo_theme.addItems([u"深色", u"浅色"])
        self.combo_theme.setCurrentIndex(1 if opts.theme == "light" else 0)
        form.addRow(u"主题:", self.combo_theme)
        lay.addLayout(form)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def _browse_ping(self):
        path, _ = QFileDialog.getOpenFileName(self, u"选择 ping 命令", "",
                                              u"可执行文件 (*.exe);;所有文件 (*)")
        if path:
            self.edit_pingpath.setText(path)

    def apply_to(self, opts):
        opts.threads = self.spin_threads.value()
        opts.max_inflight = self.spin_maxinflight.value()
        opts.history_limit = self.spin_history.value()
        opts.global_detail_limit = self.spin_globdetail.value()
        opts.time_gmt = (self.combo_time.currentIndex() == 1)
        opts.export_encoding = "gbk" if self.combo_enc.currentIndex() == 1 else "utf-8-sig"
        opts.ping_path = self.edit_pingpath.text().strip()
        opts.dns_cache_seconds = self.spin_dnscache.value()
        opts.minimize_to_tray = self.chk_tray_start.isChecked()
        opts.confirm_on_close = self.chk_confirm_close.isChecked()
        opts.theme = "light" if self.combo_theme.currentIndex() == 1 else "dark"


class ColumnSelectDialog(QDialog):
    """选择列：勾选显示 + 上下调整顺序。"""

    def __init__(self, order, visible, parent=None):
        QDialog.__init__(self, parent)
        self.setWindowTitle(u"选择列")
        self.resize(360, 420)
        lay = QVBoxLayout(self)
        self.listw = QListWidget()
        for col_id in order:
            item = QListWidgetItem(COLUMN_TITLE.get(col_id, col_id))
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if visible.get(col_id, True) else Qt.Unchecked)
            item.setData(Qt.UserRole, col_id)
            self.listw.addItem(item)
        lay.addWidget(self.listw, 1)

        row = QHBoxLayout()
        self.btn_up = QToolButton()
        self.btn_up.setText(u"↑ 上移")
        self.btn_down = QToolButton()
        self.btn_down.setText(u"↓ 下移")
        self.btn_up.clicked.connect(self._move_up)
        self.btn_down.clicked.connect(self._move_down)
        row.addWidget(self.btn_up)
        row.addWidget(self.btn_down)
        row.addStretch(1)
        lay.addLayout(row)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def _current_item(self):
        return self.listw.currentItem() or (self.listw.item(0) if self.listw.count() else None)

    def _move_up(self):
        item = self._current_item()
        row = self.listw.row(item) if item else -1
        if row > 0:
            self.listw.takeItem(row)
            self.listw.insertItem(row - 1, item)
            self.listw.setCurrentRow(row - 1)

    def _move_down(self):
        item = self._current_item()
        row = self.listw.row(item) if item else -1
        if row >= 0 and row < self.listw.count() - 1:
            self.listw.takeItem(row)
            self.listw.insertItem(row + 1, item)
            self.listw.setCurrentRow(row + 1)

    def result_order(self):
        order, visible = [], {}
        for i in range(self.listw.count()):
            item = self.listw.item(i)
            col_id = item.data(Qt.UserRole)
            order.append(col_id)
            visible[col_id] = (item.checkState() == Qt.Checked)
        return order, visible


class AboutDialog(QDialog):
    """关于。"""

    def __init__(self, parent=None):
        QDialog.__init__(self, parent)
        self.setWindowTitle(u"关于 PingAtlas")
        self.setFixedWidth(420)
        lay = QVBoxLayout(self)
        title = QLabel(u"<h3>PingAtlas %s</h3>" % __version__)
        lay.addWidget(title)
        lay.addWidget(QLabel(
            u"网络连通性监视工具：对一组主机/IP 做持续 Ping 监控，"
            u"展示累计统计与逐次明细，支持状态多选筛选、导出、托盘常驻。<br><br>"
            u"作者：RyanLee<br>"
            u"日期：20261206<br>"
            u"许可：MIT。<br>"
            u"功能参考 NirSoft PingInfoView，独立实现。"))
        btns = QDialogButtonBox(QDialogButtonBox.Ok)
        btns.accepted.connect(self.accept)
        lay.addWidget(btns)


def ask_append_or_replace(parent):
    """导入地址列表时询问：返回 True=追加，False=替换，None=取消。"""
    box = QMessageBox(parent)
    box.setWindowTitle(u"载入地址列表")
    box.setText(u"当前列表非空，如何载入新地址列表？")
    btn_append = box.addButton(u"追加", QMessageBox.AcceptRole)
    btn_replace = box.addButton(u"替换", QMessageBox.DestructiveRole)
    box.addButton(QMessageBox.Cancel)
    box.exec_()
    clicked = box.clickedButton()
    if clicked == btn_append:
        return True
    if clicked == btn_replace:
        return False
    return None