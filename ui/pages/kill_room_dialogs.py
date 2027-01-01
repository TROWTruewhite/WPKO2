# -*- coding: utf-8 -*-
"""
Kill 房间相关的管理 / 投票 / 板子设置 / 板子图鉴 浮窗
"""

import copy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLineEdit, QTextEdit, QFrame, QScrollArea, QSizePolicy,
)

from common.i18n import tr
from ..constants import (
    BTN_PRIMARY_QSS, BTN_SECONDARY_QSS, LINE_EDIT_QSS, TEXT_EDIT_QSS,
    SCROLL_STYLE,
)
from .. import theme
from ..widgets.flow_layout import FlowLayout
from ..widgets.modal_overlay import _ModalOverlay
from ..widgets.board_rules_dialog import (
    BoardRulesDialog, describe_vote_rules, count_role_overrides,
    normalize_vote_rules,
)
from ..widgets.check_box import ToggleSwitch


def _make_btn(text, primary=True, height=38, min_width=88):
    btn = QPushButton(text)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setFixedHeight(height)
    btn.setMinimumWidth(min_width)
    btn.setAutoDefault(False)
    btn.setStyleSheet(BTN_PRIMARY_QSS if primary else BTN_SECONDARY_QSS)
    return btn


# 房间设置项：key、标题文案、说明文案（创建房间页与管理房间弹窗共用）
ROOM_SETTING_ITEMS = (
    ("allow_mic", "kill_manage_allow_mic", "kill_manage_allow_mic_hint"),
    ("allow_free_join", "kill_manage_allow_free",
     "kill_manage_allow_free_hint"),
    ("allow_mid_join", "kill_manage_allow_mid", "kill_manage_allow_mid_hint"),
    ("allow_search", "kill_manage_allow_search",
     "kill_manage_allow_search_hint"),
    ("allow_chat", "kill_manage_allow_chat", "kill_manage_allow_chat_hint"),
)


def make_setting_toggle_row(parent, title_key, hint_key, checked):
    """一行房间设置：标题 + 小字说明 + 右侧开关，返回 (行控件, 开关)"""
    row = QWidget(parent)
    row.setStyleSheet("background: transparent;")
    rl = QHBoxLayout(row)
    rl.setContentsMargins(0, 0, 0, 0)
    rl.setSpacing(8)
    text_col = QVBoxLayout()
    text_col.setContentsMargins(0, 0, 0, 0)
    text_col.setSpacing(1)
    t = QLabel(tr(title_key), row)
    t.setStyleSheet(
        f"color: {theme.INK}; font-size: 13px; background: transparent;"
    )
    h = QLabel(tr(hint_key), row)
    h.setWordWrap(True)
    h.setStyleSheet(
        f"color: {theme.MUTED}; font-size: 11px; background: transparent;"
    )
    text_col.addWidget(t)
    text_col.addWidget(h)
    sw = ToggleSwitch(bool(checked), row)
    rl.addLayout(text_col, 1)
    rl.addWidget(sw, 0, Qt.AlignVCenter)
    return row, sw


def _roles_text(board):
    """角色构成文本：狼人 × 3、村民 × 4…"""
    parts = []
    for entry in board.get("roles") or []:
        if not isinstance(entry, dict):
            continue
        role = entry.get("role")
        name = (role.get("name") if isinstance(role, dict) else "") or ""
        try:
            cnt = int(entry.get("count", 0) or 0)
        except (TypeError, ValueError):
            cnt = 0
        if name and cnt > 0:
            parts.append(f"{name} × {cnt}")
    return "、".join(parts)


def _board_rule_lines(board):
    """板子规则摘要（用于板子设置 / 图鉴）"""
    raw = board.get("rules") if isinstance(board, dict) else {}
    raw = raw if isinstance(raw, dict) else {}
    win = raw.get("win")
    mode = win.get("mode") if isinstance(win, dict) else (win or "parity")
    win_keys = {
        "parity": "kill_win_parity",
        "side": "kill_win_side",
        "all": "kill_win_all",
    }
    lines = [
        f"{tr('kill_win_mode_label')}：{tr(win_keys.get(mode, 'kill_win_parity'))}",
        f"{tr('kill_board_vote_label')}：{describe_vote_rules(raw)}",
    ]
    guard = bool(raw.get("guard_heal_conflict"))
    lines.append(
        f"{tr('kill_guard_label')}："
        + tr("kill_guard_conflict" if guard else "kill_guard_default"))
    from core.rules import get_sheriff_rules
    sheriff = get_sheriff_rules(raw)
    lines.append(
        f"{tr('kill_sheriff_label')}："
        + tr("kill_sheriff_on" if sheriff.get("enabled")
             else "kill_sheriff_off"))
    n = count_role_overrides(board.get("role_overrides") if isinstance(
        board, dict) else {})
    lines.append(
        tr("kill_board_traits_override", n=n) if n
        else tr("kill_board_traits_none"))
    return lines


