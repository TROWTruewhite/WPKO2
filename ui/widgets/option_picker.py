# -*- coding: utf-8 -*-
"""
通用选项选择浮窗

两种模式：
    single  单选，点一项立即返回
    multi   多选，勾选后点「确定」返回

替代 QMenu 做下拉菜单：导入模式、导出范围、标签筛选都用它。

依赖：
    ..constants    → SCROLL_STYLE
    ..i18n         → tr
    .modal_overlay → _ModalOverlay
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QScrollArea, QFrame, QDialog,
)

from ..constants import SCROLL_STYLE, BTN_PRIMARY_QSS, BTN_SECONDARY_QSS
from common.i18n import tr
from .modal_overlay import _ModalOverlay


class OptionPickerDialog(_ModalOverlay):
    """
    参数：
        options        list[(key, label)]
        mode           "single" | "multi"
        checked_keys   多选时初始勾选集合
    """

    CARD_WIDTH = 380
    ROW_H = 42
    MAX_HEIGHT = 320

    def __init__(self, parent, title, options,
                 mode="single", checked_keys=None):
        self._title = title
        self._options = list(options)
        self._mode = mode
        self._checked = set(checked_keys or [])
        self._result = None

        super().__init__(parent, card_width=self.CARD_WIDTH)
        self._build_card_content()

    # ---------- 界面 ----------
    def _build_card_content(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(14)

        title = QLabel(self._title)
        title.setStyleSheet(
            "font-size: 17px; font-weight: bold; color: #1a1d24;"
            " background: transparent;"
        )
        lay.addWidget(title)

        # 选项滚动区
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet(SCROLL_STYLE)
        n = len(self._options)
        ideal_h = n * self.ROW_H + max(0, n - 1) * 8
        scroll.setFixedHeight(min(self.MAX_HEIGHT, max(96, ideal_h)))

        container = QWidget()
        container.setStyleSheet("background: transparent;")
        c_lay = QVBoxLayout(container)
        c_lay.setContentsMargins(0, 0, 6, 0)
        c_lay.setSpacing(8)

        self._btn_map = {}
        self._labels = {}
        for key, label in self._options:
            self._labels[key] = label
            btn = QPushButton()
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(self.ROW_H)
            if self._mode == "single":
                btn.setText(label)
                btn.setStyleSheet(self._single_btn_style())
                btn.clicked.connect(
                    lambda checked=False, k=key: self._on_single(k)
                )
            else:
                btn.setCheckable(True)
                btn.setChecked(key in self._checked)
                btn.setText(self._multi_label(label, key in self._checked))
                btn.setStyleSheet(self._multi_btn_style())
                btn.toggled.connect(
                    lambda checked, k=key: self._on_multi(k, checked)
                )
            c_lay.addWidget(btn)
            self._btn_map[key] = btn

        c_lay.addStretch(1)
        scroll.setWidget(container)
        lay.addWidget(scroll)

        # 底部按钮
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)

        if self._mode == "multi":
            clear_btn = QPushButton(tr("filter_clear"))
            clear_btn.setCursor(Qt.PointingHandCursor)
            clear_btn.setFixedHeight(38)
            clear_btn.setMinimumWidth(84)
            clear_btn.setStyleSheet(BTN_SECONDARY_QSS)
            clear_btn.clicked.connect(self._on_clear)
            btn_row.addWidget(clear_btn)

        cancel_btn = QPushButton(tr("editor_cancel"))
        cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_btn.setFixedHeight(38)
        cancel_btn.setMinimumWidth(84)
        cancel_btn.setStyleSheet(BTN_SECONDARY_QSS)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        if self._mode == "multi":
            ok_btn = QPushButton(tr("editor_save"))
            ok_btn.setCursor(Qt.PointingHandCursor)
            ok_btn.setFixedHeight(38)
            ok_btn.setMinimumWidth(88)
            ok_btn.setStyleSheet(BTN_PRIMARY_QSS)
            ok_btn.clicked.connect(self._on_confirm)
            btn_row.addWidget(ok_btn)

        lay.addLayout(btn_row)

    # ---------- 事件 ----------
    def _multi_label(self, label, checked):
        return f"✓  {label}" if checked else label

    def _on_single(self, key):
        self._result = key
        self.accept()

    def _on_multi(self, key, checked):
        if checked:
            self._checked.add(key)
        else:
            self._checked.discard(key)
        btn = self._btn_map.get(key)
        if btn is not None:
            btn.setText(
                self._multi_label(self._labels.get(key, ""), checked))

    def _on_clear(self):
        self._checked = set()
        for btn in self._btn_map.values():
            btn.setChecked(False)

    def _on_confirm(self):
        self._result = set(self._checked)
        self.accept()

    # ---------- 样式 ----------
    def _single_btn_style(self):
        return """
            QPushButton {
                background: #f5f6f8;
                border: 1px solid rgba(0, 0, 0, 12);
                border-radius: 10px;
                padding: 0 14px;
                font-size: 13px;
                color: #1a1d24;
                text-align: left;
            }
            QPushButton:hover {
                background: #eef3fd;
                border-color: #5b8def;
                color: #2f5fc9;
            }
            QPushButton:pressed { background: #dbe7fb; }
        """

    def _multi_btn_style(self):
        return """
            QPushButton {
                background: #ffffff;
                border: 1px solid rgba(0, 0, 0, 18);
                border-radius: 10px;
                padding: 0 14px;
                font-size: 13px;
                color: #1a1d24;
                text-align: left;
            }
            QPushButton:hover {
                background: rgba(91, 141, 239, 16);
                border-color: #5b8def;
            }
            QPushButton:checked {
                background: #5b8def;
                border-color: #5b8def;
                color: #ffffff;
                font-weight: bold;
            }
        """

    # ---------- 静态便捷 ----------
    @staticmethod
    def pick_single(parent, title, options):
        dlg = OptionPickerDialog(parent, title, options, mode="single")
        if dlg.exec() == QDialog.Accepted:
            return dlg._result
        return None

    @staticmethod
    def pick_multi(parent, title, options, checked_keys=None):
        dlg = OptionPickerDialog(
            parent, title, options, mode="multi",
            checked_keys=checked_keys,
        )
        if dlg.exec() == QDialog.Accepted:
            return dlg._result
        return None