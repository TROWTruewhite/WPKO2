# -*- coding: utf-8 -*-
"""星级选择器：5 颗可点击的星，用于板子难度 / 水平评价"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QWidget, QPushButton, QHBoxLayout
from .. import theme


class StarRatingWidget(QWidget):
    """
    值范围 0~max_stars：
        0  表示未评级
        N  表示 N 星（1 <= N <= max_stars）
    点击第 N 颗设为 N 星；再次点击同一颗清为 0。
    """

    valueChanged = Signal(int)

    def __init__(self, value=0, max_stars=5, parent=None):
        super().__init__(parent)
        self._max = max_stars
        try:
            v = int(value or 0)
        except (TypeError, ValueError):
            v = 0
        self._value = max(0, min(max_stars, v))

        self.setStyleSheet("background: transparent;")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)

        self._btns = []
        for i in range(max_stars):
            btn = QPushButton("★")
            btn.setFixedSize(30, 32)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(
                lambda _=False, idx=i + 1: self._on_click(idx)
            )
            lay.addWidget(btn)
            self._btns.append(btn)
        lay.addStretch(1)

        self._refresh()

    def _on_click(self, idx):
        if self._value == idx:
            self._value = 0
        else:
            self._value = idx
        self._refresh()
        self.valueChanged.emit(self._value)

    def _refresh(self):
        for i, btn in enumerate(self._btns):
            active = (i < self._value)
            empty_color = "#4a5060" if theme.is_dark() else "#d0d3d8"
            color = theme.WARNING if active else empty_color
            btn.setStyleSheet(f"""
                QPushButton {{
                    background: transparent;
                    border: none;
                    color: {color};
                    font-size: 22px;
                    padding: 0;
                }}
                QPushButton:hover {{ color: #e0a030; }}
            """)

    def value(self):
        return self._value

    def setValue(self, v):
        try:
            v = int(v or 0)
        except (TypeError, ValueError):
            v = 0
        self._value = max(0, min(self._max, v))
        self._refresh()
        self.valueChanged.emit(self._value)