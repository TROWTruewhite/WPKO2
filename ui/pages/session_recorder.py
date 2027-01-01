# -*- coding: utf-8 -*-
"""对局记录器：占满整个 LOG 区域，左输步骤右预览"""

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget, QLabel, QLineEdit, QTextEdit, QPushButton,
    QVBoxLayout, QHBoxLayout, QFrame, QSizePolicy,
)
from PySide6.QtGui import QFont

from common.i18n import tr
from common.step_parser import render_description
from ..constants import (
    SCROLL_STYLE, BTN_PRIMARY_QSS, BTN_SECONDARY_QSS, LINE_EDIT_QSS,
)


class SessionRecorderPage(QWidget):
    """左侧输步骤、右侧实时预览；顶部名称 + 板子信息 + 结束/返回"""

    finished = Signal(dict)   # 保存 → 传 log dict
    cancelled = Signal()      # 放弃 → 回主页

    def __init__(self, font_family, board, initial_name="", parent=None):
        super().__init__(parent)
        self._font_family = font_family
        self._board = board or {}
        self._initial_name = initial_name or ""
        self.setStyleSheet("background: transparent;")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 14, 20, 20)
        root.setSpacing(12)

        # ---- 顶栏（卡片） ----
        top_card = QFrame()
        top_card.setObjectName("recCard")
        top_card.setStyleSheet("""
            QFrame#recCard {
                background: #ffffff;
                border: 1px solid rgba(0, 0, 0, 12);
                border-radius: 14px;
            }
        """)
        top = QHBoxLayout(top_card)
        top.setContentsMargins(12, 10, 12, 10)
        top.setSpacing(10)

        back_btn = QPushButton("←")
        back_btn.setFixedSize(38, 38)
        back_btn.setCursor(Qt.PointingHandCursor)
        back_btn.setStyleSheet("""
            QPushButton {
                background: rgba(0, 0, 0, 6);
                border: none;
                border-radius: 10px;
                color: #1a1d24;
                font-size: 16px;
                font-weight: bold;
            }
            QPushButton:hover { background: rgba(0, 0, 0, 16); }
            QPushButton:pressed { background: rgba(0, 0, 0, 26); }
        """)
        back_btn.clicked.connect(self._on_back)
        top.addWidget(back_btn)

        name_label = QLabel(tr("recorder_name_label"))
        name_label.setStyleSheet(
            "color: #6a6d74; font-size: 12px; background: transparent;"
        )
        top.addWidget(name_label)

        default_name = self._initial_name or self._make_default_name()
        self._name_edit = QLineEdit(default_name)
        self._name_edit.setFixedHeight(38)
        self._name_edit.setMinimumWidth(220)
        self._name_edit.setStyleSheet(LINE_EDIT_QSS)
        top.addWidget(self._name_edit, 1)

        board_name = self._board.get("name", "—")
        board_total = 0
        for r in self._board.get("roles", []) or []:
            try:
                board_total += int(r.get("count", 0))
            except (TypeError, ValueError):
                pass
        board_info = QLabel(
            f"{board_name}  ·  "
            f"{tr('board_player_count', n=board_total)}"
        )
        board_info.setStyleSheet("""
            QLabel {
                color: #5a5d64;
                font-size: 12px;
                background: #f5f6f8;
                border: 1px solid rgba(0, 0, 0, 8);
                border-radius: 10px;
                padding: 7px 12px;
            }
        """)
        top.addWidget(board_info)

        finish_btn = QPushButton(tr("recorder_finish"))
        finish_btn.setCursor(Qt.PointingHandCursor)
        finish_btn.setFixedHeight(38)
        finish_btn.setMinimumWidth(100)
        finish_btn.setStyleSheet(BTN_PRIMARY_QSS)
        finish_btn.clicked.connect(self._on_finish)
        top.addWidget(finish_btn)
        root.addWidget(top_card)

        # ---- 主体：左输入 / 右预览（两块面板卡片） ----
        body = QHBoxLayout()
        body.setSpacing(12)

        def _panel():
            panel = QFrame()
            panel.setObjectName("recPanel")
            panel.setStyleSheet("""
                QFrame#recPanel {
                    background: #fafbfc;
                    border: 1px solid rgba(0, 0, 0, 10);
                    border-radius: 14px;
                }
            """)
            return panel

        # 左
        left_panel = _panel()
        left = QVBoxLayout(left_panel)
        left.setContentsMargins(12, 10, 12, 12)
        left.setSpacing(8)
        left_label = QLabel(tr("recorder_steps_label"))
        left_label.setStyleSheet(
            "color: #6a6d74; font-size: 12px; font-weight: 600;"
            " background: transparent;"
        )
        left.addWidget(left_label)

        self._steps_edit = QTextEdit()
        self._steps_edit.setPlaceholderText(
            tr("recorder_steps_placeholder")
        )
        self._steps_edit.setStyleSheet(f"""
            QTextEdit {{
                background: #ffffff;
                border: 1px solid rgba(0, 0, 0, 12);
                border-radius: 10px;
                padding: 10px 12px;
                font-family: "{font_family}";
                font-size: 13px;
                color: #1a1d24;
            }}
            QTextEdit:hover {{ border-color: rgba(0, 0, 0, 40); }}
            QTextEdit:focus {{ border-color: #5b8def; }}
        """)
        self._steps_edit.textChanged.connect(self._refresh_preview)
        left.addWidget(self._steps_edit, 1)
        body.addWidget(left_panel, 1)

        # 右
        right_panel = _panel()
        right = QVBoxLayout(right_panel)
        right.setContentsMargins(12, 10, 12, 12)
        right.setSpacing(8)
        right_label = QLabel(tr("recorder_preview_label"))
        right_label.setStyleSheet(
            "color: #6a6d74; font-size: 12px; font-weight: 600;"
            " background: transparent;"
        )
        right.addWidget(right_label)

        self._preview = QTextEdit()
        self._preview.setReadOnly(True)
        self._preview.setStyleSheet(f"""
            QTextEdit {{
                background: #ffffff;
                border: 1px solid rgba(0, 0, 0, 10);
                border-radius: 10px;
                padding: 10px 12px;
                font-family: "{font_family}";
                font-size: 13px;
                color: #3a3d44;
            }}
        """)
        self._preview.setPlainText(tr("recorder_no_preview"))
        right.addWidget(self._preview, 1)
        body.addWidget(right_panel, 1)

        root.addLayout(body, 1)

    # ==================== 工具 ====================
    def _make_default_name(self):
        return (
            f"{tr('log_default_name')} "
            f"{datetime.now().strftime('%Y-%m-%d')}"
        )

    def _get_steps(self):
        text = self._steps_edit.toPlainText()
        lines = [s.rstrip() for s in text.splitlines()]
        return [s for s in lines if s.strip()]

    def _refresh_preview(self):
        steps = self._get_steps()
        if not steps:
            self._preview.setPlainText(tr("recorder_no_preview"))
            return
        self._preview.setPlainText(render_description(steps))

    # ==================== 事件 ====================
    def _on_back(self):
        from ..widgets import ConfirmDialog
        if not ConfirmDialog.ask(
            self,
            tr("recorder_discard_title"),
            tr("recorder_discard_message"),
            confirm_text=tr("recorder_discard_confirm"),
            danger=True,
        ):
            return
        self.cancelled.emit()

    def _on_finish(self):
        name = self._name_edit.text().strip() or self._make_default_name()
        steps = self._get_steps()

        board_total = 0
        for r in self._board.get("roles", []) or []:
            try:
                board_total += int(r.get("count", 0))
            except (TypeError, ValueError):
                pass

        log_dict = {
            "name": name,
            "date": datetime.now().strftime("%Y-%m-%d"),
            "board_name": self._board.get("name", ""),
            "board_total": board_total,
            "result": "",
            "players": [],
            "steps": steps,
        }
        self.finished.emit(log_dict)