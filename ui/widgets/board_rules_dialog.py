# -*- coding: utf-8 -*-
"""
板子规则与角色特性浮窗

- 投票规则：允许投自己 / 允许弃票 / 平票处理（全局规则，写入 board["rules"]["vote"]）
- 角色特性：按角色覆盖技能参数（写入 board["role_overrides"]）

这里的调整只影响当前板子，不会改动角色库里的角色本身。
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QScrollArea, QFrame, QSizePolicy,
)

from common.character_utils import snapshot_character
from common.i18n import tr
from ..constants import SCROLL_STYLE, BTN_PRIMARY_QSS, BTN_SECONDARY_QSS
from .. import theme
from .modal_overlay import _ModalOverlay
from .number_stepper import NumberStepper

from core.roles import (
    ABILITY_WOLF_CHAT, board_role_overrides, get_character_id,
    infer_abilities, merge_params,
)
from core.rules import (
    TIE_MODE_NO_EXILE, TIE_MODE_RANDOM, TIE_MODE_REVOTE, get_vote_rules,
    get_sheriff_rules,
)
from core.schema import ABILITY_PARAM_DEFAULTS, ABILITY_PARAM_CHOICES


TIE_MODE_KEYS = (
    (TIE_MODE_NO_EXILE, "board_rules_tie_no_exile"),
    (TIE_MODE_RANDOM, "board_rules_tie_random"),
    (TIE_MODE_REVOTE, "board_rules_tie_revote"),
)


def normalize_vote_rules(raw):
    """把 board["rules"]（或其中的 vote）规整成完整投票规则 dict"""
    if isinstance(raw, dict) and "vote" in raw:
        return get_vote_rules(raw)
    return get_vote_rules({"vote": raw})


def describe_vote_rules(vote):
    """投票规则的一句话摘要（板子详情 / 编辑器用）"""
    vote = normalize_vote_rules(vote)
    parts = [
        tr("board_rules_vote_self_on") if vote["allow_self_vote"]
        else tr("board_rules_vote_self_off"),
        tr("board_rules_vote_abstain_on") if vote["allow_abstain"]
        else tr("board_rules_vote_abstain_off"),
    ]
    for mode, key in TIE_MODE_KEYS:
        if vote["tie_mode"] == mode:
            parts.append(tr(key))
            break
    return " · ".join(parts)


def count_role_overrides(overrides):
    """统计板子 role_overrides 里实际覆盖了多少项参数"""
    n = 0
    if isinstance(overrides, dict):
        for table in overrides.values():
            if not isinstance(table, dict):
                continue
            for params in table.values():
                if isinstance(params, dict):
                    n += len(params)
    return n


def describe_board_rules(board):
    """板子规则摘要：投票规则 + 角色特性调整数；未做任何调整返回空串"""
    if not isinstance(board, dict):
        return ""
    has_rules = isinstance(board.get("rules"), dict) and bool(board["rules"])
    overrides = board.get("role_overrides")
    n = count_role_overrides(overrides)
    if not has_rules and n == 0:
        return ""
    vote = normalize_vote_rules(board.get("rules"))
    traits = (tr("board_rules_traits_count", n=n) if n
              else tr("board_rules_traits_default"))
    parts = [describe_vote_rules(vote)]
    if get_sheriff_rules(board.get("rules")).get("enabled"):
        parts.append(tr("board_rules_sheriff_enabled_short"))
    parts.append(traits)
    return " · ".join(parts)


def _param_label(ability, key):
    return tr(f"param_{ability}_{key}")


def _choice_label(ability, key, choice):
    return tr(f"param_{ability}_{key}_{choice}")


class BoardRulesDialog(_ModalOverlay):
    """板子规则与角色特性编辑浮窗"""

    def __init__(self, parent, font_family, board=None, characters=None):
        self._font_family = font_family
        self._board = dict(board) if board else {}
        self._roles = []
        for entry in self._board.get("roles") or []:
            if not isinstance(entry, dict):
                continue
            role = entry.get("role")
            if isinstance(role, dict) and role:
                self._roles.append(snapshot_character(role))

        self._vote = normalize_vote_rules(self._board.get("rules"))
        self._sheriff = get_sheriff_rules(self._board.get("rules"))

        # 角色特性取值：_values[(role_key, ability, param)] = 当前值
        # _base 是角色自身默认值（schema + 角色 params，不含板子覆盖）
        self._values = {}
        self._base = {}
        self._role_abilities = {}
        for role in self._roles:
            key = get_character_id(role)
            table = board_role_overrides(self._board, role)
            abilities = self._collect_abilities(role)
            self._role_abilities[key] = abilities
            for ability in abilities:
                base = merge_params(role, ability)
                current = merge_params(role, ability, table)
                for pkey in base:
                    self._base[(key, ability, pkey)] = base[pkey]
                    self._values[(key, ability, pkey)] = current.get(
                        pkey, base[pkey])

        self._marks = {}
        self._choice_btns = {}
        self._syncers = {}
        self._role_status = {}
        self._role_reset = {}
        self._role_toggle = {}
        self._role_panel = {}
        self._expanded = set()
        self._result = None

        super().__init__(parent, card_width=660)
        self._build_card_content()

    # ==================== 数据 ====================
    @staticmethod
    def _collect_abilities(role):
        abilities = infer_abilities(role)
        return [
            a for a in ABILITY_PARAM_DEFAULTS
            if a in abilities and a != ABILITY_WOLF_CHAT
        ]

    def _count_overrides(self, role_key):
        n = 0
        for ability in self._role_abilities.get(role_key, []):
            for pkey in ABILITY_PARAM_DEFAULTS[ability]:
                k = (role_key, ability, pkey)
                if k in self._values and self._values[k] != self._base[k]:
                    n += 1
        return n

    def _set_sheriff_enabled(self, enabled):
        self._sheriff["enabled"] = bool(enabled)
        self._sheriff_btn.setChecked(bool(enabled))

    def _collect_result(self):
        overrides = {}
        for role in self._roles:
            key = get_character_id(role)
            table = {}
            for ability in self._role_abilities.get(key, []):
                diff = {}
                for pkey in ABILITY_PARAM_DEFAULTS[ability]:
                    k = (key, ability, pkey)
                    if k in self._values and self._values[k] != self._base[k]:
                        diff[pkey] = self._values[k]
                if diff:
                    table[ability] = diff
            if table:
                overrides[key] = table
        return (normalize_vote_rules(self._vote), overrides,
                dict(self._sheriff))

    # ==================== 界面 ====================
    def _build_card_content(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(28, 20, 28, 20)
        lay.setSpacing(10)

        title = QLabel(tr("board_rules_title"))
        title.setStyleSheet(
            "font-size: 20px; font-weight: bold; color: #1a1d24;"
            " background: transparent;"
        )
        lay.addWidget(title)

        hint = QLabel(tr("board_rules_hint"))
        hint.setWordWrap(True)
        hint.setStyleSheet(
            "color: #909098; font-size: 12px; background: transparent;"
        )
        lay.addWidget(hint)

        # ---- 投票规则 ----
        lay.addWidget(self._make_section_label(
            tr("board_rules_vote_section")))

        vote_row = QHBoxLayout()
        vote_row.setSpacing(8)
        self._self_btn = self._make_chip(tr("board_rules_vote_self"))
        self._self_btn.setChecked(bool(self._vote["allow_self_vote"]))
        self._self_btn.clicked.connect(
            lambda checked: self._set_vote("allow_self_vote", bool(checked))
        )
        self._abstain_btn = self._make_chip(tr("board_rules_vote_abstain"))
        self._abstain_btn.setChecked(bool(self._vote["allow_abstain"]))
        self._abstain_btn.clicked.connect(
            lambda checked: self._set_vote("allow_abstain", bool(checked))
        )
        vote_row.addWidget(self._self_btn)
        vote_row.addWidget(self._abstain_btn)
        vote_row.addStretch(1)
        lay.addLayout(vote_row)

        tie_row = QHBoxLayout()
        tie_row.setSpacing(8)
        tie_label = QLabel(tr("board_rules_tie_label"))
        tie_label.setStyleSheet(
            "color: #6a6d74; font-size: 12px; font-weight: 600;"
            " background: transparent;"
        )
        tie_row.addWidget(tie_label)
        self._tie_btns = {}
        for mode, key in TIE_MODE_KEYS:
            btn = self._make_chip(tr(key))
            btn.setChecked(self._vote["tie_mode"] == mode)
            btn.clicked.connect(
                lambda checked=False, m=mode: self._set_tie_mode(m)
            )
            self._tie_btns[mode] = btn
            tie_row.addWidget(btn)
        tie_row.addStretch(1)
        lay.addLayout(tie_row)

        # ---- 警长 ----
        sheriff_row = QHBoxLayout()
        sheriff_row.setSpacing(8)
        sheriff_label = QLabel(tr("board_rules_sheriff_label"))
        sheriff_label.setStyleSheet(
            "color: #6a6d74; font-size: 12px; font-weight: 600;"
            " background: transparent;"
        )
        sheriff_row.addWidget(sheriff_label)
        self._sheriff_btn = self._make_chip(tr("board_rules_sheriff_chip"))
        self._sheriff_btn.setChecked(bool(self._sheriff.get("enabled")))
        self._sheriff_btn.clicked.connect(
            lambda checked=False: self._set_sheriff_enabled(bool(checked)))
        sheriff_row.addWidget(self._sheriff_btn)
        sheriff_row.addStretch(1)
        lay.addLayout(sheriff_row)
        sheriff_hint = QLabel(tr("board_rules_sheriff_hint"))
        sheriff_hint.setWordWrap(True)
        sheriff_hint.setStyleSheet(
            "color: #909098; font-size: 11px; background: transparent;"
        )
        lay.addWidget(sheriff_hint)

        # ---- 角色特性 ----
        lay.addWidget(self._make_section_label(
            tr("board_rules_traits_section")))
        traits_hint = QLabel(tr("board_rules_traits_hint"))
        traits_hint.setWordWrap(True)
        traits_hint.setStyleSheet(
            "color: #909098; font-size: 12px; background: transparent;"
        )
        lay.addWidget(traits_hint)

        self._roles_scroll = QScrollArea()
        self._roles_scroll.setWidgetResizable(True)
        self._roles_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._roles_scroll.setFrameShape(QFrame.NoFrame)
        self._roles_scroll.setStyleSheet(SCROLL_STYLE)
        self._roles_scroll.setFixedHeight(310)

        self._roles_container = QWidget()
        self._roles_container.setStyleSheet("background: transparent;")
        self._roles_layout = QVBoxLayout(self._roles_container)
        self._roles_layout.setContentsMargins(0, 0, 6, 0)
        self._roles_layout.setSpacing(8)

        if not self._roles:
            empty = QLabel(tr("board_rules_traits_empty"))
            empty.setStyleSheet(
                "color: #909098; font-size: 13px; background: transparent;"
            )
            self._roles_layout.addWidget(empty)
        for role in self._roles:
            self._build_role_block(role)
        self._roles_layout.addStretch(1)
        self._roles_scroll.setWidget(self._roles_container)
        lay.addWidget(self._roles_scroll)

        # ---- 底部按钮 ----
        lay.addSpacing(4)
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

        save_btn = QPushButton(tr("editor_save"))
        save_btn.setCursor(Qt.PointingHandCursor)
        save_btn.setFixedHeight(40)
        save_btn.setMinimumWidth(92)
        save_btn.setAutoDefault(False)
        save_btn.setDefault(True)
        save_btn.setStyleSheet(BTN_PRIMARY_QSS)
        save_btn.clicked.connect(self._on_save)

        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        lay.addLayout(btn_row)

    def _make_section_label(self, text):
        l = QLabel(text)
        l.setStyleSheet(
            "font-size: 13px; color: #1a1d24; font-weight: bold;"
            " background: transparent;"
        )
        return l

    def _make_chip(self, text):
        btn = QPushButton(text)
        btn.setCheckable(True)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFixedHeight(28)
        btn.setStyleSheet(theme.CHIP_QSS)
        return btn

    # ---------- 投票规则事件 ----------
    def _set_vote(self, key, value):
        self._vote[key] = bool(value)

    def _set_tie_mode(self, mode):
        self._vote["tie_mode"] = mode
        for m, btn in self._tie_btns.items():
            btn.setChecked(m == mode)

    # ---------- 角色特性界面 ----------
    def _build_role_block(self, role):
        key = get_character_id(role)
        block = QWidget()
        block.setStyleSheet("background: transparent;")
        block_lay = QVBoxLayout(block)
        block_lay.setContentsMargins(0, 0, 0, 0)
        block_lay.setSpacing(4)

        header = QHBoxLayout()
        header.setSpacing(8)
        toggle = QPushButton()
        toggle.setCheckable(True)
        toggle.setCursor(Qt.PointingHandCursor)
        toggle.setFixedHeight(36)
        toggle.setStyleSheet("""
            QPushButton {
                text-align: left;
                background: #f5f6f8;
                border: 1px solid rgba(0, 0, 0, 10);
                border-radius: 8px;
                padding: 0 12px;
                font-size: 13px;
                font-weight: bold;
                color: #1a1d24;
            }
            QPushButton:hover {
                background: #eef3fd;
                border-color: #5b8def;
            }
            QPushButton:checked {
                background: #eef3fd;
                border-color: #5b8def;
                color: #2f5fc9;
            }
        """)
        self._role_toggle[key] = toggle

        status = QLabel()
        status.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        status.setStyleSheet(
            "color: #909098; font-size: 11px; font-weight: bold;"
            " background: transparent;"
        )
        self._role_status[key] = status

        reset = QPushButton(tr("board_rules_reset_role"))
        reset.setCursor(Qt.PointingHandCursor)
        reset.setFixedHeight(26)
        reset.setStyleSheet("""
            QPushButton {
                background: rgba(0, 0, 0, 5);
                border: 1px solid rgba(0, 0, 0, 18);
                border-radius: 13px;
                color: #5a5d64;
                font-size: 11px;
                padding: 0 10px;
            }
            QPushButton:hover {
                background: rgba(209, 59, 63, 18);
                border-color: rgba(209, 59, 63, 90);
                color: #d13b3f;
            }
        """)
        reset.clicked.connect(lambda checked=False, k=key: self._reset_role(k))
        self._role_reset[key] = reset

        header.addWidget(toggle, 1)
        header.addWidget(status)
        header.addWidget(reset)
        block_lay.addLayout(header)

        panel = QWidget()
        panel.setStyleSheet("background: transparent;")
        panel_lay = QVBoxLayout(panel)
        panel_lay.setContentsMargins(14, 2, 4, 6)
        panel_lay.setSpacing(6)

        abilities = self._role_abilities.get(key, [])
        if not abilities:
            none_label = QLabel(tr("board_rules_traits_none"))
            none_label.setStyleSheet(
                "color: #909098; font-size: 12px; background: transparent;"
            )
            panel_lay.addWidget(none_label)
        for ability in abilities:
            ability_label = QLabel(self._ability_name(ability))
            ability_label.setStyleSheet(
                "color: #1a1d24; font-size: 12px; font-weight: bold;"
                " background: transparent;"
            )
            panel_lay.addWidget(ability_label)
            for pkey in ABILITY_PARAM_DEFAULTS[ability]:
                k = (key, ability, pkey)
                if k not in self._values:
                    continue
                panel_lay.addLayout(self._build_param_row(k))

        self._role_panel[key] = panel
        block_lay.addWidget(panel)

        expanded = self._count_overrides(key) > 0
        self._set_toggle_text(key, expanded)
        toggle.setChecked(expanded)
        toggle.toggled.connect(
            lambda checked, k=key: self._toggle_role(k, checked)
        )
        panel.setVisible(expanded)
        self._roles_layout.addWidget(block)
        self._refresh_role_status(key)

    def _ability_name(self, ability):
        text = tr(f"runner_ability_{ability}")
        return text if text != f"runner_ability_{ability}" else ability

    def _build_param_row(self, k):
        key, ability, pkey = k
        row = QHBoxLayout()
        row.setSpacing(8)

        label = QLabel(_param_label(ability, pkey))
        label.setStyleSheet(
            "color: #5a5d64; font-size: 12px; background: transparent;"
        )
        row.addWidget(label)

        mark = QLabel(tr("board_rules_override_mark"))
        mark.setStyleSheet(
            "color: #5b8def; font-size: 11px; font-weight: bold;"
            " background: transparent;"
        )
        mark.setVisible(self._values[k] != self._base[k])
        self._marks[k] = mark
        row.addWidget(mark)
        row.addStretch(1)

        value = self._values[k]
        choices = ABILITY_PARAM_CHOICES.get((ability, pkey))
        if isinstance(value, bool):
            btn = self._make_chip(
                tr("board_rules_on") if value else tr("board_rules_off"))
            btn.setChecked(value)
            btn.clicked.connect(
                lambda checked, kk=k: self._on_bool_clicked(kk, checked)
            )

            def sync(v, b=btn):
                b.setChecked(bool(v))
                b.setText(tr("board_rules_on") if v
                          else tr("board_rules_off"))
            self._syncers[k] = sync
            row.addWidget(btn)
        elif choices:
            box = QWidget()
            box.setStyleSheet("background: transparent;")
            box_lay = QHBoxLayout(box)
            box_lay.setContentsMargins(0, 0, 0, 0)
            box_lay.setSpacing(6)
            btns = {}
            for choice in choices:
                btn = self._make_chip(_choice_label(ability, pkey, choice))
                btn.setChecked(choice == value)
                btn.clicked.connect(
                    lambda checked, kk=k, c=choice: self._on_choice_clicked(
                        kk, c)
                )
                btns[choice] = btn
                box_lay.addWidget(btn)
            self._choice_btns[k] = btns

            def sync(v, bs=btns):
                for c, b in bs.items():
                    b.setChecked(c == v)
            self._syncers[k] = sync
            row.addWidget(box)
        else:
            try:
                ivalue = int(value)
            except (TypeError, ValueError):
                ivalue = 0
            stepper = NumberStepper(
                self._font_family, value=ivalue, minimum=0, maximum=99)
            stepper.valueChanged.connect(
                lambda v, kk=k: self._on_int_changed(kk, v)
            )

            def sync(v, s=stepper):
                try:
                    s.setValue(int(v))
                except (TypeError, ValueError):
                    s.setValue(0)
            self._syncers[k] = sync
            row.addWidget(stepper)
        return row

    # ---------- 角色特性事件 ----------
    def _set_toggle_text(self, key, expanded):
        toggle = self._role_toggle.get(key)
        if toggle is None:
            return
        role = next((r for r in self._roles
                     if get_character_id(r) == key), None)
        name = (role.get("name") if role else "") or "?"
        arrow = "▼" if expanded else "▶"
        toggle.setText(f"{arrow}  {name}")

    def _toggle_role(self, key, checked):
        self._set_toggle_text(key, bool(checked))
        panel = self._role_panel.get(key)
        if panel is not None:
            panel.setVisible(bool(checked))

    def _on_bool_clicked(self, k, checked):
        self._set_value(k, bool(checked))
        sync = self._syncers.get(k)
        if sync is not None:
            sync(self._values[k])

    def _on_choice_clicked(self, k, choice):
        self._set_value(k, choice)
        sync = self._syncers.get(k)
        if sync is not None:
            sync(self._values[k])

    def _on_int_changed(self, k, value):
        self._set_value(k, int(value))

    def _set_value(self, k, value):
        self._values[k] = value
        mark = self._marks.get(k)
        if mark is not None:
            mark.setVisible(value != self._base[k])
        self._refresh_role_status(k[0])

    def _refresh_role_status(self, key):
        n = self._count_overrides(key)
        status = self._role_status.get(key)
        if status is not None:
            if n:
                status.setText(tr("board_rules_role_overridden", n=n))
                status.setStyleSheet(
                    "color: #2f5fc9; font-size: 11px; font-weight: bold;"
                    " background: transparent;"
                )
            else:
                status.setText(tr("board_rules_role_default"))
                status.setStyleSheet(
                    "color: #909098; font-size: 11px; font-weight: bold;"
                    " background: transparent;"
                )
        reset = self._role_reset.get(key)
        if reset is not None:
            reset.setVisible(n > 0)

    def _reset_role(self, key):
        for ability in self._role_abilities.get(key, []):
            for pkey in ABILITY_PARAM_DEFAULTS[ability]:
                k = (key, ability, pkey)
                if k not in self._base:
                    continue
                self._values[k] = self._base[k]
                sync = self._syncers.get(k)
                if sync is not None:
                    sync(self._values[k])
                mark = self._marks.get(k)
                if mark is not None:
                    mark.setVisible(False)
        self._refresh_role_status(key)

    # ==================== 保存 ====================
    def _on_save(self):
        self._result = self._collect_result()
        self.accept()

    def get_result(self):
        """返回 (vote_rules, role_overrides)"""
        return self._result
