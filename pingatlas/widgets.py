# -*- coding: utf-8 -*-
"""自定义控件：筛选 chip 条、空状态覆盖层、详情头部。"""

from PyQt5.QtCore import Qt, pyqtSignal, QTimer
from PyQt5.QtGui import QColor, QPixmap, QPainter, QBrush, QIcon
from PyQt5.QtWidgets import (QWidget, QHBoxLayout, QLabel, QToolButton,
                             QLineEdit, QPushButton, QVBoxLayout, QFrame)

from .models import CATEGORY_TEXT

CHIP_KINDS = ("success", "fail", "unpinged", "inflight")
CHIP_COLORS = {
    "success": "#2ea043",
    "fail": "#f85149",
    "unpinged": "#8b909a",
    "inflight": "#58a6ff",
}

_DOT_CACHE = {}


CHIP_DOT_PX = 14          # R28：图例圆点直径（放大版）
CHIP_BTN_SIZE = (28, 24)  # chip 按钮尺寸
CLEAR_BTN_SIZE = (26, 26) # 清空按钮尺寸


def _dot_icon(color):
    """CHIP_DOT_PX 状态圆点图标（纯图例 chip 用）。"""
    key = color
    ic = _DOT_CACHE.get(key)
    if ic is None:
        n = CHIP_DOT_PX
        pm = QPixmap(n, n)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QBrush(QColor(color)))
        p.setPen(Qt.NoPen)
        p.drawEllipse(0, 0, n, n)
        p.end()
        ic = QIcon(pm)
        _DOT_CACHE[key] = ic
    return ic


def _cross_icon(color="#8b909a"):
    """绘制的 × 清空图标（两条斜线），随主题刷新可重建。"""
    n = CHIP_DOT_PX
    inset = 3
    pm = QPixmap(n, n)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    pen = p.pen()
    pen.setColor(QColor(color))
    pen.setWidth(2)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    p.drawLine(inset, inset, n - inset, n - inset)
    p.drawLine(n - inset, inset, inset, n - inset)
    p.end()
    return QIcon(pm)


