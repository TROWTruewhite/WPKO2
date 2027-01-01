# -*- coding: utf-8 -*-
"""游戏记录页（LOG Tab）：侧边栏 + 记录列表 + 右侧详情"""

import copy
import html as _html
import json

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QGridLayout,
    QScrollArea, QFrame, QStackedWidget, QSizePolicy, QDialog, QTextEdit,
    QTextBrowser, QLineEdit, QFileDialog,
)
from PySide6.QtGui import QFont

from common.i18n import tr
from common.logger import get_logger, safe_slot
from common.step_parser import parse_steps, is_death_event
from ..constants import (
    SCROLL_STYLE, TEXT_BROWSER_SCROLL_QSS,
    LOG_CAMP_WOLF, LOG_CAMP_GOOD, LOG_PLAYER_ALIVE, LOG_PLAYER_DEAD,
    BTN_PRIMARY_QSS, BTN_SECONDARY_QSS, LINE_EDIT_QSS,
)
from .. import theme
from ..widgets import (
    ActionIconButton, ConfirmDialog, MessageDialog, OptionPickerDialog,
    FilterSortDialog,
)
from ..widgets.modal_overlay import _ModalOverlay

log = get_logger(__name__)

LOG_SORT_FIELDS = [
    {"id": "date", "label_key": "sort_field_date"},
    {"id": "name", "label_key": "sort_field_name"},
    {"id": "total", "label_key": "sort_field_total"},
]


def _entry_total(entry):
    total = entry.get("board_total")
    if total:
        try:
            return int(total)
        except (TypeError, ValueError):
            pass
    return len(entry.get("players") or [])


# ==================== 左侧记录条目 ====================
class LogListItem(QWidget):
    clicked = Signal(int)

    def __init__(self, index, entry, selected=False, parent=None):
        super().__init__(parent)
        self._index = index
        self._selected = selected
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet("background: transparent;")
        self.setMinimumWidth(0)
        self.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self._card = QFrame()
        self._card.setObjectName("uiListItem")
        self._card.setMinimumWidth(0)
        outer.addWidget(self._card)

        v = QVBoxLayout(self._card)
        v.setContentsMargins(14, 10, 14, 10)
        v.setSpacing(4)

        row = QHBoxLayout()
        row.setSpacing(8)

        self._name = QLabel(entry.get("name", "") or "—")
        self._name.setMinimumWidth(0)
        self._name.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._name.setStyleSheet(theme.VALUE_BOLD_QSS)
        row.addWidget(self._name, 1)

        self._date = QLabel(entry.get("date", "") or tr("log_no_date"))
        self._date.setStyleSheet(
            "color: #909098; font-size: 11px; background: transparent;"
        )
        row.addWidget(self._date)

        v.addLayout(row)

        board = entry.get("board_name", "") or tr("log_no_board")
        result = entry.get("result", "") or tr("log_no_result")
        self._sub = QLabel(f"{board}  ·  {result}")
        self._sub.setMinimumWidth(0)
        self._sub.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._sub.setStyleSheet(
            "color: #6a6d74; font-size: 11px; background: transparent;"
        )
        v.addWidget(self._sub)

        players_n = len(entry.get("players", []) or [])
        steps_n = len(entry.get("steps", []) or [])
        self._info = QLabel(
            f"{tr('log_card_players', n=players_n)}  ·  "
            f"{tr('log_card_steps', n=steps_n)}"
        )
        self._info.setStyleSheet(
            "color: #b0b3ba; font-size: 11px; background: transparent;"
        )
        v.addWidget(self._info)

        self._apply()

    def _apply(self):
        self._card.setStyleSheet(
            theme.LIST_ITEM_SELECTED_QSS if self._selected
            else theme.LIST_ITEM_QSS
        )

    def set_selected(self, selected):
        self._selected = bool(selected)
        self._apply()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self._index)
        super().mouseReleaseEvent(event)


