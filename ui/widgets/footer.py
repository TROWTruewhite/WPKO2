# -*- coding: utf-8 -*-
"""
底栏 "Click to Choose" + 呼吸文字标签

依赖：
    ..constants  → FOOTER_HEIGHT
"""

from PySide6.QtCore import Qt, Property, QPropertyAnimation, QEasingCurve
from PySide6.QtWidgets import QWidget, QLabel, QVBoxLayout
from PySide6.QtGui import QColor, QPainter, QFont

from ..constants import FOOTER_HEIGHT
from common.i18n import tr


# ==================== 呼吸文字 ====================
class PulseLabel(QLabel):
    """自绘透明度呼吸的文字标签，不依赖 QGraphicsOpacityEffect"""

    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignCenter)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setStyleSheet("background: transparent;")

        f = self.font()
        f.setPixelSize(13)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 3)
        self.setFont(f)

        self._alpha = 0.62

        self._anim = QPropertyAnimation(self, b"textAlpha", self)
        self._anim.setDuration(2600)
        self._anim.setKeyValueAt(0.0, 0.62)
        self._anim.setKeyValueAt(0.5, 1.00)
        self._anim.setKeyValueAt(1.0, 0.62)
        self._anim.setEasingCurve(QEasingCurve.InOutSine)
        self._anim.setLoopCount(-1)
        self._anim.start()

    def _get_text_alpha(self):
        return self._alpha

    def _set_text_alpha(self, v):
        self._alpha = float(v)
        self.update()

    textAlpha = Property(float, _get_text_alpha, _set_text_alpha)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.setOpacity(self._alpha)
        p.setPen(QColor("#d6dde8"))
        p.setFont(self.font())
        p.drawText(self.rect(), Qt.AlignCenter, self.text())
        p.end()


# ==================== 底栏 ====================
class Footer(QWidget):
    """
    固定在主窗口底部的细条，高度 FOOTER_HEIGHT。
    Stage 在展开 Kits 时通过 set_content_visible(False) 让它消失，
    收起时再恢复。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(FOOTER_HEIGHT)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self._pulse = PulseLabel(tr("footer_click_to_choose"), self)
        lay.addWidget(self._pulse)

    def set_content_visible(self, visible):
        self.setVisible(bool(visible))