class FilterChipBar(QWidget):
    """工具栏下方的状态多选筛选条。

    语义：选中集合为空=全部；多选=并集；计数基于全部主机（不受搜索影响）。
    """

    statuses_changed = pyqtSignal(list)     # 选中的 kind 列表
    search_changed = pyqtSignal(str)
    clear_requested = pyqtSignal()

    def __init__(self, parent=None):
        QWidget.__init__(self, parent)
        self.setObjectName("filterBar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 1, 6, 1)
        lay.setSpacing(4)

        # R25：无“筛选:”前缀文案——圆点图例自说明
        # R27：纯图例 chip——只留彩色圆点，类别名进 tooltip
        self._chips = {}
        for kind in CHIP_KINDS:
            btn = QToolButton()
            btn.setIcon(_dot_icon(CHIP_COLORS[kind]))
            btn.setToolButtonStyle(Qt.ToolButtonIconOnly)
            btn.setToolTip(CATEGORY_TEXT[kind])
            btn.setCheckable(True)
            btn.setProperty("kind", kind)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedSize(*CHIP_BTN_SIZE)
            btn.toggled.connect(lambda checked, k=kind: self._on_chip_toggled(k))
            self._chips[kind] = btn
            lay.addWidget(btn)

        # R27：清空按钮用绘制的 × 图标（文本字形渲染过小）
        self.btn_clear = QToolButton()
        self.btn_clear.setIcon(_cross_icon())
        self.btn_clear.setToolTip(u"清空筛选")
        self.btn_clear.setAutoRaise(True)
        self.btn_clear.setEnabled(False)
        self.btn_clear.setCursor(Qt.PointingHandCursor)
        self.btn_clear.setFixedSize(*CLEAR_BTN_SIZE)
        self.btn_clear.clicked.connect(self.clear_requested)
        lay.addWidget(self.btn_clear)

        lay.addStretch(1)

        self.search = QLineEdit()
        self.search.setPlaceholderText(u"搜索 主机 / IP / 描述")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(180)
        self.search.setFixedHeight(22)
        self.search.textChanged.connect(self._on_search_text)
        lay.addWidget(self.search)

        self.lbl_total = QLabel(u"共 0 项")
        lay.addWidget(self.lbl_total)

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(150)   # 150ms 防抖
        self._search_timer.timeout.connect(self._emit_search)

        self.apply_theme_colors("#8b909a", "#26282c", "#34373c")

    # ------------------------------------------------------------ 主题
    def apply_theme_colors(self, text2, panel, border):
        """按主题重建 chip 样式（未勾选=透明底+次级色；勾选=同色填充+描边）。"""
        rules = [
            u"#filterBar { background: %s; }" % panel,
            u"#filterBar QLabel { color: %s; background: transparent; }" % text2,
            u"#filterBar QToolButton {"
            u" background: transparent; color: %s; border: 1px solid transparent;"
            u" border-radius: 11px; padding: 1px 8px; }" % text2,
            u"#filterBar QToolButton:hover { border-color: %s; }" % border,
        ]
        # 纯图例 chip：勾选=同色描边圆角框（无文字，靠描边表达选中）
        for kind in CHIP_KINDS:
            c = CHIP_COLORS[kind]
            rules.append(
                u'#filterBar QToolButton[kind="%s"]:checked {'
                u' border: 1px solid %s; border-radius: 4px; }' % (kind, c))
        # × 图标随主题次级色重绘
        self.btn_clear.setIcon(_cross_icon(text2))
        rules.append(
            u"#filterBar QToolButton:disabled { opacity: 0.35; }")
        self.setStyleSheet(u"\n".join(rules))

    # ------------------------------------------------------------ 交互
    def _on_chip_toggled(self, kind):
        self._sync_clear()
        self.statuses_changed.emit(self.selected())

    def _on_search_text(self, _t):
        self._search_timer.start()

    def _emit_search(self):
        self.search_changed.emit(self.search.text())

    def selected(self):
        return [k for k in CHIP_KINDS if self._chips[k].isChecked()]

    def set_selected(self, kinds):
        kinds = set(kinds or [])
        for k in CHIP_KINDS:
            btn = self._chips[k]
            btn.blockSignals(True)
            btn.setChecked(k in kinds)
            btn.blockSignals(False)
        self._sync_clear()

    def _sync_clear(self):
        self.btn_clear.setEnabled(bool(self.selected()) or bool(self.search.text()))

    def clear_filters(self):
        for k in CHIP_KINDS:
            self._chips[k].setChecked(False)
        self.search.clear()          # 触发 textChanged → _emit_search
        self._sync_clear()

    # ------------------------------------------------------------ 计数
    def set_total(self, n):
        self.lbl_total.setText(u"共 %d 项" % n)

    def set_search_enabled(self, enabled):
        self.search.setEnabled(enabled)


class EmptyOverlay(QLabel):
    """表格空状态提示（筛选无结果 / 未选主机）。"""

    def __init__(self, view):
        QLabel.__init__(self, view.viewport())
        self._view = view
        self.setAlignment(Qt.AlignCenter)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, False)
        self.hide()

    def resizeEvent(self, ev):
        QLabel.resizeEvent(self, ev)
        self.setGeometry(self._view.viewport().rect())

    def show_message(self, text):
        if not text:
            self.hide()
            return
        self.setText(text)
        self.setGeometry(self._view.viewport().rect())
        self.show()
        self.raise_()


class DetailHeader(QFrame):
    """详情区头部：选中主机 + 成功/失败汇总。"""

    def __init__(self, parent=None):
        QFrame.__init__(self, parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 4, 8, 4)
        self.lbl = QLabel(u"选择上方主机查看逐次 Ping 记录")
        lay.addWidget(self.lbl)
        lay.addStretch(1)
        self.lbl_stats = QLabel("")
        lay.addWidget(self.lbl_stats)

    def set_host(self, entry, gmt=False):
        from .models import fmt_time
        if entry is None:
            self.lbl.setText(u"选择上方主机查看逐次 Ping 记录")
            self.lbl_stats.setText("")
            return
        text = entry.host
        if entry.desc:
            text += u"（%s）" % entry.desc
        self.lbl.setText(u"详情：" + text)
        self.lbl_stats.setText(u"成功 %d / 失败 %d" % (entry.success, entry.fail))