# ==================== 编辑弹窗 ====================
class LogEditorDialog(_ModalOverlay):
    """编辑日志记录：遮罩卡片式表单"""

    def __init__(self, parent, entry, font_family):
        self._font_family = font_family
        self._entry = dict(entry or {})
        super().__init__(parent, card_width=500)
        self._build_card_content()

    def _build_card_content(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(28, 26, 28, 24)
        lay.setSpacing(8)

        title = QLabel(tr("log_editor_title"))
        f = QFont(self._font_family)
        f.setPixelSize(19)
        f.setWeight(QFont.Bold)
        title.setFont(f)
        title.setStyleSheet("color: #1a1d24; background: transparent;")
        lay.addWidget(title)
        lay.addSpacing(6)

        self._name = self._make_edit(self._entry.get("name", ""))
        self._date = self._make_edit(self._entry.get("date", ""))
        self._board = self._make_edit(self._entry.get("board_name", ""))
        self._result = self._make_edit(self._entry.get("result", ""))
        self._name.textChanged.connect(self._clear_name_error)

        self._add_field(lay, "log_field_name", self._name)
        self._name_error = QLabel(tr("log_name_required"))
        self._name_error.setStyleSheet(
            "color: #d13b3f; font-size: 12px; background: transparent;"
        )
        self._name_error.setVisible(False)
        lay.addWidget(self._name_error)
        lay.addSpacing(2)
        self._add_field(lay, "log_field_date", self._date)
        self._add_field(lay, "log_field_board", self._board)
        self._add_field(lay, "log_field_result", self._result)

        lay.addSpacing(10)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)

        cancel = QPushButton(tr("editor_cancel"))
        cancel.setFixedHeight(40)
        cancel.setMinimumWidth(92)
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.setAutoDefault(False)
        cancel.setStyleSheet(BTN_SECONDARY_QSS)
        cancel.clicked.connect(self.reject)
        btn_row.addWidget(cancel)

        save = QPushButton(tr("editor_save"))
        save.setFixedHeight(40)
        save.setMinimumWidth(92)
        save.setCursor(Qt.PointingHandCursor)
        save.setAutoDefault(False)
        save.setDefault(True)
        save.setStyleSheet(BTN_PRIMARY_QSS)
        save.clicked.connect(self._on_save)
        btn_row.addWidget(save)
        lay.addLayout(btn_row)

    def _make_edit(self, text):
        edit = QLineEdit(text)
        edit.setFixedHeight(40)
        edit.setStyleSheet(LINE_EDIT_QSS)
        return edit

    def _add_field(self, lay, label_key, widget):
        label = QLabel(tr(label_key))
        label.setStyleSheet(
            "font-size: 12px; color: #6a6d74; font-weight: 600;"
            " background: transparent;"
        )
        lay.addWidget(label)
        lay.addWidget(widget)

    def _clear_name_error(self, *_):
        if self._name_error.isVisible():
            self._name_error.setVisible(False)
            self._name.setProperty("error", False)
            self._name.style().unpolish(self._name)
            self._name.style().polish(self._name)

    def _on_save(self):
        if not self._name.text().strip():
            self._name_error.setVisible(True)
            self._name.setProperty("error", True)
            self._name.style().unpolish(self._name)
            self._name.style().polish(self._name)
            self._name.setFocus()
            return
        self.accept()

    def get_result(self):
        return {
            "name": self._name.text().strip(),
            "date": self._date.text().strip(),
            "board_name": self._board.text().strip(),
            "result": self._result.text().strip(),
        }


# ==================== 详情弹窗 ====================
# 阶段分组（简写 N1/刀5 与模拟器句式 1 夜 · …）统一走
# common.step_parser.parse_steps，不再在此重复实现。


def _result_color(text):
    raw = str(text or "")
    lower = raw.lower()
    if "狼" in raw or "wolf" in lower or "wolve" in lower:
        return LOG_CAMP_WOLF
    if "好人" in raw or "good" in lower:
        return LOG_CAMP_GOOD
    return "#1a1d24"


