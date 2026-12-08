# -*- coding: utf-8 -*-
"""深/浅主题：调色板 + QSS + 字体选择。"""

from PyQt5.QtGui import QFont, QColor, QFontDatabase
from PyQt5.QtWidgets import QApplication

DARK = {
    "name": "dark",
    "window": "#1e1f22",
    "panel": "#26282c",
    "zebra": "#202226",
    "border": "#34373c",
    "text": "#d8dade",
    "text2": "#8b909a",
    "accent": "#2f6feb",
    "header": "#2b2e33",
    "ok_bg": "#1d2a22",
    "fail_bg": "#33211f",
    "icon": "#d8dade",
}

LIGHT = {
    "name": "light",
    "window": "#f5f6f7",
    "panel": "#ffffff",
    "zebra": "#fafbfc",
    "border": "#d0d3d7",
    "text": "#1f2328",
    "text2": "#57606a",
    "accent": "#2f6feb",
    "header": "#eceef0",
    "ok_bg": "#e6f4ea",
    "fail_bg": "#fbd9d6",
    "icon": "#3a3f45",
}

FONT_CHAIN = ("Noto Sans CJK SC", "Source Han Sans SC", "WenQuanYi Micro Hei",
              u"文泉驿正黑", "Microsoft YaHei", "Sans Serif")


def palette(name):
    return LIGHT if name == "light" else DARK


def pick_font(app=None):
    """按回退链选择第一个可用字体。"""
    try:
        families = set(QFontDatabase.families())
    except (TypeError, AttributeError):
        families = set(QFontDatabase().families())
    for fam in FONT_CHAIN:
        if fam in families:
            return fam
    return "Sans Serif"


def build_qss(p):
    return u"""
    QMainWindow, QDialog, QWidget {
        background: %(window)s; color: %(text)s;
    }
    #toolRow {
        background: %(panel)s; border: none;
        border-bottom: 1px solid %(border)s;
    }
    #toolRow QToolButton {
        background: transparent; color: %(text)s;
        border: 1px solid transparent; border-radius: 4px; padding: 2px 6px;
    }
    #toolRow QToolButton:hover { background: %(header)s; border-color: %(border)s; }
    #toolRow QToolButton:pressed, #toolRow QToolButton:checked {
        background: %(accent)s; color: #ffffff;
    }
    #toolRow QToolButton:disabled { color: %(text2)s; }
    QStatusBar { background: %(panel)s; color: %(text2)s; border-top: 1px solid %(border)s; }
    QMenuBar { background: %(panel)s; color: %(text)s; border-bottom: 1px solid %(border)s; }
    QMenuBar::item:selected { background: %(accent)s; color: #ffffff; }
    QMenu { background: %(panel)s; color: %(text)s; border: 1px solid %(border)s; }
    QMenu::item:selected { background: %(accent)s; color: #ffffff; }
    QMenu::separator { height: 1px; background: %(border)s; margin: 4px 8px; }
    QTableView {
        background: %(panel)s; alternate-background-color: %(zebra)s;
        color: %(text)s; border: 1px solid %(border)s;
        gridline-color: %(border)s; selection-background-color: %(accent)s;
        selection-color: #ffffff; outline: none;
    }
    QTableView::item:selected { background: %(accent)s; color: #ffffff; }
    QHeaderView { background: %(panel)s; }
    QHeaderView::section {
        background: %(header)s; color: %(text)s;
        border: none; border-right: 1px solid %(border)s;
        border-bottom: 2px solid %(accent)s;
        padding: 4px 6px;
    }
    QHeaderView::section:hover { color: #ffffff; }
    QPushButton, QComboBox, QLineEdit, QSpinBox, QPlainTextEdit, QTextEdit {
        background: %(window)s; color: %(text)s;
        border: 1px solid %(border)s; border-radius: 4px; padding: 4px 8px;
    }
    QPushButton:hover { border-color: %(accent)s; }
    QPushButton:default { background: %(accent)s; color: #ffffff; border-color: %(accent)s; }
    QCheckBox { color: %(text)s; spacing: 6px; }
    QSplitter::handle { background: %(border)s; }
    QToolTip {
        background: %(header)s; color: %(text)s;
        border: 1px solid %(border)s; padding: 4px 6px;
    }
    QScrollBar:vertical { background: %(window)s; width: 12px; }
    QScrollBar::handle:vertical { background: %(border)s; border-radius: 5px; min-height: 30px; }
    QScrollBar:horizontal { background: %(window)s; height: 12px; }
    QScrollBar::handle:horizontal { background: %(border)s; border-radius: 5px; min-width: 30px; }
    QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
    """ % p


def apply_theme(app, name):
    """应用主题：Fusion 风格 + QSS + 字体。返回调色板 dict。"""
    p = palette(name)
    app.setStyle("Fusion")
    qss = build_qss(p)
    app.setStyleSheet(qss)
    fam = pick_font(app)
    f = QFont(fam, 9)
    f.setStyleHint(QFont.SansSerif)
    app.setFont(f)
    return p