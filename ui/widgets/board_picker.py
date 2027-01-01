# -*- coding: utf-8 -*-
"""选择板子浮窗：列表展示板子名 + 人数 + 星级"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QScrollArea, QFrame,
)

from common.i18n import tr
from ..constants import SCROLL_STYLE, BTN_SECONDARY_QSS, stars_text
from .modal_overlay import _ModalOverlay


class BoardPickerDialog(_ModalOverlay):
    CARD_WIDTH = 460
    ROW_H = 68
    GAP = 10
    MIN_SCROLL_H = 120
    MAX_SCROLL_H = 360

    def __init__(self, parent, boards):
        self._boards = list(boards or [])
        self._selected = None
        super().__init__(parent, card_width=self.CARD_WIDTH)
        self._build_card_content()

    def _build_card_content(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(14)

        title = QLabel(tr("board_picker_title"))
        title.setStyleSheet(
            "font-size: 17px; font-weight: bold; color: #1a1d24;"
            " background: transparent;"
        )
        lay.addWidget(title)

        if not self._boards:
            empty = QLabel(tr("board_picker_empty"))
            empty.setAlignment(Qt.AlignCenter)
            empty.setWordWrap(True)
            empty.setStyleSheet(
                "color: #909098; font-size: 13px; padding: 40px 0;"
                " background: transparent;"
            )
            lay.addWidget(empty)

            btn_row = QHBoxLayout()
            btn_row.addStretch(1)
            cancel = QPushButton(tr("editor_cancel"))
            cancel.setCursor(Qt.PointingHandCursor)
            cancel.setFixedHeight(38)
            cancel.setMinimumWidth(84)
            cancel.setStyleSheet(BTN_SECONDARY_QSS)
            cancel.clicked.connect(self.reject)
            btn_row.addWidget(cancel)
            lay.addLayout(btn_row)
            return

        # 板子列表
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet(SCROLL_STYLE)

        n = len(self._boards)
        ideal_h = n * self.ROW_H + max(0, n - 1) * self.GAP
        scroll.setFixedHeight(min(self.MAX_SCROLL_H,
                                  max(self.MIN_SCROLL_H, ideal_h)))

        container = QWidget()
        container.setStyleSheet("background: transparent;")
        cl = QVBoxLayout(container)
        cl.setContentsMargins(0, 0, 8, 0)
        cl.setSpacing(self.GAP)

        for b in self._boards:
            cl.addWidget(self._make_row(b))
        cl.addStretch(1)

        scroll.setWidget(container)
        lay.addWidget(scroll)

        # 底部取消
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel = QPushButton(tr("editor_cancel"))
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.setFixedHeight(38)
        cancel.setMinimumWidth(84)
        cancel.setStyleSheet(BTN_SECONDARY_QSS)
        cancel.clicked.connect(self.reject)
        btn_row.addWidget(cancel)
        lay.addLayout(btn_row)

    def _make_row(self, board):
        name = board.get("name", "?")
        total = 0
        for r in board.get("roles", []) or []:
            try:
                total += int(r.get("count", 0))
            except (TypeError, ValueError):
                pass
        try:
            stars_n = int(board.get("stars", 0) or 0)
        except (TypeError, ValueError):
            stars_n = 0
        stars_str = stars_text(stars_n) if stars_n else ""

        btn = QPushButton()
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFixedHeight(self.ROW_H)
        btn.setStyleSheet("""
            QPushButton {
                background: #ffffff;
                border: 1px solid rgba(0, 0, 0, 18);
                border-radius: 12px;
                text-align: left;
                padding: 0 14px;
            }
            QPushButton:hover {
                background: #f5f9ff;
                border-color: #5b8def;
            }
            QPushButton:pressed { background: #e6ecf4; }
        """)

        row = QHBoxLayout(btn)
        row.setContentsMargins(10, 8, 10, 8)
        row.setSpacing(8)

        # 左：名称 + 人数
        col = QVBoxLayout()
        col.setSpacing(3)
        n_lbl = QLabel(name)
        n_lbl.setStyleSheet(
            "color: #1a1d24; font-size: 14px; font-weight: bold;"
            " background: transparent;"
        )
        sub = QLabel(tr("board_player_count", n=total))
        sub.setStyleSheet(
            "color: #909098; font-size: 12px; background: transparent;"
        )
        # 让内部文字不拦截点击，整行可点
        n_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        sub.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        col.addWidget(n_lbl)
        col.addWidget(sub)
        row.addLayout(col, 1)

        # 右：星级 + 指示箭头
        if stars_str:
            s_lbl = QLabel(stars_str)
            s_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            s_lbl.setStyleSheet(
                "color: #e0a030; font-size: 14px; background: transparent;"
            )
            row.addWidget(s_lbl, 0, Qt.AlignRight | Qt.AlignVCenter)

        chevron = QLabel("›")
        chevron.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        chevron.setStyleSheet(
            "color: #c0c3ca; font-size: 18px; background: transparent;"
        )
        row.addWidget(chevron, 0, Qt.AlignRight | Qt.AlignVCenter)

        btn.clicked.connect(
            lambda checked=False, b=board: self._pick(b)
        )
        return btn

    def _pick(self, board):
        self._selected = board
        self.accept()

    def get_board(self):
        return self._selected