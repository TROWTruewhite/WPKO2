# -*- coding: utf-8 -*-
"""自绘复选框：蓝色圆角方框 + 白色对勾，禁用态变灰

依赖：仅 QtCore / QtWidgets / QtGui，无项目内依赖。
"""

from PySide6.QtCore import Qt, QRectF, QSize, QPointF
from PySide6.QtWidgets import QCheckBox, QAbstractButton, QSizePolicy
from PySide6.QtGui import QColor, QPainter, QPen, QPainterPath

from .. import theme


class CheckBox(QCheckBox):
    """带对勾的圆角复选框，尺寸与配色跟随全局风格"""

    BOX = 16.0
    GAP = 8.0

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(
            "QCheckBox { background: transparent; color: transparent;"
            " spacing: 0px; }"
        )

    def sizeHint(self):
        fm = self.fontMetrics()
        h = max(22, fm.height() + 4)
        w = int(self.BOX + self.GAP + fm.horizontalAdvance(self.text())) + 2
        return QSize(w, h)

    def minimumSizeHint(self):
        return self.sizeHint()

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)

        enabled = self.isEnabled()
        hovered = self.underMouse()
        box = QRectF(0.5, (self.height() - self.BOX) / 2 + 0.5,
                     self.BOX - 1.0, self.BOX - 1.0)

        if self.isChecked():
            fill = (QColor(theme.ACCENT) if enabled
                    else QColor(theme.FAINT))
            border = fill
        else:
            fill = QColor(theme.TILE_BG)
            if not enabled:
                border = QColor(theme.FAINT)
                border.setAlpha(120)
            elif hovered:
                border = QColor(theme.ACCENT)
            else:
                border = (QColor(255, 255, 255, 70) if theme.is_dark()
                          else QColor(0, 0, 0, 60))
        p.setPen(QPen(border, 1))
        p.setBrush(fill)
        p.drawRoundedRect(box, 4.5, 4.5)

        if self.isChecked():
            pen = QPen(QColor("#ffffff"), 2.0)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            path = QPainterPath()
            path.moveTo(QPointF(box.x() + 3.6, box.y() + 7.8))
            path.lineTo(QPointF(box.x() + 6.6, box.y() + 10.6))
            path.lineTo(QPointF(box.x() + 11.6, box.y() + 4.8))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)

        p.setPen(QColor(theme.INK) if enabled else QColor(theme.FAINT))
        p.setFont(self.font())
        text_rect = QRectF(self.BOX + self.GAP, 0,
                           self.width() - self.BOX - self.GAP, self.height())
        p.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft, self.text())
        p.end()


class ToggleSwitch(QAbstractButton):
    """胶囊开关：整条圆角胶囊为轨道，白色圆点开关状态（用于设置项）"""

    TRACK_W = 42.0
    TRACK_H = 22.0
    KNOB = 16.0

    def __init__(self, checked=False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(bool(checked))
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(int(self.TRACK_W), int(self.TRACK_H))
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        enabled = self.isEnabled()
        on = self.isChecked()
        hovered = self.underMouse()

        w, h = float(self.width()), float(self.height())
        track = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        radius = track.height() / 2

        dark = theme.is_dark()
        if on:
            if not enabled:
                track_color = QColor("#44506a" if dark else "#b9c9ea")
            elif hovered:
                track_color = QColor("#84aeff" if dark else "#4a7fe0")
            else:
                track_color = QColor(theme.ACCENT)
        else:
            if not enabled:
                track_color = QColor("#333842" if dark else "#e8eaee")
            elif hovered:
                track_color = QColor("#5a6273" if dark else "#c6ccd8")
            else:
                track_color = QColor("#4a5060" if dark else "#d3d7df")

        p.setPen(Qt.NoPen)
        p.setBrush(track_color)
        p.drawRoundedRect(track, radius, radius)

        knob = self.KNOB
        kx = (w - knob - 3.0) if on else 3.0
        ky = (h - knob) / 2.0
        p.setPen(QPen(QColor(0, 0, 0, 24), 1))
        p.setBrush(QColor("#ffffff") if enabled else QColor("#f7f8fa"))
        p.drawEllipse(QRectF(kx, ky, knob, knob))
        p.end()


class CapsuleCheckBox(QAbstractButton):
    """胶囊式复选框：未选为浅色描边胶囊，选中为蓝色填充胶囊并带对勾"""

    HEIGHT = 30

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setText(text)
        self.setFixedHeight(self.HEIGHT)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def sizeHint(self):
        fm = self.fontMetrics()
        w = fm.horizontalAdvance(self.text()) + 34
        return QSize(max(64, w), self.HEIGHT)

    def minimumSizeHint(self):
        return self.sizeHint()

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        enabled = self.isEnabled()
        on = self.isChecked()
        hovered = self.underMouse()

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        radius = rect.height() / 2

        if on:
            bg = (QColor(theme.ACCENT) if enabled
                  else QColor("#44506a" if theme.is_dark() else "#b9c9ea"))
            border = bg
            fg = QColor("#ffffff")
        else:
            if not enabled:
                bg = QColor(theme.TILE_BG)
                border = QColor(255, 255, 255, 28) if theme.is_dark() else QColor(0, 0, 0, 15)
                fg = QColor(theme.FAINT)
            elif hovered:
                bg = QColor(theme.ACCENT_SOFT)
                border = QColor(theme.ACCENT)
                fg = QColor(theme.ACCENT_DARK)
            else:
                bg = QColor(theme.TILE_BG)
                border = (QColor(255, 255, 255, 40) if theme.is_dark()
                          else QColor(0, 0, 0, 28))
                fg = QColor(theme.BODY)

        p.setPen(QPen(border, 1))
        p.setBrush(bg)
        p.drawRoundedRect(rect, radius, radius)

        text_left = 14.0
        if on:
            # 选中时左侧画一个小对勾
            pen = QPen(fg, 1.8)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            cy = self.height() / 2.0
            path = QPainterPath()
            path.moveTo(QPointF(10.0, cy))
            path.lineTo(QPointF(12.6, cy + 2.6))
            path.lineTo(QPointF(17.2, cy - 2.6))
            p.drawPath(path)
            text_left = 23.0

        p.setPen(fg)
        p.setFont(self.font())
        text_rect = QRectF(text_left, 0, self.width() - text_left - 8, self.height())
        p.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft, self.text())
        p.end()
