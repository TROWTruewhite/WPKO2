# -*- coding: utf-8 -*-
"""开始记录前询问命名：可以现在命名，也可以稍后命名"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QLabel, QLineEdit, QPushButton, QVBoxLayout, QHBoxLayout,
)

from common.i18n import tr
from ..constants import (
    BTN_PRIMARY_QSS, BTN_SECONDARY_QSS, LINE_EDIT_QSS,
)
from .modal_overlay import _ModalOverlay


class StartSessionDialog(_ModalOverlay):
    """
    返回值（通过 get_result()）：
        {"name": str, "skipped": bool}
        skipped=True  → 使用默认名，不弹二次命名
        skipped=False → 使用用户输入（空 → 默认名）
    """

    CARD_WIDTH = 460

    def __init__(self, parent, board_name, board_total):
        self._board_name = board_name
        self._board_total = board_total
        self._result = None
        super().__init__(parent, card_width=self.CARD_WIDTH)
        self._build_card_content()

    def _build_card_content(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(28, 26, 28, 24)
        lay.setSpacing(12)

        title = QLabel(tr("start_session_title"))
        title.setStyleSheet(
            "font-size: 19px; font-weight: bold; color: #1a1d24;"
            " background: transparent;"
        )
        lay.addWidget(title)

        info = QLabel(
            f"{self._board_name}  ·  "
            f"{tr('board_player_count', n=self._board_total)}"
        )
        info.setStyleSheet(
            "font-size: 13px; color: #4a4e57;"
            " background: #f5f6f8;"
            " border: 1px solid rgba(0, 0, 0, 8);"
            " border-radius: 10px; padding: 9px 12px;"
        )
        lay.addWidget(info)

        hint = QLabel(tr("start_session_hint"))
        hint.setStyleSheet(
            "font-size: 12px; color: #909098; background: transparent;"
        )
        lay.addWidget(hint)

        self._name_edit = QLineEdit()
        self._name_edit.setPlaceholderText(
            tr("start_session_placeholder")
        )
        self._name_edit.setFixedHeight(42)
        self._name_edit.setStyleSheet(LINE_EDIT_QSS)
        self._name_edit.returnPressed.connect(self._on_begin)
        lay.addWidget(self._name_edit)

        lay.addSpacing(8)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)

        later_btn = QPushButton(tr("start_session_later"))
        later_btn.setCursor(Qt.PointingHandCursor)
        later_btn.setFixedHeight(40)
        later_btn.setMinimumWidth(100)
        later_btn.setAutoDefault(False)
        later_btn.setStyleSheet(BTN_SECONDARY_QSS)
        later_btn.clicked.connect(self._on_later)

        begin_btn = QPushButton(tr("start_session_begin"))
        begin_btn.setCursor(Qt.PointingHandCursor)
        begin_btn.setFixedHeight(40)
        begin_btn.setMinimumWidth(104)
        begin_btn.setAutoDefault(False)
        begin_btn.setStyleSheet(BTN_PRIMARY_QSS)
        begin_btn.setDefault(True)
        begin_btn.clicked.connect(self._on_begin)

        btn_row.addWidget(later_btn)
        btn_row.addWidget(begin_btn)
        lay.addLayout(btn_row)

    def _on_later(self):
        self._result = {"name": "", "skipped": True}
        self.accept()

    def _on_begin(self):
        self._result = {
            "name": self._name_edit.text().strip(),
            "skipped": False,
        }
        self.accept()

    def get_result(self):
        return self._result

    def showEvent(self, event):
        super().showEvent(event)
        self._name_edit.setFocus()