class LogDetailDialog(_ModalOverlay):
    def __init__(self, parent, entry, font_family):
        super().__init__(parent, card_width=720)
        self.setWindowTitle(tr("log_detail_title"))
        self._card.setFixedHeight(620)

        players = entry.get("players") or []
        step_lines = entry.get("steps") or []

        root = QVBoxLayout(self._card)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        # ---- 顶部信息卡（标题 / 元信息 / 结果徽章） ----
        header = QFrame()
        header.setObjectName("logCard")
        header_lay = QVBoxLayout(header)
        header_lay.setContentsMargins(20, 16, 20, 16)
        header_lay.setSpacing(4)

        name = QLabel(entry.get("name", "") or "—")
        f = QFont(font_family)
        f.setPixelSize(18)
        f.setWeight(QFont.Bold)
        name.setFont(f)
        name.setWordWrap(True)
        header_lay.addWidget(name)

        meta = QLabel(
            f"{entry.get('date', '') or tr('log_no_date')}  ·  "
            f"{entry.get('board_name', '') or tr('log_no_board')}  ·  "
            f"{tr('log_card_players', n=len(players))}"
        )
        meta.setStyleSheet("color: #8a8d94; font-size: 12px;")
        header_lay.addWidget(meta)

        result_text = entry.get("result", "") or tr("log_no_result")
        result = QLabel(result_text)
        result.setAlignment(Qt.AlignCenter)
        result.setStyleSheet(
            f"background: {_result_color(result_text)};"
            f" color: #ffffff; font-size: 13px; font-weight: 600;"
            f" border-radius: 8px; padding: 5px 16px;"
        )
        result_row = QHBoxLayout()
        result_row.setContentsMargins(0, 4, 0, 0)
        result_row.addWidget(result)
        result_row.addStretch(1)
        header_lay.addLayout(result_row)

        root.addWidget(header)

        # ---- 角色与存活状态卡 ----
        roles_card = QFrame()
        roles_card.setObjectName("logCard")
        roles_lay = QVBoxLayout(roles_card)
        roles_lay.setContentsMargins(16, 14, 16, 16)
        roles_lay.setSpacing(8)

        roles_title = QLabel(tr("log_roles_title"))
        roles_title.setStyleSheet(
            "color: #8a8d94; font-size: 12px; font-weight: 600;"
        )
        roles_lay.addWidget(roles_title)

        roles_browser = QTextBrowser()
        roles_browser.setReadOnly(True)
        roles_browser.setOpenExternalLinks(False)
        if players:
            rows = (len(players) + 1) // 2
            roles_browser.setFixedHeight(min(200, 40 + rows * 26))
            roles_browser.setHtml(self._players_html(players))
        else:
            roles_browser.setFixedHeight(44)
            roles_browser.setHtml(
                f'<p style="color:#909098;margin:0;">'
                f'{_html.escape(tr("log_no_players"))}</p>'
            )
        roles_lay.addWidget(roles_browser)

        root.addWidget(roles_card)

        # ---- 完整流程卡（分阶段） ----
        steps_card = QFrame()
        steps_card.setObjectName("logCard")
        steps_lay = QVBoxLayout(steps_card)
        steps_lay.setContentsMargins(16, 14, 16, 16)
        steps_lay.setSpacing(8)

        events_n = sum(
            len(ph["lines"])
            for ph in parse_steps(
                step_lines, general_phase=tr("log_phase_general"),
                night_fmt=tr("runner_night_title"),
                day_fmt=tr("runner_day_title"))
        )
        steps_title_text = tr("log_steps_title")
        if step_lines:
            steps_title_text += (
                f"  ·  {tr('log_steps_summary', n=events_n)}"
            )
        steps_title = QLabel(steps_title_text)
        steps_title.setStyleSheet(
            "color: #8a8d94; font-size: 12px; font-weight: 600;"
        )
        steps_lay.addWidget(steps_title)

        steps_browser = QTextBrowser()
        steps_browser.setReadOnly(True)
        steps_browser.setOpenExternalLinks(False)
        if step_lines:
            steps_browser.setHtml(self._steps_html(step_lines))
            steps_browser.verticalScrollBar().setValue(0)
        else:
            steps_browser.setHtml(
                f'<p style="color:#909098;margin:0;">'
                f'{_html.escape(tr("log_no_steps"))}</p>'
            )
        steps_lay.addWidget(steps_browser, 1)

        root.addWidget(steps_card, 1)

        # ---- 底部操作 ----
        close_btn = QPushButton(tr("about_close"))
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setFixedHeight(40)
        close_btn.setFixedWidth(120)
        close_btn.setAutoDefault(False)
        close_btn.setDefault(True)
        close_btn.setStyleSheet(BTN_PRIMARY_QSS)
        close_btn.clicked.connect(self.accept)

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(close_btn)
        root.addLayout(bottom)

        # 内容构建完成后再应用样式表（否则 QTextBrowser 滚动条规则不会生效）
        self._apply_card_style(font_family)

    def _apply_card_style(self, font_family):
        self._card.setStyleSheet(f"""
            QFrame#overlayCard {{
                background: #f3f4f6;
                border: none;
                border-radius: 18px;
            }}
            QLabel {{ color: #1a1d24; background: transparent; }}
            QTextBrowser {{
                background: #fafbfc;
                border: 1px solid rgba(0, 0, 0, 8);
                border-radius: 10px;
                padding: 8px 12px;
                font-family: "{font_family}";
                font-size: 13px;
                color: #3a3d44;
            }}
            {TEXT_BROWSER_SCROLL_QSS}
            QFrame#logCard {{
                background: #ffffff;
                border: 1px solid rgba(0, 0, 0, 8);
                border-radius: 14px;
            }}
        """)

    def _players_html(self, players):
        alive_n = sum(1 for p in players if p.get("alive", True))
        out_n = len(players) - alive_n
        header = (
            f'<p style="color:#6a6d74;margin:0 0 4px 0;">'
            f'{_html.escape(tr("log_alive_summary", a=alive_n, b=out_n))}</p>'
        )
        cells = []
        for p in players:
            try:
                seat = int(p.get("seat", 0) or 0)
            except (TypeError, ValueError):
                seat = 0
            role = _html.escape(str(p.get("role") or "?"))
            if p.get("alive", True):
                state, color = tr("log_alive"), LOG_PLAYER_ALIVE
            else:
                state, color = tr("log_out"), LOG_PLAYER_DEAD
            cells.append(
                f'<td width="50%" style="padding:2px 6px 2px 0;">'
                f'<span style="color:#909098;">{seat:02d}</span> '
                f'<span style="color:#1a1d24;">{role}</span> '
                f'<span style="color:{color};">● {state}</span></td>'
            )
        rows = []
        for i in range(0, len(cells), 2):
            pair = cells[i:i + 2]
            if len(pair) == 1:
                pair.append("<td></td>")
            rows.append("<tr>" + "".join(pair) + "</tr>")
        return (
            header
            + '<table width="100%" cellspacing="0" cellpadding="0">'
            + "".join(rows)
            + "</table>"
        )

    def _steps_html(self, raw_lines):
        parts = []
        for ph in parse_steps(
                raw_lines, general_phase=tr("log_phase_general"),
                night_fmt=tr("runner_night_title"),
                day_fmt=tr("runner_day_title")):
            parts.append(
                f'<p style="color:#5b8def;font-weight:bold;'
                f'margin:8px 0 2px 0;">▍{_html.escape(ph["phase"])}</p>'
            )
            for line in ph["lines"]:
                esc = _html.escape(str(line))
                if is_death_event(line):
                    color = LOG_PLAYER_DEAD
                else:
                    color = "#3a3d44"
                parts.append(
                    f'<p style="color:{color};margin:1px 0 1px 12px;">'
                    f'• {esc}</p>'
                )
        return "".join(parts)


