# -*- coding: utf-8 -*-
"""
图标按钮

- IconButton       顶栏 44×44 按钮：about / account / settings / minimize / maximize / restore / exit
- ActionIconButton 侧栏 40×40 按钮：add / edit / delete / import / export / filter

两个按钮都采用「纯自绘」：背景和图标全部用 QPainter 画，不再调用
super().paintEvent()，也不使用 QSS，彻底避免 QStyle 半透明背景
带来的 painter 冲突。

依赖：仅 QtCore / QtWidgets / QtGui + math，无项目内依赖。
"""

import math

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtWidgets import QPushButton
from PySide6.QtGui import QColor, QPainter, QPen, QPainterPath
from .hover_tip import attach_hover_tip
from .. import theme

class IconButton(QPushButton):
    """44×44 自绘按钮，四个图标：about / account / settings / exit"""

    def __init__(self, icon_type, tooltip, danger=False, parent=None):
        super().__init__(parent)
        self._icon_type = icon_type
        self._danger = danger
        self.setFixedSize(44, 44)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        attach_hover_tip(self, tooltip)
        self.setStyleSheet("background: transparent; border: none;")

    def set_icon_type(self, icon_type):
        """切换图标（例如最大化 ↔ 还原）"""
        if icon_type != self._icon_type:
            self._icon_type = icon_type
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)

        # ---------- 背景 ----------
        if self.isDown():
            bg = QColor(255, 255, 255, 32)
        elif self.underMouse():
            bg = (QColor(179, 34, 43, 230) if self._danger
                  else QColor(255, 255, 255, 60))
        else:
            bg = QColor(255, 255, 255, 22)

        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 10, 10)
        p.fillPath(path, bg)

        # ---------- 图标 ----------
        color = QColor("#ffffff") if self.underMouse() else QColor("#cfd6e0")
        pen = QPen(color)
        pen.setWidthF(1.8)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)

        size = 24.0
        cx, cy = self.width() / 2, self.height() / 2
        r = QRectF(cx - size / 2, cy - size / 2, size, size)

        if self._icon_type == "about":
            self._draw_about(p, r)
        elif self._icon_type == "account":
            self._draw_account(p, r)
        elif self._icon_type == "settings":
            self._draw_settings(p, r)
        elif self._icon_type == "minimize":
            self._draw_minimize(p, r)
        elif self._icon_type == "maximize":
            self._draw_maximize(p, r)
        elif self._icon_type == "restore":
            self._draw_restore(p, r)
        elif self._icon_type == "exit":
            self._draw_exit(p, r)
        p.end()

    # ---------- about：聊天气泡 ----------
    def _draw_about(self, p, r):
        x, y, w, h = r.x(), r.y(), r.width(), r.height()
        m = 2.0
        bx, by = x + m, y + m
        bw, bh = w - 2 * m, h * 0.60
        bottom = by + bh
        radius = 4.0
        tx = bx + bw * 0.28
        tail_w, tail_h = 5.0, 5.0

        path = QPainterPath()
        path.moveTo(bx + radius, by)
        path.lineTo(bx + bw - radius, by)
        path.quadTo(bx + bw, by, bx + bw, by + radius)
        path.lineTo(bx + bw, bottom - radius)
        path.quadTo(bx + bw, bottom, bx + bw - radius, bottom)
        path.lineTo(tx + tail_w, bottom)
        path.lineTo(tx + tail_w * 0.5, bottom + tail_h)
        path.lineTo(tx, bottom)
        path.lineTo(bx + radius, bottom)
        path.quadTo(bx, bottom, bx, bottom - radius)
        path.lineTo(bx, by + radius)
        path.quadTo(bx, by, bx + radius, by)
        path.closeSubpath()
        p.drawPath(path)

    # ---------- account：人上半身 ----------
    def _draw_account(self, p, r):
        x, y, w, h = r.x(), r.y(), r.width(), r.height()
        head_r = w * 0.17
        head_cx = x + w / 2
        head_cy = y + h * 0.30
        p.drawEllipse(QPointF(head_cx, head_cy), head_r, head_r)

        body_w = w * 0.68
        body_h = h * 0.82
        bx = x + (w - body_w) / 2
        by = head_cy + head_r
        p.drawArc(QRectF(bx, by, body_w, body_h), 0, 180 * 16)

    # ---------- settings：齿轮 ----------
    def _draw_settings(self, p, r):
        cx, cy = r.center().x(), r.center().y()
        R = min(r.width(), r.height()) / 2
        body_r = R * 0.58
        hole_r = R * 0.24
        teeth = 8
        tooth_len = R * 0.26

        p.drawEllipse(QPointF(cx, cy), body_r, body_r)
        p.drawEllipse(QPointF(cx, cy), hole_r, hole_r)

        p.save()
        pen = p.pen()
        pen.setWidthF(2.2)
        p.setPen(pen)
        for i in range(teeth):
            ang = 2 * math.pi * i / teeth - math.pi / 2
            x1 = cx + math.cos(ang) * body_r
            y1 = cy + math.sin(ang) * body_r
            x2 = cx + math.cos(ang) * (body_r + tooth_len)
            y2 = cy + math.sin(ang) * (body_r + tooth_len)
            p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
        p.restore()

    # ---------- minimize：横线 ----------
    def _draw_minimize(self, p, r):
        y = r.center().y()
        p.drawLine(QPointF(r.left() + 3.0, y), QPointF(r.right() - 3.0, y))

    # ---------- maximize：方框 ----------
    def _draw_maximize(self, p, r):
        s = 13.0
        rect = QRectF(r.center().x() - s / 2, r.center().y() - s / 2, s, s)
        path = QPainterPath()
        path.addRoundedRect(rect, 2.2, 2.2)
        p.drawPath(path)

    # ---------- restore：两个错开的方框 ----------
    def _draw_restore(self, p, r):
        s = 9.0
        cx, cy = r.center().x(), r.center().y()
        back_left = cx - s / 2 + 2.5
        back_top = cy - s / 2 - 2.5
        p.drawLine(QPointF(back_left, back_top),
                   QPointF(back_left + s, back_top))
        p.drawLine(QPointF(back_left + s, back_top),
                   QPointF(back_left + s, back_top + s))
        front = QRectF(cx - s / 2 - 2.0, cy - s / 2 + 1.0, s, s)
        path = QPainterPath()
        path.addRoundedRect(front, 2.0, 2.0)
        p.drawPath(path)

    # ---------- exit：机场出口标志 ----------
    def _draw_exit(self, p, r):
        x, y, w, h = r.x(), r.y(), r.width(), r.height()

        door_left = x + 2.5
        door_top = y + 2.5
        door_bottom = y + h - 2.5
        door_right = x + w * 0.42

        p.drawLine(QPointF(door_left, door_top),
                   QPointF(door_left, door_bottom))
        p.drawLine(QPointF(door_left, door_top),
                   QPointF(door_right, door_top))
        p.drawLine(QPointF(door_right, door_top),
                   QPointF(door_right, door_top + h * 0.30))

        arrow_y = y + h * 0.62
        arrow_start = x + w * 0.34
        arrow_end = x + w - 2.5
        p.drawLine(QPointF(arrow_start, arrow_y),
                   QPointF(arrow_end, arrow_y))

        head = w * 0.20
        p.drawLine(QPointF(arrow_end, arrow_y),
                   QPointF(arrow_end - head, arrow_y - head * 0.75))
        p.drawLine(QPointF(arrow_end, arrow_y),
                   QPointF(arrow_end - head, arrow_y + head * 0.75))


