# -*- coding: utf-8 -*-
"""单行文本输入浮窗：用于改名 / 输入简短文本"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QLabel, QLineEdit, QPushButton, QVBoxLayout, QHBoxLayout,
)

from common.i18n import tr
from ..constants import BTN_PRIMARY_QSS, BTN_SECONDARY_QSS, LINE_EDIT_QSS
from .modal_overlay import _ModalOverlay


class TextInputDialog(_ModalOverlay):
    """标题 + 提示 + 单行输入 + 取消/确定"""

    def __init__(self, parent, title, hint="", initial_text="",
                 confirm_text=None, placeholder=""):
        self._title_text = title
        self._hint_text = hint or ""
        self._initial = initial_text or ""
        self._confirm_text = confirm_text or tr("editor_save")
        self._placeholder = placeholder
        super().__init__(parent, card_width=440)
        self._build_card_content()

    def _build_card_content(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(28, 26, 28, 24)
        lay.setSpacing(12)

        title = QLabel(self._title_text)
        title.setWordWrap(True)
        title.setStyleSheet(
            "font-size: 18px; font-weight: bold; color: #1a1d24;"
            " background: transparent;"
        )
        lay.addWidget(title)

        if self._hint_text:
            hint = QLabel(self._hint_text)
            hint.setWordWrap(True)
            hint.setStyleSheet(
                "font-size: 13px; color: #6a6d74; background: transparent;"
            )
            lay.addWidget(hint)

        self._edit = QLineEdit(self._initial)
        self._edit.setFixedHeight(42)
        self._edit.setStyleSheet(LINE_EDIT_QSS)
        if self._placeholder:
            self._edit.setPlaceholderText(self._placeholder)
        self._edit.returnPressed.connect(self._on_confirm)
        self._edit.textChanged.connect(self._sync_confirm)
        lay.addWidget(self._edit)

        lay.addSpacing(8)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)

        cancel_btn = QPushButton(tr("editor_cancel"))
        cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_btn.setFixedHeight(40)
        cancel_btn.setMinimumWidth(92)
        cancel_btn.setAutoDefault(False)
        cancel_btn.setStyleSheet(BTN_SECONDARY_QSS)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        self._confirm_btn = QPushButton(self._confirm_text)
        self._confirm_btn.setCursor(Qt.PointingHandCursor)
        self._confirm_btn.setFixedHeight(40)
        self._confirm_btn.setMinimumWidth(98)
        self._confirm_btn.setAutoDefault(False)
        self._confirm_btn.setStyleSheet(BTN_PRIMARY_QSS)
        self._confirm_btn.clicked.connect(self._on_confirm)
        btn_row.addWidget(self._confirm_btn)

        lay.addLayout(btn_row)
        self._sync_confirm()

    def showEvent(self, event):
        super().showEvent(event)
        self._edit.setFocus()
        self._edit.selectAll()

    # ==================== 交互 ====================
    def _sync_confirm(self, *_):
        self._confirm_btn.setEnabled(bool(self._edit.text().strip()))

    def _on_confirm(self):
        if not self._edit.text().strip():
            self._edit.setFocus()
            return
        self.accept()

    # ==================== 结果 ====================
    def get_text(self):
        return self._edit.text().strip()