# ==================== 页面 ====================
class LogManagerPage(QWidget):
    data_changed = Signal()
    record_requested = Signal()
    review_requested = Signal(dict)
    DIVIDER_W = 1

    def __init__(self, font_family, parent=None,
                 logs=None, boards_provider=None):
        super().__init__(parent)
        self._font_family = font_family
        self._logs = [dict(e) for e in (logs or [])]
        self._boards_provider = boards_provider
        self._selected = -1
        self._filter_boards = set()
        self._sort_rule = None
        self._items = []
        self.setStyleSheet("background: transparent;")
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

        log.info("LogManagerPage 构造（%d 条记录）", len(self._logs))

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 左：侧边栏 + 列表
        left_wrap = QWidget()
        left_wrap.setStyleSheet("background: transparent;")
        left_wrap.setMinimumWidth(0)
        left_wrap.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        left_layout = QHBoxLayout(left_wrap)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)

        left_bar = QWidget()
        left_bar.setFixedWidth(56)
        left_bar.setStyleSheet("background: transparent;")
        bar_lay = QVBoxLayout(left_bar)
        bar_lay.setContentsMargins(8, 12, 8, 12)
        bar_lay.setSpacing(6)

        self._btn_add = ActionIconButton("add", tr("action_add"))
        self._btn_edit = ActionIconButton("edit", tr("action_edit"))
        self._btn_delete = ActionIconButton("delete", tr("action_delete"))
        self._btn_import = ActionIconButton("import", tr("action_import"))
        self._btn_export = ActionIconButton("export", tr("action_export"))
        self._btn_filter = ActionIconButton("filter", tr("action_filter"))

        self._btn_add.clicked.connect(self._on_add)
        self._btn_edit.clicked.connect(self._on_edit)
        self._btn_delete.clicked.connect(self._on_delete)
        self._btn_import.clicked.connect(self._on_import)
        self._btn_export.clicked.connect(self._on_export)
        self._btn_filter.clicked.connect(self._on_filter)

        bar_lay.addStretch(1)
        bar_lay.addWidget(self._btn_add)
        bar_lay.addStretch(1)
        bar_lay.addWidget(self._btn_edit)
        bar_lay.addStretch(1)
        bar_lay.addWidget(self._btn_delete)
        bar_lay.addStretch(1)
        bar_lay.addWidget(self._btn_import)
        bar_lay.addStretch(1)
        bar_lay.addWidget(self._btn_export)
        bar_lay.addStretch(1)
        bar_lay.addWidget(self._btn_filter)
        bar_lay.addStretch(1)
        left_layout.addWidget(left_bar)

        list_col = QWidget()
        list_col.setStyleSheet("background: transparent;")
        list_col.setMinimumWidth(0)
        list_lay = QVBoxLayout(list_col)
        list_lay.setContentsMargins(4, 12, 8, 12)
        list_lay.setSpacing(8)

        self._count_label = QLabel()
        self._count_label.setStyleSheet(
            "color: #6a6d74; font-size: 12px; background: transparent;"
        )
        list_lay.addWidget(self._count_label)

        self._list_scroll = QScrollArea()
        self._list_scroll.setWidgetResizable(True)
        self._list_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._list_scroll.setFrameShape(QFrame.NoFrame)
        self._list_scroll.setStyleSheet(SCROLL_STYLE)

        self._list_wrap = QWidget()
        self._list_wrap.setStyleSheet("background: transparent;")
        self._list_lay = QVBoxLayout(self._list_wrap)
        self._list_lay.setContentsMargins(0, 0, 6, 0)
        self._list_lay.setSpacing(8)
        self._list_lay.addStretch(1)
        self._list_scroll.setWidget(self._list_wrap)
        list_lay.addWidget(self._list_scroll, 1)
        left_layout.addWidget(list_col, 1)

        self._divider = QWidget()
        self._divider.setFixedWidth(self.DIVIDER_W)
        self._divider.setStyleSheet("background: rgba(0, 0, 0, 30);")

        # 右：详情
        self._right_stack = QStackedWidget()
        self._right_stack.setStyleSheet("background: transparent;")
        self._empty_page = self._build_empty()
        self._right_stack.addWidget(self._empty_page)
        self._detail_page = self._build_detail()
        self._right_stack.addWidget(self._detail_page)

        root.addWidget(left_wrap, 2)
        root.addWidget(self._divider, 0)
        root.addWidget(self._right_stack, 3)

        self._refresh_view()

    # ==================== 空态 ====================
    def _build_empty(self):
        w = QWidget()
        w.setStyleSheet("background: transparent;")
        outer = QVBoxLayout(w)
        outer.setAlignment(Qt.AlignCenter)

        card = QFrame()
        card.setObjectName("uiCard")
        card.setFixedWidth(340)
        card.setStyleSheet(theme.EMPTY_CARD_QSS)
        v = QVBoxLayout(card)
        v.setContentsMargins(28, 30, 28, 28)
        v.setSpacing(12)
        v.setAlignment(Qt.AlignCenter)

        icon = QLabel("≡")
        icon.setFixedSize(56, 56)
        icon.setAlignment(Qt.AlignCenter)
        icon.setStyleSheet(theme.EMPTY_BADGE_QSS)

        hint = QLabel(tr("log_empty_hint"))
        hint.setAlignment(Qt.AlignCenter)
        hint.setWordWrap(True)
        hint.setStyleSheet(theme.SUBTITLE_QSS)

        btn = QPushButton(tr("log_record_button"))
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFixedHeight(42)
        btn.setMinimumWidth(172)
        btn.setStyleSheet(BTN_PRIMARY_QSS)
        btn.clicked.connect(self._on_add)

        v.addWidget(icon, 0, Qt.AlignCenter)
        v.addWidget(hint, 0, Qt.AlignCenter)
        v.addWidget(btn, 0, Qt.AlignCenter)
        outer.addWidget(card, 0, Qt.AlignCenter)
        return w

    # ==================== 详情 ====================
    def _build_detail(self):
        right = QWidget()
        right.setStyleSheet("background: transparent;")
        rv = QVBoxLayout(right)
        rv.setContentsMargins(*theme.DETAIL_MARGINS)
        rv.setSpacing(10)

        def _card():
            card = QFrame()
            card.setObjectName("uiCard")
            card.setStyleSheet(theme.CARD_QSS)
            return card

        # 头部卡：名称 + 日期
        head_card = _card()
        hv = QVBoxLayout(head_card)
        hv.setContentsMargins(*theme.DETAIL_CARD_MARGINS)
        hv.setSpacing(4)

        self._detail_name = QLabel("—")
        self._detail_name.setWordWrap(True)
        self._detail_name.setStyleSheet(theme.TITLE_QSS)
        hv.addWidget(self._detail_name)

        self._detail_date = QLabel("")
        self._detail_date.setStyleSheet(theme.SUBTLE_QSS)
        hv.addWidget(self._detail_date)
        rv.addWidget(head_card)

        # 信息卡：板子 / 人数 / 获胜方
        info_card = _card()
        iv = QVBoxLayout(info_card)
        iv.setContentsMargins(*theme.DETAIL_CARD_MARGINS)
        iv.setSpacing(8)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        self._detail_values = {}
        rows = [
            ("board", tr("log_board_label")),
            ("total", tr("log_total_label")),
            ("winner", tr("log_winner_label")),
        ]
        for r, (key, label_text) in enumerate(rows):
            key_label = QLabel(label_text)
            key_label.setStyleSheet(theme.SUBTLE_QSS)
            value = QLabel("—")
            value.setStyleSheet(theme.VALUE_QSS)
            value.setWordWrap(True)
            grid.addWidget(key_label, r, 0)
            grid.addWidget(value, r, 1)
            self._detail_values[key] = value
        grid.setColumnStretch(1, 1)
        iv.addLayout(grid)
        rv.addWidget(info_card)

        # 角色卡
        roles_card = _card()
        rlv = QVBoxLayout(roles_card)
        rlv.setContentsMargins(*theme.DETAIL_CARD_MARGINS)
        rlv.setSpacing(8)

        roles_label = QLabel(tr("log_roles_title"))
        roles_label.setStyleSheet(theme.SECTION_MUTED_QSS)
        rlv.addWidget(roles_label)

        self._detail_roles = QLabel("—")
        self._detail_roles.setWordWrap(True)
        self._detail_roles.setStyleSheet(theme.BODY_QSS)
        rlv.addWidget(self._detail_roles)
        rv.addWidget(roles_card)

        rv.addStretch(1)

        self._btn_detail = QPushButton(tr("log_detail_button"))
        self._btn_detail.setCursor(Qt.PointingHandCursor)
        self._btn_detail.setFixedHeight(40)
        self._btn_detail.setMinimumWidth(168)
        self._btn_detail.setStyleSheet(BTN_PRIMARY_QSS)
        self._btn_detail.clicked.connect(self._on_detail)
        self._btn_detail.setEnabled(False)

        self._btn_review = QPushButton(tr("log_review_button"))
        self._btn_review.setCursor(Qt.PointingHandCursor)
        self._btn_review.setFixedHeight(40)
        self._btn_review.setMinimumWidth(120)
        self._btn_review.setStyleSheet(BTN_SECONDARY_QSS)
        self._btn_review.clicked.connect(self._on_review)
        self._btn_review.setEnabled(False)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addWidget(self._btn_detail)
        btn_row.addWidget(self._btn_review)
        btn_row.addStretch(1)
        rv.addLayout(btn_row)
        return right

    # ==================== 视图 ====================
    def _view_indices(self):
        indices = list(range(len(self._logs)))

        if self._filter_boards:
            indices = [
                i for i in indices
                if (self._logs[i].get("board_name", "")
                    in self._filter_boards)
            ]

        rule = self._sort_rule or {}
        field = rule.get("field")
        if field == "name":
            indices.sort(key=lambda i: self._logs[i].get("name", ""))
        elif field == "date":
            indices.sort(key=lambda i: self._logs[i].get("date", ""))
        elif field == "total":
            indices.sort(key=lambda i: _entry_total(self._logs[i]))
        if rule.get("reverse"):
            indices.reverse()
        return indices

    def _rebuild_list(self, indices):
        while self._list_lay.count() > 1:
            item = self._list_lay.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()

        self._items = []
        for pos, real_index in enumerate(indices):
            item = LogListItem(
                real_index, self._logs[real_index],
                selected=(real_index == self._selected))
            item.clicked.connect(self._on_item_clicked)
            self._list_lay.insertWidget(pos, item)
            self._items.append(item)

    def _refresh_view(self):
        self._count_label.setText(
            tr("log_count_summary", n=len(self._logs)))

        indices = self._view_indices()
        if indices and self._selected not in indices:
            self._selected = indices[0]
        elif not indices:
            self._selected = -1

        self._rebuild_list(indices)

        if self._selected >= 0:
            self._show_detail(self._selected)
            self._right_stack.setCurrentWidget(self._detail_page)
        else:
            self._btn_detail.setEnabled(False)
            self._right_stack.setCurrentWidget(self._empty_page)

        self._update_actions()

    def _update_actions(self):
        has = 0 <= self._selected < len(self._logs)
        self._btn_edit.setEnabled(has)
        self._btn_delete.setEnabled(has)
        # 即使当前筛选无选中项，也仍允许导出全部
        self._btn_export.setEnabled(has or bool(self._logs))
        self._btn_review.setEnabled(has)

    def _show_detail(self, index):
        if not (0 <= index < len(self._logs)):
            self._btn_detail.setEnabled(False)
            return

        entry = self._logs[index]
        self._detail_name.setText(entry.get("name", "") or "—")
        self._detail_date.setText(
            entry.get("date", "") or tr("log_no_date"))

        total = _entry_total(entry)
        self._detail_values["board"].setText(
            entry.get("board_name", "") or tr("log_no_board"))
        self._detail_values["total"].setText(
            tr("log_card_players", n=total) if total else "—")
        result_text = entry.get("result", "") or tr("log_no_result")
        self._detail_values["winner"].setText(result_text)
        self._detail_values["winner"].setStyleSheet(
            f"color: {_result_color(result_text)}; font-size: 13px;"
            f" font-weight: bold; background: transparent;"
        )

        players = entry.get("players") or []
        if players:
            counts = {}
            for p in players:
                role = p.get("role") or "?"
                counts[role] = counts.get(role, 0) + 1
            self._detail_roles.setText("  ".join(
                f"{role} × {n}" for role, n in counts.items()))
        else:
            self._detail_roles.setText(tr("log_no_players"))

        self._btn_detail.setEnabled(True)

    @safe_slot
    def _on_item_clicked(self, index):
        if not (0 <= index < len(self._logs)):
            return
        self._selected = index
        for item in self._items:
            item.set_selected(item._index == index)
        self._show_detail(index)
        self._update_actions()
        log.debug("选择记录 %d: %s", index, self._logs[index].get("name", ""))

    @safe_slot
    def _on_detail(self):
        if not (0 <= self._selected < len(self._logs)):
            return
        dialog = LogDetailDialog(
            self, self._logs[self._selected], self._font_family)
        dialog.exec()

    @safe_slot
    def _on_review(self):
        if not (0 <= self._selected < len(self._logs)):
            return
        log.info("复盘记录: %s", self._logs[self._selected].get("name", ""))
        self.review_requested.emit(dict(self._logs[self._selected]))

    # ==================== 编辑 / 删除 ====================
    @safe_slot
    def _on_edit(self):
        if not (0 <= self._selected < len(self._logs)):
            return
        entry = self._logs[self._selected]
        dialog = LogEditorDialog(self, entry, self._font_family)
        if dialog.exec() != QDialog.Accepted:
            return
        updated = dialog.get_result()
        if not updated.get("name"):
            return
        entry.update(updated)
        log.info("编辑记录 %d: %s", self._selected, entry.get("name"))
        self._refresh_view()
        self.data_changed.emit()

    @safe_slot
    def _on_delete(self):
        if not (0 <= self._selected < len(self._logs)):
            return
        entry = self._logs[self._selected]
        ok = ConfirmDialog.ask(
            self,
            tr("log_delete_title"),
            tr("log_delete_msg", name=entry.get("name", "")),
            confirm_text=tr("delete_confirm"),
            danger=True,
        )
        if not ok:
            return
        del self._logs[self._selected]
        self._selected = min(self._selected, len(self._logs) - 1)
        log.info("删除记录: %s", entry.get("name", ""))
        self._refresh_view()
        self.data_changed.emit()

    # ==================== 导入 / 导出 ====================
    @safe_slot
    def _on_import(self):
        mode = OptionPickerDialog.pick_single(
            self,
            tr("action_import"),
            [
                ("append", tr("import_append")),
                ("replace", tr("import_replace")),
            ],
        )
        if mode is None:
            return

        path, _ = QFileDialog.getOpenFileName(
            self, tr("import_dialog_title"), "",
            "JSON (*.json);;All Files (*)",
        )
        if not path:
            return

        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            log.error("读取导入文件失败: %s", e)
            MessageDialog.show_warning(self, tr("import_error"), str(e))
            return

        if isinstance(data, dict):
            items = data.get("logs", [])
        elif isinstance(data, list):
            items = data
        else:
            items = []

        valid = [dict(item) for item in items
                 if isinstance(item, dict) and str(item.get("name", "")).strip()]
        if not valid:
            MessageDialog.show_warning(
                self, tr("action_import"), tr("log_import_empty"))
            return

        if (mode == "replace" and self._logs
                and not ConfirmDialog.ask(
                    self,
                    tr("import_replace_confirm_title"),
                    tr("import_replace_confirm_msg",
                       n=len(valid), m=len(self._logs)),
                    confirm_text=tr("import_replace_confirm"),
                    danger=True,
                )):
            log.info("用户取消替换导入记录")
            return

        if mode == "replace":
            self._logs = valid
            self._selected = 0
        else:
            self._logs.extend(valid)
            self._selected = len(self._logs) - len(valid)

        log.info("导入记录 %d 条（%s）", len(valid), mode)
        self._refresh_view()
        self.data_changed.emit()
        MessageDialog.show_info(
            self, tr("action_import"), tr("log_import_ok", n=len(valid)))

    @safe_slot
    def _on_export(self):
        if not self._logs:
            MessageDialog.show_warning(
                self, tr("action_export"), tr("export_no_selection"))
            return

        mode = OptionPickerDialog.pick_single(
            self,
            tr("action_export"),
            [
                ("current", tr("export_current")),
                ("all", tr("export_all")),
            ],
        )
        if mode is None:
            return

        if mode == "current":
            if not (0 <= self._selected < len(self._logs)):
                MessageDialog.show_warning(
                    self, tr("action_export"), tr("export_no_selection"))
                return
            data = [self._logs[self._selected]]
            default_name = f"{self._logs[self._selected].get('name', 'log')}.json"
        else:
            data = self._logs
            default_name = "logs.json"

        path, _ = QFileDialog.getSaveFileName(
            self, tr("export_dialog_title"), default_name,
            "JSON (*.json);;All Files (*)",
        )
        if not path:
            return

        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except OSError as e:
            log.error("写入导出文件失败: %s", e)
            MessageDialog.show_warning(self, tr("export_error"), str(e))
            return

        log.info("导出完成: %s（%d 条）", path, len(data))
        MessageDialog.show_info(
            self, tr("action_export"), tr("export_ok", path=path))

    # ==================== 筛选 ====================
    @safe_slot
    def _on_filter(self):
        boards = sorted({
            (e.get("board_name") or "").strip()
            for e in self._logs if (e.get("board_name") or "").strip()
        })
        options = [(b, b) for b in boards]
        sort_fields = [
            {"id": f["id"], "label": tr(f["label_key"])}
            for f in LOG_SORT_FIELDS
        ]

        dlg = FilterSortDialog(
            self,
            tr("filter_sort_title"),
            options,
            sort_fields,
            checked_tags=self._filter_boards,
            sort_rule=self._sort_rule,
        )
        if dlg.exec() != QDialog.Accepted:
            return

        boards_checked, rule = dlg.get_result()
        self._filter_boards = set(boards_checked)
        self._sort_rule = rule
        self._refresh_view()
        log.info("记录筛选=%s, 排序=%s", self._filter_boards, self._sort_rule)

    # ==================== 记录流程 ====================
    @safe_slot
    def _on_add(self):
        """跳到 RUN 开始一局记录模式的对局"""
        log.info("从 LOG 进入 RUN 记录模式")
        self.record_requested.emit()

    def add_log(self, log_dict):
        """外部（如 RUN 模拟页）写入一条记录"""
        if not isinstance(log_dict, dict):
            return
        self._logs.append(log_dict)
        self._selected = len(self._logs) - 1
        self._refresh_view()
        self.data_changed.emit()

    def rename_log(self, log_dict, new_name):
        """修改一条已保存记录的名称（按记录对象定位，避免索引失效）"""
        new_name = (new_name or "").strip()
        if not isinstance(log_dict, dict) or not new_name:
            return False
        for entry in self._logs:
            if entry is log_dict:
                entry["name"] = new_name
                self._refresh_view()
                self.data_changed.emit()
                return True
        return False

    # ==================== 对外 ====================
    def get_logs(self):
        return copy.deepcopy(self._logs)

    def set_logs(self, logs):
        self._logs = [dict(e) for e in (logs or [])]
        self._selected = 0 if self._logs else -1
        self._refresh_view()
