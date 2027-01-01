# -*- coding: utf-8 -*-
"""记录模式的身份分发浮窗：为每个座位手动指定身份。

布局：
    ┌────────────────────────────────────┐
    │ 分发身份                            │
    │ 为板子「xxx」的 9 个座位分配身份…    │
    │ ┌──────────────┬──────────────┐    │
    │ │ 01 号 [下拉]  │ 06 号 [下拉]  │    │
    │ │ 02 号 [下拉]  │ 07 号 [下拉]  │    │
    │ │ ...          │ ...          │    │
    │ └──────────────┴──────────────┘    │
    │ 待分配：狼人 ×2  预言家 ×1          │
    │ [清空] [随机分配]       [取消] [开始] │
    └────────────────────────────────────┘

每个座位一个下拉框；下方实时显示各身份剩余数量，全部分配且数量与板子
完全一致时「开始」按钮才可用。
"""

import random
from collections import Counter

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from common.i18n import tr
from ..constants import BTN_PRIMARY_QSS, BTN_SECONDARY_QSS, SCROLL_STYLE
from .modal_overlay import _ModalOverlay


class RoleAssignDialog(_ModalOverlay):
    CARD_WIDTH = 620
    SCROLL_H = 320

    def __init__(self, parent, board_name, role_specs, seat_count,
                 confirm_text=None, initial_keys=None):
        """role_specs: [{"key", "name", "count", "role"}]；seat_count 为座位总数

        confirm_text  可选，覆盖确认按钮文案
        initial_keys  可选，{座位号: 身份 key}，用于预填（例如随机分配后确认）
        """
        self._board_name = board_name or ""
        self._specs = list(role_specs or [])
        self._seat_count = int(seat_count)
        self._confirm_text = confirm_text or tr("role_assign_confirm")
        self._initial_keys = dict(initial_keys or {})
        self._combos = {}
        self._assignments = None
        super().__init__(parent, card_width=self.CARD_WIDTH)
        self._build_card_content()

    # ==================== 界面 ====================
    def _build_card_content(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)

        title = QLabel(tr("role_assign_title"), self._card)
        title.setStyleSheet(
            "font-size: 18px; font-weight: bold; color: #1a1d24;"
            " background: transparent;"
        )
        lay.addWidget(title)

        hint = QLabel(
            tr("role_assign_hint", board=self._board_name, n=self._seat_count),
            self._card,
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(
            "font-size: 13px; color: #6a6d74; background: transparent;"
        )
        lay.addWidget(hint)

        panel = QFrame(self._card)
        panel.setObjectName("roleAssignPanel")
        panel.setStyleSheet("""
            QFrame#roleAssignPanel {
                background: #f8f9fb;
                border: 1px solid rgba(0, 0, 0, 8);
                border-radius: 12px;
            }
        """)
        pv = QVBoxLayout(panel)
        pv.setContentsMargins(10, 10, 10, 10)
        pv.setSpacing(0)

        scroll = QScrollArea(panel)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet(SCROLL_STYLE)
        scroll.setFixedHeight(self.SCROLL_H)

        container = QWidget()
        container.setStyleSheet("background: transparent;")
        grid = QGridLayout(container)
        grid.setContentsMargins(0, 0, 4, 0)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(8)

        half = (self._seat_count + 1) // 2
        for seat in range(1, self._seat_count + 1):
            if seat <= half:
                col, row = 0, seat - 1
            else:
                col, row = 1, seat - half - 1
            grid.addWidget(self._make_seat_row(seat), row, col)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        scroll.setWidget(container)
        pv.addWidget(scroll)
        lay.addWidget(panel)

        self._status = QLabel(self._card)
        self._status.setWordWrap(True)
        self._status.setMinimumHeight(18)
        lay.addWidget(self._status)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self._btn_clear = QPushButton(tr("role_assign_clear"), self._card)
        self._btn_clear.setCursor(Qt.PointingHandCursor)
        self._btn_clear.setFixedHeight(38)
        self._btn_clear.setAutoDefault(False)
        self._btn_clear.setStyleSheet(BTN_SECONDARY_QSS)
        self._btn_clear.clicked.connect(self._clear_all)
        btn_row.addWidget(self._btn_clear)

        self._btn_random = QPushButton(tr("role_assign_randomize"), self._card)
        self._btn_random.setCursor(Qt.PointingHandCursor)
        self._btn_random.setFixedHeight(38)
        self._btn_random.setAutoDefault(False)
        self._btn_random.setStyleSheet(BTN_SECONDARY_QSS)
        self._btn_random.clicked.connect(self._randomize)
        btn_row.addWidget(self._btn_random)
        btn_row.addStretch(1)

        cancel_btn = QPushButton(tr("editor_cancel"), self._card)
        cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_btn.setFixedHeight(38)
        cancel_btn.setMinimumWidth(88)
        cancel_btn.setAutoDefault(False)
        cancel_btn.setStyleSheet(BTN_SECONDARY_QSS)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        self._btn_ok = QPushButton(self._confirm_text, self._card)
        self._btn_ok.setCursor(Qt.PointingHandCursor)
        self._btn_ok.setFixedHeight(38)
        self._btn_ok.setMinimumWidth(104)
        self._btn_ok.setAutoDefault(False)
        self._btn_ok.setStyleSheet(BTN_PRIMARY_QSS)
        self._btn_ok.clicked.connect(self._on_confirm)
        btn_row.addWidget(self._btn_ok)
        lay.addLayout(btn_row)

        self._refresh_state()

    def _make_seat_row(self, seat):
        row = QWidget(self._card)
        row.setStyleSheet("background: transparent;")
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)

        label = QLabel(tr("role_assign_seat", seat=f"{seat:02d}"), row)
        label.setFixedWidth(56)
        label.setStyleSheet(
            "font-size: 13px; color: #3a3d44; font-weight: 600;"
            " background: transparent;"
        )
        h.addWidget(label)

        combo = QComboBox(row)
        combo.setFixedHeight(34)
        combo.setCursor(Qt.PointingHandCursor)
        combo.setStyleSheet(self._combo_style())
        combo.addItem(tr("role_assign_placeholder"), None)
        for spec in self._specs:
            combo.addItem(spec["name"], spec["key"])
        init_key = self._initial_keys.get(seat)
        if init_key is not None:
            index = combo.findData(init_key)
            if index >= 0:
                combo.setCurrentIndex(index)
        combo.currentIndexChanged.connect(self._on_changed)
        h.addWidget(combo, 1)
        self._combos[seat] = combo
        return row

    @staticmethod
    def _combo_style():
        return """
            QComboBox {
                background: #ffffff;
                border: 1px solid rgba(0, 0, 0, 28);
                border-radius: 8px;
                padding: 0 8px;
                font-size: 13px;
                color: #1a1d24;
            }
            QComboBox:hover { border-color: rgba(0, 0, 0, 65); }
            QComboBox:focus { border-color: #5b8def; }
            QComboBox::drop-down { border: none; width: 22px; }
            QComboBox QAbstractItemView {
                background: #ffffff;
                border: 1px solid rgba(0, 0, 0, 30);
                outline: none;
                selection-background-color: #eef3fd;
                selection-color: #1a1d24;
            }
        """

    # ==================== 状态 ====================
    def _selected_counts(self):
        counts = Counter()
        unassigned = 0
        for combo in self._combos.values():
            key = combo.currentData()
            if key is None:
                unassigned += 1
            else:
                counts[key] += 1
        return counts, unassigned

    def _refresh_state(self):
        counts, unassigned = self._selected_counts()
        need, over = [], []
        for spec in self._specs:
            diff = spec["count"] - counts.get(spec["key"], 0)
            if diff > 0:
                need.append(tr("role_assign_item",
                               name=spec["name"], n=diff))
            elif diff < 0:
                over.append(tr("role_assign_item",
                               name=spec["name"], n=-diff))
        valid = unassigned == 0 and not need and not over

        if valid:
            self._status.setText(tr("role_assign_done"))
            self._status.setStyleSheet(
                "font-size: 12px; color: #2e7d43; font-weight: 600;"
                " background: transparent;"
            )
        else:
            parts = []
            if unassigned:
                parts.append(tr("role_assign_unassigned", n=unassigned))
            if need:
                parts.append(tr("role_assign_remaining",
                                text="  ".join(need)))
            if over:
                parts.append(tr("role_assign_excess",
                                text="  ".join(over)))
            self._status.setText("；".join(parts))
            self._status.setStyleSheet(
                "font-size: 12px; color: #6a6d74; background: transparent;"
            )
        self._btn_ok.setEnabled(valid)

    def _on_changed(self, *_):
        self._refresh_state()

    # ==================== 快捷操作 ====================
    def _clear_all(self):
        for combo in self._combos.values():
            combo.blockSignals(True)
            combo.setCurrentIndex(0)
            combo.blockSignals(False)
        self._refresh_state()

    def _randomize(self):
        pool = []
        for spec in self._specs:
            pool.extend([spec["key"]] * int(spec["count"]))
        random.shuffle(pool)
        for seat in sorted(self._combos):
            combo = self._combos[seat]
            key = pool.pop(0) if pool else None
            index = combo.findData(key) if key is not None else 0
            combo.blockSignals(True)
            combo.setCurrentIndex(max(0, index))
            combo.blockSignals(False)
        self._refresh_state()

    def _on_confirm(self):
        if not self._btn_ok.isEnabled():
            return
        spec_by_key = {s["key"]: s["role"] for s in self._specs}
        assignments = {}
        for seat, combo in self._combos.items():
            role = spec_by_key.get(combo.currentData())
            if role is not None:
                assignments[seat] = dict(role)
        self._assignments = assignments
        self.accept()

    def get_assignments(self):
        """确认后返回 {座位号: 角色 dict}；取消时为 None"""
        return self._assignments