# ==================== 管理房间 ====================
class ManageRoomDialog(_ModalOverlay):
    """房间管理：房间名 / PIN、房间设置、玩家列表（踢出 / 拉黑）、黑名单"""

    SETTING_ITEMS = ROOM_SETTING_ITEMS

    def __init__(self, parent, room_name, port=0, pin="", seats=None,
                 settings=None, blacklist=None):
        self._room_name = str(room_name or "")
        self._port = int(port or 0)
        self._pin = str(pin or "")
        self._seats = list(seats or [])
        self._settings = dict(settings or {})
        self._blacklist = []
        for entry in blacklist or []:
            if isinstance(entry, dict):
                name = str(entry.get("name") or "").strip()
                ip = str(entry.get("ip") or "").strip()
                if name or ip:
                    self._blacklist.append({"name": name, "ip": ip})
        self._kicked = set()
        self._seat_rows = {}
        self._bl_host = None
        self._bl_lay = None
        self._result = None
        super().__init__(parent, card_width=620)
        self._build()

    def _build(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(26, 20, 26, 20)
        lay.setSpacing(10)

        title = QLabel(tr("kill_manage_title"))
        title.setStyleSheet(theme.TITLE_QSS)
        lay.addWidget(title)

        self._info = QLabel("")
        self._info.setStyleSheet(theme.SUBTLE_QSS)
        lay.addWidget(self._info)
        self._refresh_info()

        # 房间名 + PIN（两列排布）
        form_grid = QGridLayout()
        form_grid.setContentsMargins(0, 0, 0, 0)
        form_grid.setHorizontalSpacing(12)
        form_grid.setVerticalSpacing(6)
        name_label = QLabel(tr("kill_manage_room_name"))
        name_label.setStyleSheet(theme.SECTION_MUTED_QSS)
        pin_label = QLabel(tr("kill_manage_pin_label"))
        pin_label.setStyleSheet(theme.SECTION_MUTED_QSS)
        form_grid.addWidget(name_label, 0, 0)
        form_grid.addWidget(pin_label, 0, 1)

        self._name_edit = QLineEdit(self._room_name)
        self._name_edit.setFixedHeight(38)
        self._name_edit.setMaxLength(32)
        self._name_edit.setStyleSheet(LINE_EDIT_QSS)
        self._pin_edit = QLineEdit(self._pin)
        self._pin_edit.setFixedHeight(38)
        self._pin_edit.setMaxLength(32)
        self._pin_edit.setPlaceholderText(tr("key_field_pin_create_ph"))
        self._pin_edit.setStyleSheet(LINE_EDIT_QSS)
        self._pin_edit.textChanged.connect(self._refresh_info)
        form_grid.addWidget(self._name_edit, 1, 0)
        form_grid.addWidget(self._pin_edit, 1, 1)
        form_grid.setColumnStretch(0, 3)
        form_grid.setColumnStretch(1, 2)
        lay.addLayout(form_grid)

        # 房间设置（两列排布，保持弹窗高度适中）
        lay.addWidget(self._section_label(tr("kill_manage_settings")))
        grid_host = QWidget(self._card)
        grid_host.setStyleSheet("background: transparent;")
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(8)
        for i, (key, title_key, hint_key) in enumerate(self.SETTING_ITEMS):
            checked = bool(self._settings.get(key, True))
            row, sw = make_setting_toggle_row(
                grid_host, title_key, hint_key, checked)
            setattr(self, f"_sw_{key}", sw)
            grid.addWidget(row, i // 2, i % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        lay.addWidget(grid_host)

        # 玩家管理
        lay.addWidget(self._section_label(tr("kill_manage_players")))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet(SCROLL_STYLE)
        scroll.setFixedHeight(128)
        host = QWidget()
        host.setStyleSheet("background: transparent;")
        hl = QVBoxLayout(host)
        hl.setContentsMargins(0, 0, 4, 0)
        hl.setSpacing(6)

        occupied_others = 0
        for info_dict in self._seats:
            seat = int(info_dict.get("seat") or 0)
            name = str(info_dict.get("name") or "")
            occupied = bool(info_dict.get("occupied"))
            if not (1 <= seat <= 12):
                continue
            if not occupied:
                continue
            if seat == 1:
                role_tag = tr("kill_manage_host_tag")
            else:
                occupied_others += 1
                role_tag = str(info_dict.get("info") or tr("kill_room_player_role"))

            row = QFrame(host)
            row.setObjectName("uiListItem")
            row.setStyleSheet(theme.LIST_ITEM_QSS)
            rl = QHBoxLayout(row)
            rl.setContentsMargins(12, 8, 12, 8)
            rl.setSpacing(8)
            num = QLabel(f"{seat}", row)
            num.setFixedWidth(16)
            num.setAlignment(Qt.AlignCenter)
            num.setStyleSheet(
                f"color: {theme.MUTED}; font-size: 12px; font-weight: bold;"
                " background: transparent;"
            )
            name_lbl = QLabel(name or tr("key_search_unnamed"), row)
            name_lbl.setStyleSheet(
                f"color: {theme.INK}; font-size: 13px; font-weight: bold;"
                " background: transparent;"
            )
            tag = QLabel(role_tag, row)
            tag.setStyleSheet(
                f"color: {theme.MUTED}; font-size: 11px; background: transparent;"
            )
            rl.addWidget(num)
            rl.addWidget(name_lbl, 1)
            rl.addWidget(tag)
            if seat != 1:
                black_btn = _make_btn(tr("kill_manage_blacklist_add"),
                                      primary=False, height=30, min_width=54)
                black_btn.setStyleSheet(theme.SMALL_BTN_QSS)
                black_btn.clicked.connect(
                    lambda _=False, s=seat, nm=name: self._blacklist_seat(s, nm))
                kick_btn = _make_btn(tr("kill_manage_kick"),
                                     primary=False, height=30, min_width=54)
                kick_btn.setStyleSheet(theme.SMALL_BTN_QSS)
                kick_btn.clicked.connect(
                    lambda _=False, s=seat: self._kick(s))
                rl.addWidget(black_btn)
                rl.addWidget(kick_btn)
                self._seat_rows[seat] = (row, name, kick_btn, black_btn)
            hl.addWidget(row)

        if occupied_others == 0:
            empty = QLabel(tr("kill_manage_no_players"), host)
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet(
                f"color: {theme.SUBTLE}; font-size: 12px; padding: 18px 0;"
                " background: transparent;"
            )
            hl.addWidget(empty)
        hl.addStretch(1)
        scroll.setWidget(host)
        lay.addWidget(scroll)

        # 黑名单
        lay.addWidget(self._section_label(tr("kill_manage_blacklist")))
        bl_scroll = QScrollArea()
        bl_scroll.setWidgetResizable(True)
        bl_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        bl_scroll.setFrameShape(QFrame.NoFrame)
        bl_scroll.setStyleSheet(SCROLL_STYLE)
        bl_scroll.setFixedHeight(78)
        self._bl_host = QWidget()
        self._bl_host.setStyleSheet("background: transparent;")
        self._bl_lay = QVBoxLayout(self._bl_host)
        self._bl_lay.setContentsMargins(0, 0, 4, 0)
        self._bl_lay.setSpacing(5)
        bl_scroll.setWidget(self._bl_host)
        lay.addWidget(bl_scroll)
        self._refresh_blacklist()

        self._error = QLabel("")
        self._error.setStyleSheet(
            f"color: {theme.DANGER}; font-size: 12px; background: transparent;"
        )
        self._error.setVisible(False)
        lay.addWidget(self._error)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        btns.addStretch(1)
        cancel = _make_btn(tr("editor_cancel"), primary=False)
        cancel.clicked.connect(self.reject)
        save = _make_btn(tr("kill_manage_save"))
        save.clicked.connect(self._on_save)
        btns.addWidget(cancel)
        btns.addWidget(save)
        lay.addLayout(btns)

    def _section_label(self, text):
        lbl = QLabel(text)
        lbl.setStyleSheet(theme.SECTION_MUTED_QSS)
        return lbl

    def _refresh_info(self, *_):
        info_parts = []
        if self._port:
            info_parts.append(tr("kill_manage_port", port=self._port))
        pin_edit = getattr(self, "_pin_edit", None)
        pin_now = pin_edit.text().strip() if pin_edit is not None else self._pin
        info_parts.append(tr("kill_manage_pin", pin=(
            "****" if pin_now else tr("kill_manage_no_pin"))))
        self._info.setText(" · ".join(info_parts))

    def _remove_seat_row(self, seat, label_text):
        entry = self._seat_rows.pop(seat, None)
        if entry is None:
            return False
        row, _name, kick_btn, black_btn = entry
        lbl = QLabel(label_text, row)
        lbl.setStyleSheet(
            f"color: {theme.SUBTLE}; font-size: 12px; background: transparent;"
        )
        for btn in (kick_btn, black_btn):
            btn.setParent(row)
            btn.deleteLater()
        row.layout().addWidget(lbl)
        self._kicked.add(seat)
        return True

    def _kick(self, seat):
        self._remove_seat_row(seat, tr("kill_manage_kicked"))

    def _blacklist_seat(self, seat, name):
        name = str(name or "").strip()
        if name and not any(
                e.get("name") == name for e in self._blacklist):
            self._blacklist.append({"name": name, "ip": ""})
        self._remove_seat_row(seat, tr("kill_manage_blacklisted"))
        self._refresh_blacklist()

    def _refresh_blacklist(self):
        if self._bl_lay is None:
            return
        while self._bl_lay.count():
            item = self._bl_lay.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()
        if not self._blacklist:
            empty = QLabel(tr("kill_manage_blacklist_empty"), self._bl_host)
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet(
                f"color: {theme.SUBTLE}; font-size: 12px; padding: 14px 0;"
                " background: transparent;"
            )
            self._bl_lay.addWidget(empty)
            self._bl_lay.addStretch(1)
            return
        for entry in list(self._blacklist):
            row = QFrame(self._bl_host)
            row.setObjectName("uiListItem")
            row.setStyleSheet(theme.LIST_ITEM_QSS)
            rl = QHBoxLayout(row)
            rl.setContentsMargins(10, 6, 10, 6)
            rl.setSpacing(8)
            name_lbl = QLabel(
                str(entry.get("name") or tr("key_search_unnamed")), row)
            name_lbl.setStyleSheet(
                f"color: {theme.INK}; font-size: 12px; font-weight: 600;"
                " background: transparent;"
            )
            rl.addWidget(name_lbl)
            ip = str(entry.get("ip") or "")
            if ip:
                ip_lbl = QLabel(tr("kill_manage_blacklist_ip", ip=ip), row)
                ip_lbl.setStyleSheet(theme.SUBTLE_QSS)
                rl.addWidget(ip_lbl)
            rl.addStretch(1)
            rm_btn = _make_btn(tr("kill_manage_blacklist_remove"),
                               primary=False, height=26, min_width=50)
            rm_btn.setStyleSheet(theme.SMALL_BTN_QSS)
            rm_btn.clicked.connect(
                lambda _=False, e=entry: self._remove_blacklist_entry(e))
            rl.addWidget(rm_btn)
            self._bl_lay.addWidget(row)
        self._bl_lay.addStretch(1)

    def _remove_blacklist_entry(self, entry):
        try:
            self._blacklist.remove(entry)
        except ValueError:
            pass
        self._refresh_blacklist()

    def _on_save(self):
        name = self._name_edit.text().strip()
        if not name:
            self._error.setText(tr("editor_name_required"))
            self._error.setVisible(True)
            self._name_edit.setFocus()
            return
        settings = {}
        for key, _t, _h in self.SETTING_ITEMS:
            settings[key] = bool(getattr(self, f"_sw_{key}").isChecked())
        self._result = {
            "room_name": name,
            "pin": self._pin_edit.text().strip()[:32],
            "settings": settings,
            "kicked": sorted(self._kicked),
            "blacklist": copy.deepcopy(self._blacklist),
        }
        self.accept()

    def get_result(self):
        return self._result


# ==================== 举报玩家 ====================
REPORT_REASON_KEYS = (
    ("cheat", "kill_report_reason_cheat"),
    ("profanity", "kill_report_reason_profanity"),
    ("afk", "kill_report_reason_afk"),
    ("grief", "kill_report_reason_grief"),
    ("other", "kill_report_reason_other"),
)


class ReportDialog(_ModalOverlay):
    """举报玩家：选择被举报玩家 + 理由（可补充说明）"""

    def __init__(self, parent, players=None, self_seat=1):
        try:
            self_seat = int(self_seat)
        except (TypeError, ValueError):
            self_seat = 1
        self._players = []
        for p in players or []:
            if not isinstance(p, dict) or not p.get("occupied"):
                continue
            try:
                seat = int(p.get("seat") or 0)
            except (TypeError, ValueError):
                continue
            if not (1 <= seat <= 12) or seat == self_seat:
                continue
            self._players.append({"seat": seat, "name": str(p.get("name") or "")})
        self._target = None
        self._reason = None
        self._target_btns = {}
        self._reason_btns = {}
        self._result = None
        super().__init__(parent, card_width=500)
        self._build()

    def _build(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(26, 20, 26, 20)
        lay.setSpacing(10)

        title = QLabel(tr("kill_report_title"))
        title.setStyleSheet(theme.TITLE_QSS)
        lay.addWidget(title)

        lay.addWidget(self._section_label(tr("kill_report_target")))
        if not self._players:
            empty = QLabel(tr("kill_report_none_players"))
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet(
                f"color: {theme.SUBTLE}; font-size: 13px; padding: 16px 0;"
                " background: transparent;"
            )
            lay.addWidget(empty)
        else:
            host = QWidget(self._card)
            host.setStyleSheet("background: transparent;")
            flow = FlowLayout(host, 0, 6, 6)
            for p in self._players:
                text = f"{p['seat']} 号 · {p['name']}"
                btn = self._make_chip(text)
                btn.clicked.connect(
                    lambda _=False, s=p["seat"]: self._select_target(s))
                flow.addWidget(btn)
                self._target_btns[p["seat"]] = btn
            lay.addWidget(host)

        lay.addWidget(self._section_label(tr("kill_report_reason")))
        r_host = QWidget(self._card)
        r_host.setStyleSheet("background: transparent;")
        r_flow = FlowLayout(r_host, 0, 6, 6)
        for code, key in REPORT_REASON_KEYS:
            btn = self._make_chip(tr(key))
            btn.clicked.connect(
                lambda _=False, c=code: self._select_reason(c))
            r_flow.addWidget(btn)
            self._reason_btns[code] = btn
        lay.addWidget(r_host)

        self._detail_edit = QLineEdit(self._card)
        self._detail_edit.setFixedHeight(36)
        self._detail_edit.setMaxLength(100)
        self._detail_edit.setPlaceholderText(tr("kill_report_detail_ph"))
        self._detail_edit.setStyleSheet(LINE_EDIT_QSS)
        lay.addWidget(self._detail_edit)

        self._error = QLabel("")
        self._error.setWordWrap(True)
        self._error.setStyleSheet(
            f"color: {theme.DANGER}; font-size: 12px; background: transparent;"
        )
        self._error.setVisible(False)
        lay.addWidget(self._error)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        btns.addStretch(1)
        cancel = _make_btn(tr("editor_cancel"), primary=False)
        cancel.clicked.connect(self.reject)
        submit = _make_btn(tr("kill_report_submit"))
        submit.setEnabled(bool(self._players))
        submit.clicked.connect(self._on_submit)
        btns.addWidget(cancel)
        btns.addWidget(submit)
        lay.addLayout(btns)

    def _section_label(self, text):
        lbl = QLabel(text)
        lbl.setStyleSheet(theme.SECTION_MUTED_QSS)
        return lbl

    def _make_chip(self, text):
        btn = QPushButton(text)
        btn.setCheckable(True)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFixedHeight(28)
        btn.setFocusPolicy(Qt.NoFocus)
        btn.setStyleSheet(theme.CHIP_QSS)
        return btn

    def _select_target(self, seat):
        # 单选：再次点击已选项保持选中
        for s, btn in self._target_btns.items():
            btn.setChecked(s == seat)
        self._target = seat
        self._clear_error()

    def _select_reason(self, code):
        for c, btn in self._reason_btns.items():
            btn.setChecked(c == code)
        self._reason = code
        self._clear_error()

    def _clear_error(self, *_):
        if self._error.isVisible():
            self._error.setVisible(False)

    def _on_submit(self):
        if self._target is None or self._reason is None:
            self._error.setText(tr("kill_report_invalid"))
            self._error.setVisible(True)
            return
        detail = self._detail_edit.text().strip()[:100]
        self._result = (self._target, self._reason, detail)
        self.accept()

    def get_result(self):
        return self._result


# ==================== 发起投票 ====================
class VoteDialog(_ModalOverlay):
    """发起投票：描述 + 2~4 个选项"""

    MAX_OPTIONS = 4
    MIN_OPTIONS = 2

    def __init__(self, parent):
        self._option_rows = []
        self._result = None
        super().__init__(parent, card_width=560)
        self._build()

    def _build(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(26, 20, 26, 20)
        lay.setSpacing(10)

        title = QLabel(tr("kill_vote_title"))
        title.setStyleSheet(theme.TITLE_QSS)
        lay.addWidget(title)

        desc_lbl = QLabel(tr("kill_vote_desc_label"))
        desc_lbl.setStyleSheet(theme.SECTION_MUTED_QSS)
        lay.addWidget(desc_lbl)
        self._desc = QTextEdit()
        self._desc.setPlaceholderText(tr("kill_vote_desc_ph"))
        self._desc.setFixedHeight(76)
        self._desc.setStyleSheet(TEXT_EDIT_QSS)
        self._desc.textChanged.connect(self._clear_error)
        lay.addWidget(self._desc)

        opt_lbl = QLabel(tr("kill_vote_options_label"))
        opt_lbl.setStyleSheet(theme.SECTION_MUTED_QSS)
        lay.addWidget(opt_lbl)

        self._options_host = QWidget(self._card)
        self._options_host.setStyleSheet("background: transparent;")
        self._options_lay = QVBoxLayout(self._options_host)
        self._options_lay.setContentsMargins(0, 0, 0, 0)
        self._options_lay.setSpacing(8)
        lay.addWidget(self._options_host)

        self._add_btn = _make_btn(tr("kill_vote_add"), primary=False,
                                  height=34, min_width=120)
        self._add_btn.clicked.connect(self._add_option)
        lay.addWidget(self._add_btn, 0, Qt.AlignLeft)

        self._error = QLabel("")
        self._error.setWordWrap(True)
        self._error.setStyleSheet(
            f"color: {theme.DANGER}; font-size: 12px; background: transparent;"
        )
        self._error.setVisible(False)
        lay.addWidget(self._error)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        btns.addStretch(1)
        cancel = _make_btn(tr("editor_cancel"), primary=False)
        cancel.clicked.connect(self.reject)
        submit = _make_btn(tr("kill_vote_submit"))
        submit.clicked.connect(self._on_submit)
        btns.addWidget(cancel)
        btns.addWidget(submit)
        lay.addLayout(btns)

        for _ in range(self.MIN_OPTIONS):
            self._add_option()

    def _add_option(self):
        if len(self._option_rows) >= self.MAX_OPTIONS:
            return
        index = len(self._option_rows) + 1
        row = QWidget(self._options_host)
        row.setStyleSheet("background: transparent;")
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        edit = QLineEdit()
        edit.setFixedHeight(36)
        edit.setMaxLength(60)
        edit.setPlaceholderText(tr("kill_vote_option_ph", n=index))
        edit.setStyleSheet(LINE_EDIT_QSS)
        edit.textChanged.connect(self._clear_error)
        del_btn = _make_btn(tr("kill_vote_remove"), primary=False,
                            height=32, min_width=58)
        del_btn.setStyleSheet(theme.SMALL_BTN_QSS)
        lay.addWidget(edit, 1)
        lay.addWidget(del_btn)
        self._options_lay.addWidget(row)
        entry = {"row": row, "edit": edit, "del": del_btn}
        del_btn.clicked.connect(lambda _=False, e=entry: self._remove_option(e))
        self._option_rows.append(entry)
        self._refresh_options()

    def _remove_option(self, entry):
        if len(self._option_rows) <= self.MIN_OPTIONS:
            return
        self._option_rows.remove(entry)
        entry["row"].setParent(None)
        entry["row"].deleteLater()
        self._refresh_options()
        self._clear_error()

    def _refresh_options(self):
        for i, entry in enumerate(self._option_rows):
            entry["edit"].setPlaceholderText(tr("kill_vote_option_ph", n=i + 1))
            entry["del"].setEnabled(len(self._option_rows) > self.MIN_OPTIONS)
        self._add_btn.setEnabled(len(self._option_rows) < self.MAX_OPTIONS)

    def _clear_error(self, *_):
        if self._error.isVisible():
            self._error.setVisible(False)

    def _on_submit(self):
        desc = self._desc.toPlainText().strip()
        options = [e["edit"].text().strip() for e in self._option_rows]
        options = [o for o in options if o]
        if not desc or len(options) < self.MIN_OPTIONS:
            self._error.setText(tr("kill_vote_invalid"))
            self._error.setVisible(True)
            return
        self._result = (desc, options)
        self.accept()

    def get_result(self):
        return self._result


# ==================== 板子设置 ====================
class BoardSelectDialog(_ModalOverlay):
    """选择板子并调整该板子的规则 / 角色特性"""

    def __init__(self, parent, font_family, current_board=None, boards=None):
        self._font_family = font_family
        self._boards = [copy.deepcopy(b) for b in (boards or [])
                        if isinstance(b, dict)]
        self._current = copy.deepcopy(current_board) if isinstance(
            current_board, dict) else None
        self._index = 0
        self._result = None
        if self._current is not None:
            cur_id = self._current.get("id")
            cur_name = self._current.get("name")
            for i, b in enumerate(self._boards):
                if (cur_id and b.get("id") == cur_id) or (
                        b.get("name") == cur_name):
                    self._index = i
                    self._boards[i] = self._current
                    break
        super().__init__(parent, card_width=620)
        self._build()

    def _build(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(26, 20, 26, 20)
        lay.setSpacing(10)

        title = QLabel(tr("kill_board_settings_title"))
        title.setStyleSheet(theme.TITLE_QSS)
        lay.addWidget(title)

        sel_label = QLabel(tr("kill_board_select"))
        sel_label.setStyleSheet(theme.SECTION_MUTED_QSS)
        lay.addWidget(sel_label)

        if not self._boards:
            empty = QLabel(tr("kill_board_none"))
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet(
                f"color: {theme.SUBTLE}; font-size: 13px; padding: 30px 0;"
                " background: transparent;"
            )
            lay.addWidget(empty)
            btns = QHBoxLayout()
            btns.addStretch(1)
            close = _make_btn(tr("about_close"), primary=False)
            close.clicked.connect(self.reject)
            btns.addWidget(close)
            lay.addLayout(btns)
            return

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet(SCROLL_STYLE)
        scroll.setFixedHeight(min(190, 46 * len(self._boards) + 10))
        host = QWidget()
        host.setStyleSheet("background: transparent;")
        hl = QVBoxLayout(host)
        hl.setContentsMargins(0, 0, 4, 0)
        hl.setSpacing(6)
        self._board_btns = []
        for i, b in enumerate(self._boards):
            btn = QPushButton(self._board_button_text(b), host)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(40)
            btn.setAutoDefault(False)
            btn.clicked.connect(lambda _=False, idx=i: self._select(idx))
            btn.setStyleSheet(self._board_btn_qss())
            hl.addWidget(btn)
            self._board_btns.append(btn)
        hl.addStretch(1)
        scroll.setWidget(host)
        lay.addWidget(scroll)

        # 详情
        self._detail_name = QLabel()
        self._detail_name.setStyleSheet(
            f"color: {theme.INK}; font-size: 16px; font-weight: bold;"
            " background: transparent;"
        )
        self._detail_desc = QLabel()
        self._detail_desc.setWordWrap(True)
        self._detail_desc.setStyleSheet(theme.SUBTLE_QSS)
        self._detail_roles = QLabel()
        self._detail_roles.setWordWrap(True)
        self._detail_roles.setStyleSheet(theme.BODY_QSS)
        self._detail_rules = QLabel()
        self._detail_rules.setWordWrap(True)
        self._detail_rules.setStyleSheet(theme.HINT_QSS)
        lay.addWidget(self._detail_name)
        lay.addWidget(self._detail_desc)
        lay.addWidget(self._detail_roles)
        lay.addWidget(self._detail_rules)

        edit_btn = _make_btn(tr("kill_board_edit_rules"), primary=False,
                             height=34, min_width=136)
        edit_btn.clicked.connect(self._edit_rules)
        lay.addWidget(edit_btn, 0, Qt.AlignLeft)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        btns.addStretch(1)
        cancel = _make_btn(tr("editor_cancel"), primary=False)
        cancel.clicked.connect(self.reject)
        save = _make_btn(tr("kill_board_save"))
        save.clicked.connect(self._on_save)
        btns.addWidget(cancel)
        btns.addWidget(save)
        lay.addLayout(btns)

        self._select(self._index, refresh_only=True)

    def _board_button_text(self, board):
        n = sum(int(e.get("count", 0) or 0) for e in board.get("roles") or []
                if isinstance(e, dict))
        return f"{board.get('name') or '?'}  ·  {tr('kill_board_players', n=n)}"

    @staticmethod
    def _board_btn_qss():
        return f"""
            QPushButton {{
                background: {theme.CARD_BG};
                border: 1px solid {theme.CARD_BORDER};
                border-radius: 10px;
                color: {theme.INK};
                font-size: 13px;
                text-align: left;
                padding: 0 14px;
            }}
            QPushButton:hover {{
                background: {theme.ACCENT_HOVER};
                border-color: {theme.ACCENT};
            }}
            QPushButton:checked {{
                background: {theme.ACCENT_SOFT};
                border: 1px solid {theme.ACCENT};
                color: {theme.ACCENT_DARK};
                font-weight: bold;
            }}
        """

    def _select(self, idx, refresh_only=False):
        if not (0 <= idx < len(self._boards)):
            return
        self._index = idx
        for i, btn in enumerate(self._board_btns):
            btn.setChecked(i == idx)
        board = self._boards[idx]
        self._detail_name.setText(board.get("name") or "?")
        self._detail_desc.setText(board.get("desc") or "")
        roles = _roles_text(board)
        self._detail_roles.setText(
            f"{tr('kill_board_roles')}：{roles or '—'}")
        self._detail_rules.setText(
            f"{tr('kill_board_rules')}：\n" + "\n".join(
                "· " + line for line in _board_rule_lines(board)))

    def _edit_rules(self):
        if not self._boards:
            return
        board = self._boards[self._index]
        dlg = BoardRulesDialog(self, self._font_family, board=board)
        dlg.exec()
        result = dlg.get_result()
        if result is None:
            return
        vote, overrides, sheriff = result if len(result) >= 3 else (
            result[0], result[1], None)
        updated = copy.deepcopy(board)
        rules = dict(updated.get("rules") or {}) if isinstance(
            updated.get("rules"), dict) else {}
        rules["vote"] = normalize_vote_rules({"vote": vote})
        if isinstance(sheriff, dict):
            rules["sheriff"] = sheriff
        elif isinstance(sheriff, bool):
            rules["sheriff"] = {"enabled": sheriff}
        updated["rules"] = rules
        if overrides:
            updated["role_overrides"] = overrides
        else:
            updated.pop("role_overrides", None)
        self._boards[self._index] = updated
        self._select(self._index, refresh_only=True)

    def _on_save(self):
        if not self._boards:
            self.reject()
            return
        self._result = self._boards[self._index]
        self.accept()

    def get_board(self):
        return self._result


# ==================== 板子图鉴（书本） ====================
class BoardInfoDialog(_ModalOverlay):
    """点击书本：查看当前板子的角色构成与规则设置"""

    def __init__(self, parent, board=None):
        self._board = board if isinstance(board, dict) else None
        super().__init__(parent, card_width=560)
        self._build()

    def _build(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(26, 20, 26, 20)
        lay.setSpacing(10)

        title = QLabel(tr("kill_book_title"))
        title.setStyleSheet(theme.TITLE_QSS)
        lay.addWidget(title)

        if not self._board:
            empty = QLabel(tr("kill_board_none"))
            empty.setAlignment(Qt.AlignCenter)
            empty.setWordWrap(True)
            empty.setStyleSheet(
                f"color: {theme.SUBTLE}; font-size: 13px; padding: 30px 0;"
                " background: transparent;"
            )
            lay.addWidget(empty)
        else:
            name = QLabel(self._board.get("name") or "?")
            name.setStyleSheet(
                f"color: {theme.INK}; font-size: 18px; font-weight: bold;"
                " background: transparent;"
            )
            desc = QLabel(self._board.get("desc") or "")
            desc.setWordWrap(True)
            desc.setStyleSheet(theme.SUBTLE_QSS)
            lay.addWidget(name)
            lay.addWidget(desc)

            roles_lbl = QLabel(tr("kill_board_roles"))
            roles_lbl.setStyleSheet(theme.SECTION_MUTED_QSS)
            lay.addWidget(roles_lbl)
            roles_val = QLabel(_roles_text(self._board) or "—")
            roles_val.setWordWrap(True)
            roles_val.setStyleSheet(theme.BODY_QSS)
            lay.addWidget(roles_val)

            rules_lbl = QLabel(tr("kill_board_rules"))
            rules_lbl.setStyleSheet(theme.SECTION_MUTED_QSS)
            lay.addWidget(rules_lbl)
            rules_val = QLabel("\n".join(
                "· " + line for line in _board_rule_lines(self._board)))
            rules_val.setWordWrap(True)
            rules_val.setStyleSheet(theme.BODY_QSS)
            lay.addWidget(rules_val)

        btns = QHBoxLayout()
        btns.addStretch(1)
        close = _make_btn(tr("about_close"), primary=False)
        close.clicked.connect(self.accept)
        btns.addWidget(close)
        lay.addLayout(btns)
