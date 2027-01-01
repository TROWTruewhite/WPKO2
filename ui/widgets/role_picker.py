# -*- coding: utf-8 -*-
"""角色选择浮窗：3 列网格 + 滚动 + 固定宽度"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QGridLayout, QScrollArea, QFrame,
)

from ..constants import SCROLL_STYLE, BTN_SECONDARY_QSS
from common.i18n import tr
from .modal_overlay import _ModalOverlay


class RolePickerDialog(_ModalOverlay):
    """
    参数：
        roles   角色 dict 列表
    返回：
        选中角色的 dict（深拷贝）；取消返回 None
    """

    GRID_COLS = 3
    CARD_WIDTH = 420
    ROW_H = 36
    GAP = 8
    MIN_SCROLL_H = 90
    MAX_SCROLL_H = 300

    def __init__(self, parent, font_family, roles):
        self._font_family = font_family
        self._roles = list(roles)
        self._selected = None
        super().__init__(parent, card_width=self.CARD_WIDTH)
        self._build_card_content()

    def _build_card_content(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(14)

        title = QLabel(tr("board_editor_pick_role"))
        title.setStyleSheet(
            "font-size: 17px; font-weight: bold; color: #1a1d24;"
            " background: transparent;"
        )
        lay.addWidget(title)

        n = len(self._roles)
        rows = (n + self.GRID_COLS - 1) // self.GRID_COLS
        ideal_h = rows * self.ROW_H + max(0, rows - 1) * self.GAP
        scroll_h = max(self.MIN_SCROLL_H, min(self.MAX_SCROLL_H, ideal_h))

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet(SCROLL_STYLE)
        scroll.setFixedHeight(scroll_h)

        container = QWidget()
        container.setStyleSheet("background: transparent;")
        grid = QGridLayout(container)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(self.GAP)

        for i, role in enumerate(self._roles):
            name = role.get("name", "?")
            btn = QPushButton(name)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(self.ROW_H)
            btn.setToolTip(
                f"{name}\n{role.get('camp', '')}\n{role.get('desc', '')[:40]}…"
            )
            btn.setStyleSheet("""
                QPushButton {
                    background: #f5f6f8;
                    border: 1px solid rgba(0, 0, 0, 12);
                    border-radius: 10px;
                    padding: 0 10px;
                    font-size: 13px;
                    color: #1a1d24;
                }
                QPushButton:hover {
                    background: #eef3fd;
                    border-color: #5b8def;
                    color: #2f5fc9;
                }
                QPushButton:pressed { background: #dbe7fb; }
            """)
            btn.clicked.connect(
                lambda checked=False, r=role: self._pick(r)
            )
            grid.addWidget(btn, i // self.GRID_COLS, i % self.GRID_COLS)

        for c in range(self.GRID_COLS):
            grid.setColumnStretch(c, 1)

        scroll.setWidget(container)
        lay.addWidget(scroll)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton(tr("editor_cancel"))
        cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_btn.setFixedHeight(38)
        cancel_btn.setMinimumWidth(84)
        cancel_btn.setStyleSheet(BTN_SECONDARY_QSS)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)
        lay.addLayout(btn_row)

    def _pick(self, role):
        if not isinstance(role, dict) or not role:
            return
        self._selected = dict(role)
        self.accept()

    def get_role(self):
        return self._selected