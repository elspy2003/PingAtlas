# -*- coding: utf-8 -*-
"""QPainter 运行时绘制全部图标（不依赖 svg 插件与图标主题）。

用法：IconSet 持有当前主题色；主题切换时 set_color() 后重新 get()/刷新 QAction。
注意：绘制函数不得在定义期求值可变默认参数（v2 换色不生效的教训）。
"""

import math

from PyQt5.QtCore import Qt, QRectF, QPointF
from PyQt5.QtGui import (QIcon, QPixmap, QPainter, QPen, QColor, QBrush,
                         QPainterPath, QPolygonF)


def _new_pixmap(size):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    return pm


class IconSet(object):
    NAMES = ("start", "stop", "refresh", "reset", "add", "save", "copy",
             "columns", "sound", "gear", "theme", "search", "app", "edit")

    def __init__(self, color="#d8dade", size=16):
        self._color = QColor(color)
        self._size = size
        self._cache = {}

    def set_color(self, color):
        c = QColor(color)
        if c.name() != self._color.name():
            self._color = c
            self._cache = {}

    def color(self):
        return QColor(self._color)

    def get(self, name):
        if name not in self._cache:
            pm = _new_pixmap(self._size)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            try:
                getattr(self, "_draw_" + name)(p, self._size)
            finally:
                p.end()
            self._cache[name] = QIcon(pm)
        return self._cache[name]
    def _pen(self, p, width=1.6):
        pen = QPen(QColor(self._color))
        pen.setWidthF(width)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)

    # ------------------------------------------------------------ 各图标
    def _draw_start(self, p, s):
        p.setBrush(QBrush(QColor(self._color)))
        p.setPen(Qt.NoPen)
        path = QPainterPath()
        path.moveTo(s * 0.30, s * 0.18)
        path.lineTo(s * 0.85, s * 0.50)
        path.lineTo(s * 0.30, s * 0.82)
        path.closeSubpath()
        p.drawPath(path)

    def _draw_stop(self, p, s):
        p.setBrush(QBrush(QColor(self._color)))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(s * 0.22, s * 0.22, s * 0.56, s * 0.56), 2, 2)

    def _draw_refresh(self, p, s):
        self._pen(p, 1.8)
        p.setBrush(Qt.NoBrush)
        r = s * 0.32
        rect = QRectF(s * 0.5 - r, s * 0.5 - r, r * 2, r * 2)
        p.drawArc(rect, 60 * 16, 280 * 16)
        # 箭头
        ang = math.radians(60)
        cx, cy = s * 0.5 + r * math.cos(ang), s * 0.5 - r * math.sin(ang)
        p.setBrush(QBrush(QColor(self._color)))
        p.setPen(Qt.NoPen)
        tri = QPainterPath()
        tri.moveTo(cx + 3.2, cy - 3.4)
        tri.lineTo(cx + 4.6, cy + 1.8)
        tri.lineTo(cx - 1.4, cy + 0.6)
        tri.closeSubpath()
        p.drawPath(tri)

    def _draw_reset(self, p, s):
        self._pen(p, 1.8)
        p.setBrush(Qt.NoBrush)
        r = s * 0.32
        rect = QRectF(s * 0.5 - r, s * 0.5 - r, r * 2, r * 2)
        p.drawArc(rect, 120 * 16, -280 * 16)
        ang = math.radians(120)
        cx, cy = s * 0.5 + r * math.cos(ang), s * 0.5 - r * math.sin(ang)
        p.setBrush(QBrush(QColor(self._color)))
        p.setPen(Qt.NoPen)
        tri = QPainterPath()
        tri.moveTo(cx - 3.2, cy - 3.4)
        tri.lineTo(cx - 4.6, cy + 1.8)
        tri.lineTo(cx + 1.4, cy + 0.6)
        tri.closeSubpath()
        p.drawPath(tri)

    def _draw_add(self, p, s):
        self._pen(p, 2.0)
        p.drawLine(QPointF(s * 0.5, s * 0.18), QPointF(s * 0.5, s * 0.82))
        p.drawLine(QPointF(s * 0.18, s * 0.5), QPointF(s * 0.82, s * 0.5))

    def _draw_save(self, p, s):
        self._pen(p, 1.5)
        p.setBrush(Qt.NoBrush)
        # 软盘轮廓
        p.drawRect(QRectF(s * 0.16, s * 0.16, s * 0.68, s * 0.68))
        # 上方快门
        p.drawRect(QRectF(s * 0.32, s * 0.16, s * 0.36, s * 0.22))
        # 下方标签
        p.drawRect(QRectF(s * 0.30, s * 0.52, s * 0.40, s * 0.32))

    def _draw_copy(self, p, s):
        self._pen(p, 1.5)
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(s * 0.14, s * 0.14, s * 0.48, s * 0.48))
        p.drawRect(QRectF(s * 0.36, s * 0.36, s * 0.48, s * 0.48))

    def _draw_columns(self, p, s):
        self._pen(p, 1.4)
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(s * 0.14, s * 0.18, s * 0.72, s * 0.64))
        p.drawLine(QPointF(s * 0.14, s * 0.38), QPointF(s * 0.86, s * 0.38))
        p.drawLine(QPointF(s * 0.42, s * 0.38), QPointF(s * 0.42, s * 0.82))
        p.drawLine(QPointF(s * 0.64, s * 0.38), QPointF(s * 0.64, s * 0.82))

    def _draw_sound(self, p, s):
        p.setBrush(QBrush(QColor(self._color)))
        p.setPen(Qt.NoPen)
        # 喇叭
        path = QPainterPath()
        path.moveTo(s * 0.14, s * 0.38)
        path.lineTo(s * 0.30, s * 0.38)
        path.lineTo(s * 0.48, s * 0.20)
        path.lineTo(s * 0.48, s * 0.80)
        path.lineTo(s * 0.30, s * 0.62)
        path.lineTo(s * 0.14, s * 0.62)
        path.closeSubpath()
        p.drawPath(path)
        # 声波
        self._pen(p, 1.4)
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(s * 0.42, s * 0.30, s * 0.30, s * 0.40), -60 * 16, 120 * 16)
        p.drawArc(QRectF(s * 0.52, s * 0.18, s * 0.36, s * 0.64), -60 * 16, 120 * 16)

    def _draw_gear(self, p, s):
        """标准 8 齿齿轮：实心环挖中心孔。"""
        c = QColor(self._color)
        cx = cy = s * 0.5
        r_out = s * 0.34
        r_hole = s * 0.14
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(c))
        # 8 齿
        for i in range(8):
            ang = math.radians(i * 45)
            tx = cx + (r_out + s * 0.09) * math.cos(ang)
            ty = cy + (r_out + s * 0.09) * math.sin(ang)
            p.save()
            p.translate(tx, ty)
            p.rotate(i * 45)
            p.drawRoundedRect(QRectF(-s * 0.075, -s * 0.085, s * 0.15, s * 0.17), 1, 1)
            p.restore()
        # 实心圆环
        p.drawEllipse(QPointF(cx, cy), r_out, r_out)
        # 挖中心孔
        p.setCompositionMode(QPainter.CompositionMode_Clear)
        p.drawEllipse(QPointF(cx, cy), r_hole, r_hole)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)

    def _draw_theme(self, p, s):
        """新月（深浅主题切换）。"""
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(QColor(self._color)))
        path = QPainterPath()
        path.moveTo(s * 0.62, s * 0.12)
        path.cubicTo(s * 0.30, s * 0.16, s * 0.14, s * 0.40, s * 0.18, s * 0.62)
        path.cubicTo(s * 0.22, s * 0.84, s * 0.46, s * 0.94, s * 0.66, s * 0.86)
        path.cubicTo(s * 0.44, s * 0.80, s * 0.34, s * 0.62, s * 0.38, s * 0.44)
        path.cubicTo(s * 0.41, s * 0.28, s * 0.50, s * 0.17, s * 0.62, s * 0.12)
        path.closeSubpath()
        p.drawPath(path)

    def _draw_search(self, p, s):
        self._pen(p, 1.8)
        p.setBrush(Qt.NoBrush)
        r = s * 0.24
        p.drawEllipse(QRectF(s * 0.16, s * 0.16, r * 2, r * 2))
        p.drawLine(QPointF(s * 0.55, s * 0.55), QPointF(s * 0.84, s * 0.84))

    def _draw_edit(self, p, s):
        """铅笔（编辑主机属性）。"""
        self._pen(p, 1.6)
        p.setBrush(Qt.NoBrush)
        path = QPainterPath()
        path.moveTo(s * 0.66, s * 0.14)
        path.lineTo(s * 0.86, s * 0.34)
        path.lineTo(s * 0.36, s * 0.84)
        path.lineTo(s * 0.14, s * 0.86)
        path.lineTo(s * 0.16, s * 0.64)
        path.closeSubpath()
        p.drawPath(path)
        # 笔尖分隔线
        p.drawLine(QPointF(s * 0.58, s * 0.22), QPointF(s * 0.78, s * 0.42))

    def _draw_app(self, p, s):
        """应用图标 PingAtlas（G4）：深色圆角底 + 白色脉冲线 + 绿色端点。"""
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(QColor("#0e1218")))
        p.drawRoundedRect(QRectF(0, 0, s, s), s * 0.125, s * 0.125)
        poly = QPolygonF([QPointF(s * 0.15, s * 0.55), QPointF(s * 0.35, s * 0.55),
                          QPointF(s * 0.45, s * 0.33), QPointF(s * 0.55, s * 0.73),
                          QPointF(s * 0.63, s * 0.25), QPointF(s * 0.72, s * 0.55),
                          QPointF(s * 0.85, s * 0.55)])
        pen = QPen(QColor("#f0f4f8"))
        pen.setWidthF(s * 0.045)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPolyline(poly)
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(QColor("#2ecc71")))
        p.drawEllipse(QPointF(s * 0.85, s * 0.55), s * 0.045, s * 0.045)


def app_pixmap(size=128):
    """生成应用图标 pixmap（供窗口图标 / make_icon.py / exe 图标使用）。"""
    pm = _new_pixmap(size)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    try:
        IconSet._draw_app(IconSet("#d8dade"), p, size)
    finally:
        p.end()
    return pm


def app_icon():
    return QIcon(app_pixmap(64))