class ActionIconButton(QPushButton):
    """40×40 自绘按钮：add / edit / delete / import / export / filter"""

    def __init__(self, icon_type, tooltip, parent=None):
        super().__init__(parent)
        self._icon_type = icon_type
        self.setFixedSize(40, 40)
        self.setCursor(Qt.PointingHandCursor)
        attach_hover_tip(self, tooltip)
        self.setFocusPolicy(Qt.NoFocus)
        self.setStyleSheet("background: transparent; border: none;")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)

        # ---------- 背景 ----------
        if theme.is_dark():
            down_bg, hover_bg = QColor(255, 255, 255, 34), QColor(255, 255, 255, 18)
        else:
            down_bg, hover_bg = QColor(0, 0, 0, 32), QColor(0, 0, 0, 16)
        if self.isDown():
            bg = down_bg
        elif self.underMouse():
            bg = hover_bg
        else:
            bg = None

        if bg is not None:
            path = QPainterPath()
            path.addRoundedRect(QRectF(self.rect()), 8, 8)
            p.fillPath(path, bg)

        # ---------- 图标 ----------
        pen = QPen(QColor(theme.INK))
        pen.setWidthF(1.8)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)

        size = 18.0
        cx, cy = self.width() / 2, self.height() / 2
        r = QRectF(cx - size / 2, cy - size / 2, size, size)

        if self._icon_type == "add":
            self._draw_add(p, r)
        elif self._icon_type == "edit":
            self._draw_edit(p, r)
        elif self._icon_type == "delete":
            self._draw_delete(p, r)
        elif self._icon_type == "import":
            self._draw_import(p, r)
        elif self._icon_type == "export":
            self._draw_export(p, r)
        elif self._icon_type == "filter":
            self._draw_filter(p, r)
        p.end()

    def _draw_add(self, p, r):
        cx, cy = r.center().x(), r.center().y()
        half = r.width() / 2
        p.drawLine(QPointF(cx - half, cy), QPointF(cx + half, cy))
        p.drawLine(QPointF(cx, cy - half), QPointF(cx, cy + half))

    def _draw_edit(self, p, r):
        x, y, w, h = r.x(), r.y(), r.width(), r.height()
        p.drawLine(QPointF(x + w * 0.15, y + h * 0.80),
                   QPointF(x + w * 0.72, y + h * 0.23))
        p.drawLine(QPointF(x + w * 0.15, y + h * 0.80),
                   QPointF(x + w * 0.05, y + h * 0.95))
        p.drawLine(QPointF(x + w * 0.05, y + h * 0.95),
                   QPointF(x + w * 0.22, y + h * 0.87))
        p.drawLine(QPointF(x + w * 0.72, y + h * 0.23),
                   QPointF(x + w * 0.85, y + h * 0.10))
        p.drawLine(QPointF(x + w * 0.72, y + h * 0.23),
                   QPointF(x + w * 0.75, y + h * 0.38))
        p.drawLine(QPointF(x + w * 0.85, y + h * 0.10),
                   QPointF(x + w * 0.88, y + h * 0.25))
        p.drawLine(QPointF(x + w * 0.05, y + h * 1.02),
                   QPointF(x + w * 0.85, y + h * 1.02))

    def _draw_delete(self, p, r):
        x, y, w, h = r.x(), r.y(), r.width(), r.height()
        p.drawLine(QPointF(x + w * 0.32, y + h * 0.12),
                   QPointF(x + w * 0.68, y + h * 0.12))
        p.drawLine(QPointF(x + w * 0.10, y + h * 0.22),
                   QPointF(x + w * 0.90, y + h * 0.22))
        p.drawLine(QPointF(x + w * 0.22, y + h * 0.22),
                   QPointF(x + w * 0.28, y + h * 0.92))
        p.drawLine(QPointF(x + w * 0.78, y + h * 0.22),
                   QPointF(x + w * 0.72, y + h * 0.92))
        p.drawLine(QPointF(x + w * 0.28, y + h * 0.92),
                   QPointF(x + w * 0.72, y + h * 0.92))
        p.drawLine(QPointF(x + w * 0.42, y + h * 0.35),
                   QPointF(x + w * 0.44, y + h * 0.80))
        p.drawLine(QPointF(x + w * 0.58, y + h * 0.35),
                   QPointF(x + w * 0.56, y + h * 0.80))

    def _draw_import(self, p, r):
        x, y, w, h = r.x(), r.y(), r.width(), r.height()
        p.drawLine(QPointF(x + w * 0.15, y + h * 0.88),
                   QPointF(x + w * 0.85, y + h * 0.88))
        p.drawLine(QPointF(x + w * 0.5, y + h * 0.10),
                   QPointF(x + w * 0.5, y + h * 0.62))
        head = w * 0.16
        p.drawLine(QPointF(x + w * 0.5, y + h * 0.62),
                   QPointF(x + w * 0.5 - head, y + h * 0.62 - head))
        p.drawLine(QPointF(x + w * 0.5, y + h * 0.62),
                   QPointF(x + w * 0.5 + head, y + h * 0.62 - head))

    def _draw_export(self, p, r):
        x, y, w, h = r.x(), r.y(), r.width(), r.height()
        p.drawLine(QPointF(x + w * 0.15, y + h * 0.88),
                   QPointF(x + w * 0.85, y + h * 0.88))
        p.drawLine(QPointF(x + w * 0.5, y + h * 0.62),
                   QPointF(x + w * 0.5, y + h * 0.10))
        head = w * 0.16
        p.drawLine(QPointF(x + w * 0.5, y + h * 0.10),
                   QPointF(x + w * 0.5 - head, y + h * 0.10 + head))
        p.drawLine(QPointF(x + w * 0.5, y + h * 0.10),
                   QPointF(x + w * 0.5 + head, y + h * 0.10 + head))

    def _draw_filter(self, p, r):
        x, y, w, h = r.x(), r.y(), r.width(), r.height()
        path = QPainterPath()
        path.moveTo(x + w * 0.10, y + h * 0.18)
        path.lineTo(x + w * 0.90, y + h * 0.18)
        path.lineTo(x + w * 0.60, y + h * 0.55)
        path.lineTo(x + w * 0.60, y + h * 0.88)
        path.lineTo(x + w * 0.40, y + h * 0.76)
        path.lineTo(x + w * 0.40, y + h * 0.55)
        path.closeSubpath()
        p.drawPath(path)