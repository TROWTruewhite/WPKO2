# -*- coding: utf-8 -*-
"""
中间 "&" 符号：自绘文本，支持透明度属性（替代 QGraphicsOpacityEffect）
"""

from PySide6.QtCore import Qt, Property
from PySide6.QtWidgets import QWidget
from PySide6.QtGui import QColor, QPainter, QFont


class AmpLabel(QWidget):
    """自绘 "&" 文字，opacity 属性可直接用于 QPropertyAnimation"""

    def __init__(self, font_family, parent=None):
        super().__init__(parent)
        self._font_family = font_family
        self._opacity = 1.0
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setStyleSheet("background: transparent;")

    def _get_opacity(self):
        return self._opacity

    def _set_opacity(self, v):
        self._opacity = float(v)
        self.update()

    opacity = Property(float, _get_opacity, _set_opacity)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.setOpacity(self._opacity)

        f = QFont(self._font_family)
        f.setPixelSize(26)
        f.setWeight(QFont.Bold)
        p.setFont(f)
        p.setPen(QColor("#f7e8c9"))
        p.drawText(self.rect(), Qt.AlignCenter, "&")
        p.end()