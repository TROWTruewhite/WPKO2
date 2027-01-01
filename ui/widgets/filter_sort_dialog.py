# -*- coding: utf-8 -*-
"""
筛选与排序浮窗

布局：
    ┌──────────────┬──────────────┐
    │ 筛选          │ 排序          │
    │ [ ] 攻击牌    │ ○ 名称        │
    │ [ ] 治疗牌    │ ● 阵营  ↓     │
    │ ... (滚动)   │ ○ 标签数      │
    └──────────────┴──────────────┘
              [清除] [取消] [确定]

左侧多选筛选；右侧单选排序字段，选中的行末尾出现方向切换按钮。
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QScrollArea, QFrame, QDialog,
)

from ..constants import (
    SCROLL_STYLE, BTN_PRIMARY_QSS, BTN_SECONDARY_QSS,
)
from common.i18n import tr
from .modal_overlay import _ModalOverlay


class FilterSortDialog(_ModalOverlay):
    CARD_WIDTH = 660
    CARD_HEIGHT = 480
    SCROLL_H = 320

    def __init__(self, parent, title,
                 tag_options,
                 sort_fields,
                 checked_tags=None,
                 sort_rule=None):
        """
        sort_rule: {"field": str, "reverse": bool} 或 None
        """
        self._title_text = title
        self._tag_options = list(tag_options or [])
        self._sort_fields = list(sort_fields or [])
        self._checked_tags = set(checked_tags or [])

        if sort_rule:
            self._sort_field = sort_rule.get("field")
            self._sort_reverse = bool(sort_rule.get("reverse"))
        else:
            self._sort_field = None
            self._sort_reverse = False

        self._result = None
        super().__init__(parent, card_width=self.CARD_WIDTH)
        self._card.setFixedHeight(self.CARD_HEIGHT)
        self._build_card_content()

    # ==================== 界面 ====================
    def _build_card_content(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(14)

        title = QLabel(self._title_text)
        title.setStyleSheet(
            "font-size: 17px; font-weight: bold; color: #1a1d24;"
            " background: transparent;"
        )
        lay.addWidget(title)

        body = QHBoxLayout()
        body.setSpacing(14)
        body.addWidget(self._build_left_column(), 1)
        body.addWidget(self._build_right_column(), 1)
        lay.addLayout(body, 1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)

        clear_btn = QPushButton(tr("filter_clear"))
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.setFixedHeight(38)
        clear_btn.setMinimumWidth(88)
        clear_btn.setStyleSheet(BTN_SECONDARY_QSS)
        clear_btn.clicked.connect(self._on_clear)
        btn_row.addWidget(clear_btn)

        cancel_btn = QPushButton(tr("editor_cancel"))
        cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_btn.setFixedHeight(38)
        cancel_btn.setMinimumWidth(88)
        cancel_btn.setStyleSheet(BTN_SECONDARY_QSS)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        ok_btn = QPushButton(tr("editor_save"))
        ok_btn.setCursor(Qt.PointingHandCursor)
        ok_btn.setFixedHeight(38)
        ok_btn.setMinimumWidth(92)
        ok_btn.setStyleSheet(BTN_PRIMARY_QSS)
        ok_btn.clicked.connect(self._on_confirm)
        btn_row.addWidget(ok_btn)

        lay.addLayout(btn_row)

    def _build_panel(self):
        panel = QFrame()
        panel.setStyleSheet("""
            QFrame#filterPanel {
                background: #f8f9fb;
                border: 1px solid rgba(0, 0, 0, 8);
                border-radius: 12px;
            }
        """)
        panel.setObjectName("filterPanel")
        return panel

    def _build_left_column(self):
        wrap = self._build_panel()
        v = QVBoxLayout(wrap)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(8)

        section = QLabel(tr("filter_section"))
        section.setStyleSheet(
            "color: #6a6d74; font-size: 12px; font-weight: 600;"
            " background: transparent;"
        )
        v.addWidget(section)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet(SCROLL_STYLE)
        scroll.setFixedHeight(self.SCROLL_H)

        container = QWidget()
        container.setStyleSheet("background: transparent;")
        self._tags_layout = QVBoxLayout(container)
        self._tags_layout.setContentsMargins(0, 0, 4, 0)
        self._tags_layout.setSpacing(8)
        self._tags_layout.addStretch(1)
        scroll.setWidget(container)
        v.addWidget(scroll)

        self._rebuild_tag_buttons()
        return wrap

    def _build_right_column(self):
        wrap = self._build_panel()
        v = QVBoxLayout(wrap)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(8)

        section = QLabel(tr("sort_section"))
        section.setStyleSheet(
            "color: #6a6d74; font-size: 12px; font-weight: 600;"
            " background: transparent;"
        )
        v.addWidget(section)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet(SCROLL_STYLE)
        scroll.setFixedHeight(self.SCROLL_H)

        container = QWidget()
        container.setStyleSheet("background: transparent;")
        self._sort_layout = QVBoxLayout(container)
        self._sort_layout.setContentsMargins(0, 0, 4, 0)
        self._sort_layout.setSpacing(8)
        self._sort_layout.addStretch(1)
        scroll.setWidget(container)
        v.addWidget(scroll)

        self._rebuild_sort_rows()
        return wrap

    # ==================== 筛选区 ====================
    def _rebuild_tag_buttons(self):
        while self._tags_layout.count():
            item = self._tags_layout.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()

        for tid, label in self._tag_options:
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setChecked(tid in self._checked_tags)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(36)
            btn.setStyleSheet(self._toggle_btn_style())
            btn.toggled.connect(
                lambda checked, t=tid: self._on_tag_toggled(t, checked)
            )
            self._tags_layout.addWidget(btn)
        self._tags_layout.addStretch(1)

    def _on_tag_toggled(self, tid, checked):
        if checked:
            self._checked_tags.add(tid)
        else:
            self._checked_tags.discard(tid)

    # ==================== 排序区 ====================
    def _rebuild_sort_rows(self):
        while self._sort_layout.count():
            item = self._sort_layout.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()

        for field in self._sort_fields:
            fid = field["id"]
            row = self._make_sort_row(fid, field["label"])
            self._sort_layout.addWidget(row)
        self._sort_layout.addStretch(1)

    def _make_sort_row(self, fid, label):
        selected = (fid == self._sort_field)
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        row_lay = QHBoxLayout(row)
        row_lay.setContentsMargins(0, 0, 0, 0)
        row_lay.setSpacing(6)

        btn = QPushButton(label)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFixedHeight(36)
        btn.setCheckable(True)
        btn.setChecked(selected)
        btn.setStyleSheet(self._toggle_btn_style())
        btn.clicked.connect(
            lambda checked=False, f=fid: self._on_sort_field_clicked(f)
        )
        row_lay.addWidget(btn, 1)

        if selected:
            dir_btn = QPushButton("↑" if not self._sort_reverse else "↓")
            dir_btn.setFixedSize(36, 36)
            dir_btn.setCursor(Qt.PointingHandCursor)
            dir_btn.setToolTip(
                tr("sort_asc") if not self._sort_reverse
                else tr("sort_desc")
            )
            dir_btn.setStyleSheet(self._icon_btn_style())
            dir_btn.clicked.connect(self._toggle_direction)
            row_lay.addWidget(dir_btn)

        return row

    def _on_sort_field_clicked(self, fid):
        if self._sort_field == fid:
            self._sort_field = None
            self._sort_reverse = False
        else:
            self._sort_field = fid
            self._sort_reverse = False
        self._rebuild_sort_rows()

    def _toggle_direction(self):
        if not self._sort_field:
            return
        self._sort_reverse = not self._sort_reverse
        self._rebuild_sort_rows()

    # ==================== 底部按钮 ====================
    def _on_clear(self):
        self._checked_tags = set()
        for i in range(self._tags_layout.count()):
            item = self._tags_layout.itemAt(i)
            if item and item.widget() and isinstance(
                    item.widget(), QPushButton):
                item.widget().setChecked(False)
        self._sort_field = None
        self._sort_reverse = False
        self._rebuild_sort_rows()

    def _on_confirm(self):
        rule = None
        if self._sort_field:
            rule = {
                "field": self._sort_field,
                "reverse": self._sort_reverse,
            }
        self._result = (set(self._checked_tags), rule)
        self.accept()

    def get_result(self):
        return self._result

    # ==================== 样式 ====================
    def _toggle_btn_style(self):
        return """
            QPushButton {
                background: #ffffff;
                border: 1px solid rgba(0, 0, 0, 18);
                border-radius: 10px;
                padding: 0 12px;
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

    def _icon_btn_style(self):
        return """
            QPushButton {
                background: rgba(0, 0, 0, 6);
                border: none;
                border-radius: 10px;
                color: #5a5d64;
                font-size: 14px;
                padding: 0;
            }
            QPushButton:hover {
                background: rgba(0, 0, 0, 14);
                color: #1a1d24;
            }
        """