# -*- coding: utf-8 -*-
"""
角色创建 / 编辑浮窗

左侧：名称 / 阵营 / 描述 / 标签
右侧：角色特性默认调整（写入角色 params，新建板子未单独覆盖时生效）

依赖：
    ..constants  → TAG_DEFS, TAG_COLORS, SCROLL_STYLE
    ..i18n       → tr, tag_name
    .modal_overlay → _ModalOverlay
    .number_stepper → NumberStepper
    core.roles / core.schema → 技能与参数定义
"""

import copy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QLabel, QLineEdit, QTextEdit, QPushButton, QFrame, QScrollArea,
    QVBoxLayout, QHBoxLayout, QGridLayout, QWidget,
)
from PySide6.QtGui import QColor

from ..constants import (
    TAG_DEFS, TAG_COLORS, SCROLL_STYLE,
    BTN_PRIMARY_QSS, BTN_SECONDARY_QSS, LINE_EDIT_QSS, TEXT_EDIT_QSS,
)
from .. import theme
from common.i18n import tr, tag_name
from core.roles import (
    ABILITY_WOLF_CHAT, infer_abilities, merge_params,
)
from core.schema import ABILITY_PARAM_DEFAULTS, ABILITY_PARAM_CHOICES
from .modal_overlay import _ModalOverlay
from .number_stepper import NumberStepper


class CharacterEditorDialog(_ModalOverlay):
    """居中卡片式角色创建 / 编辑浮窗"""

    def __init__(self, parent, font_family, character=None, is_new=True):
        self._font_family = font_family
        self._is_new = is_new
        self._character = dict(character) if character else {}
        self._selected_tags = set(self._character.get("tags", []))
        self._result = None
        self._sync_param_widget = {}

        # 角色特性默认值（schema 默认 ← 角色已有 params）
        self._param_values = {}
        for ability, base in ABILITY_PARAM_DEFAULTS.items():
            if ability == ABILITY_WOLF_CHAT:
                continue
            merged = merge_params(self._preview_character(), ability)
            for pkey, default in base.items():
                value = merged.get(pkey, default)
                if isinstance(default, bool):
                    value = bool(value)
                elif isinstance(default, int):
                    try:
                        value = int(value)
                    except (TypeError, ValueError):
                        value = default
                elif isinstance(default, str):
                    value = str(value)
                self._param_values[(ability, pkey)] = value

        super().__init__(parent, card_width=820)
        self._build_card_content()

    # ==================== 数据 ====================
    def _preview_character(self):
        tags = [t["id"] for t in TAG_DEFS
                if t["id"] in self._selected_tags]
        preview = dict(self._character)
        preview["tags"] = tags
        return preview

    def _active_abilities(self):
        abilities = infer_abilities(self._preview_character())
        return [a for a in ABILITY_PARAM_DEFAULTS
                if a in abilities and a != ABILITY_WOLF_CHAT]

    @staticmethod
    def _ability_name(ability):
        key = f"runner_ability_{ability}"
        text = tr(key)
        return text if text != key else ability

    # ==================== 界面 ====================
    def _build_card_content(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(28, 22, 28, 22)
        lay.setSpacing(12)

        # 标题
        title_text = (tr("editor_title_new") if self._is_new
                      else tr("editor_title_edit"))
        title = QLabel(title_text)
        title.setStyleSheet(
            "font-size: 20px; font-weight: bold; color: #1a1d24;"
            " background: transparent;"
        )
        lay.addWidget(title)

        body = QHBoxLayout()
        body.setSpacing(20)

        # ---------- 左列：基础信息 ----------
        left_wrap = QWidget()
        left_wrap.setFixedWidth(310)
        left_wrap.setStyleSheet("background: transparent;")
        left = QVBoxLayout(left_wrap)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(8)

        # 名称
        left.addWidget(self._make_label(tr("editor_name_label")))
        self._name_edit = QLineEdit()
        self._name_edit.setText(self._character.get("name", ""))
        self._name_edit.setPlaceholderText(tr("editor_name_placeholder"))
        self._style_input(self._name_edit)
        self._name_edit.textChanged.connect(self._clear_name_error)
        left.addWidget(self._name_edit)
        self._name_error = QLabel(tr("editor_name_required"))
        self._name_error.setStyleSheet(
            "color: #d13b3f; font-size: 12px; background: transparent;"
        )
        self._name_error.setVisible(False)
        left.addWidget(self._name_error)

        # 阵营
        left.addWidget(self._make_label(tr("editor_camp_label")))
        self._camp_edit = QLineEdit()
        self._camp_edit.setText(self._character.get("camp", ""))
        self._camp_edit.setPlaceholderText(tr("editor_camp_placeholder"))
        self._style_input(self._camp_edit)
        left.addWidget(self._camp_edit)

        # 描述
        left.addWidget(self._make_label(tr("editor_desc_label")))
        self._desc_edit = QTextEdit()
        self._desc_edit.setPlainText(self._character.get("desc", ""))
        self._desc_edit.setPlaceholderText(tr("editor_desc_placeholder"))
        self._desc_edit.setFixedHeight(110)
        self._desc_edit.setStyleSheet(TEXT_EDIT_QSS)
        left.addWidget(self._desc_edit)

        # 标签网格
        left.addWidget(self._make_label(tr("editor_tags_label")))
        tags_grid = QGridLayout()
        tags_grid.setSpacing(8)
        self._tag_buttons = {}
        for i, tag in enumerate(TAG_DEFS):
            tid = tag["id"]
            btn = self._make_tag_button(tid)
            self._tag_buttons[tid] = btn
            tags_grid.addWidget(btn, i // 4, i % 4)
        left.addLayout(tags_grid)
        left.addStretch(1)

        body.addWidget(left_wrap)

        divider = QFrame()
        divider.setFixedWidth(1)
        divider.setStyleSheet("background: rgba(0, 0, 0, 18); border: none;")
        body.addWidget(divider)

        # ---------- 右列：角色特性 ----------
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(8)

        traits_head = QHBoxLayout()
        traits_head.setSpacing(8)
        traits_title = QLabel(tr("editor_traits_label"))
        traits_title.setStyleSheet(
            "font-size: 12px; color: #6a6d74; font-weight: 600;"
            " background: transparent;"
        )
        traits_head.addWidget(traits_title)
        traits_head.addStretch(1)
        self._traits_reset = QPushButton(tr("editor_traits_reset"))
        self._traits_reset.setCursor(Qt.PointingHandCursor)
        self._traits_reset.setFixedHeight(26)
        self._traits_reset.setAutoDefault(False)
        self._traits_reset.setStyleSheet("""
            QPushButton {
                background: rgba(0, 0, 0, 5);
                border: 1px solid rgba(0, 0, 0, 18);
                border-radius: 13px;
                color: #5a5d64;
                font-size: 11px;
                padding: 0 10px;
            }
            QPushButton:hover {
                background: #eef3fd;
                border-color: #5b8def;
                color: #2f5fc9;
            }
            QPushButton:disabled {
                color: #c0c3c9;
                background: rgba(0, 0, 0, 3);
                border-color: rgba(0, 0, 0, 10);
            }
        """)
        self._traits_reset.clicked.connect(self._reset_traits)
        traits_head.addWidget(self._traits_reset)
        right.addLayout(traits_head)

        traits_hint = QLabel(tr("editor_traits_hint"))
        traits_hint.setWordWrap(True)
        traits_hint.setStyleSheet(
            "color: #909098; font-size: 11px; background: transparent;"
        )
        right.addWidget(traits_hint)

        self._traits_scroll = QScrollArea()
        self._traits_scroll.setWidgetResizable(True)
        self._traits_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._traits_scroll.setFrameShape(QFrame.NoFrame)
        self._traits_scroll.setStyleSheet(SCROLL_STYLE)
        self._traits_scroll.setFixedHeight(330)

        self._traits_container = QWidget()
        self._traits_container.setStyleSheet("background: transparent;")
        self._traits_lay = QVBoxLayout(self._traits_container)
        self._traits_lay.setContentsMargins(0, 0, 6, 0)
        self._traits_lay.setSpacing(8)
        self._traits_scroll.setWidget(self._traits_container)
        right.addWidget(self._traits_scroll, 1)

        body.addLayout(right, 1)
        lay.addLayout(body)

        # 底部按钮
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

        self._rebuild_traits()

    # ==================== 小组件 ====================
    def _make_label(self, text):
        l = QLabel(text)
        l.setStyleSheet(
            "font-size: 12px; color: #6a6d74; font-weight: 600;"
            " background: transparent;"
        )
        return l

    def _style_input(self, w):
        w.setFixedHeight(40)
        w.setStyleSheet(LINE_EDIT_QSS)

    def _make_tag_button(self, tag_id):
        color = QColor(TAG_COLORS.get(tag_id, "#999999"))
        r, g, b = color.red(), color.green(), color.blue()

        btn = QPushButton(tag_name(tag_id))
        btn.setCheckable(True)
        btn.setChecked(tag_id in self._selected_tags)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFixedHeight(32)
        btn.setStyleSheet(f"""
            QPushButton {{
                background: #ffffff;
                border: 1px solid {color.name()};
                border-radius: 16px;
                color: {color.name()};
                font-size: 12px;
                font-weight: bold;
                padding: 0 12px;
            }}
            QPushButton:hover {{
                background: rgba({r}, {g}, {b}, 24);
            }}
            QPushButton:checked {{
                background: {color.name()};
                border-color: {color.name()};
                color: #ffffff;
            }}
        """)
        btn.toggled.connect(
            lambda checked, t=tag_id: self._on_tag_toggled(t, checked)
        )
        return btn

    def _make_chip(self, text):
        btn = QPushButton(text)
        btn.setCheckable(True)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFixedHeight(28)
        btn.setStyleSheet(theme.CHIP_QSS)
        return btn

    # ==================== 角色特性 ====================
    def _rebuild_traits(self):
        self._sync_param_widget = {}
        while self._traits_lay.count():
            item = self._traits_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        abilities = self._active_abilities()
        if not abilities:
            empty = QLabel(tr("editor_traits_empty"))
            empty.setWordWrap(True)
            empty.setStyleSheet(
                "color: #909098; font-size: 12px; background: transparent;"
            )
            self._traits_lay.addWidget(empty)
            self._traits_lay.addStretch(1)
            self._refresh_reset_state()
            return

        for ability in abilities:
            title = QLabel(self._ability_name(ability))
            title.setStyleSheet(
                "color: #1a1d24; font-size: 12px; font-weight: bold;"
                " background: transparent; padding-top: 2px;"
            )
            self._traits_lay.addWidget(title)
            for pkey, default in ABILITY_PARAM_DEFAULTS[ability].items():
                self._traits_lay.addLayout(
                    self._build_param_row(ability, pkey, default))
        self._traits_lay.addStretch(1)
        self._refresh_reset_state()

    def _build_param_row(self, ability, pkey, default):
        k = (ability, pkey)
        row = QHBoxLayout()
        row.setSpacing(8)

        label = QLabel(tr(f"param_{ability}_{pkey}"))
        label.setStyleSheet(
            "color: #5a5d64; font-size: 12px; background: transparent;"
        )
        row.addWidget(label)
        row.addStretch(1)

        value = self._param_values.get(k, default)
        choices = ABILITY_PARAM_CHOICES.get((ability, pkey))
        if isinstance(default, bool):
            btn = self._make_chip(
                tr("board_rules_on") if value else tr("board_rules_off"))
            btn.setChecked(bool(value))
            btn.clicked.connect(
                lambda checked, kk=k: self._set_param(kk, bool(checked))
            )
            row.addWidget(btn)
            self._sync_param_widget[k] = ("bool", btn)
        elif choices:
            box = QWidget()
            box.setStyleSheet("background: transparent;")
            box_lay = QHBoxLayout(box)
            box_lay.setContentsMargins(0, 0, 0, 0)
            box_lay.setSpacing(6)
            btns = {}
            for choice in choices:
                text = tr(f"param_{ability}_{pkey}_{choice}")
                btn = self._make_chip(text)
                btn.setChecked(choice == value)
                btn.clicked.connect(
                    lambda checked=False, kk=k, c=choice:
                    self._set_param(kk, c)
                )
                btns[choice] = btn
                box_lay.addWidget(btn)
            row.addWidget(box)
            self._sync_param_widget[k] = ("choice", btns)
        else:
            try:
                ivalue = int(value)
            except (TypeError, ValueError):
                ivalue = int(default)
            stepper = NumberStepper(
                self._font_family, value=ivalue, minimum=0, maximum=99)
            stepper.valueChanged.connect(
                lambda v, kk=k: self._set_param(kk, int(v))
            )
            row.addWidget(stepper)
            self._sync_param_widget[k] = ("int", stepper)
        return row

    def _set_param(self, k, value):
        self._param_values[k] = value
        widgets = self._sync_param_widget
        kind_widget = widgets.get(k)
        if kind_widget is not None:
            kind, widget = kind_widget
            if kind == "bool":
                widget.setText(tr("board_rules_on") if value
                               else tr("board_rules_off"))
            elif kind == "choice":
                for choice, btn in widget.items():
                    btn.setChecked(choice == value)
            elif kind == "int":
                widget.setValue(int(value))
        self._refresh_reset_state()

    def _refresh_reset_state(self):
        btn = getattr(self, "_traits_reset", None)
        if btn is None:
            return
        changed = False
        for ability in self._active_abilities():
            for pkey, default in ABILITY_PARAM_DEFAULTS[ability].items():
                if self._param_values.get((ability, pkey), default) != default:
                    changed = True
                    break
            if changed:
                break
        btn.setEnabled(changed)

    def _reset_traits(self):
        for ability in self._active_abilities():
            for pkey, default in ABILITY_PARAM_DEFAULTS[ability].items():
                self._param_values[(ability, pkey)] = default
                k = (ability, pkey)
                kind_widget = self._sync_param_widget.get(k)
                if kind_widget is not None:
                    kind, widget = kind_widget
                    if kind == "bool":
                        widget.setChecked(bool(default))
                        widget.setText(tr("board_rules_on") if default
                                       else tr("board_rules_off"))
                    elif kind == "choice":
                        for choice, btn in widget.items():
                            btn.setChecked(choice == default)
                    elif kind == "int":
                        widget.setValue(int(default))
        self._refresh_reset_state()

    def _collect_params(self):
        """把当前特性值写回角色 params：只保存与 schema 默认不同的项"""
        params = copy.deepcopy(self._character.get("params") or {})
        if not isinstance(params, dict):
            params = {}
        for ability in self._active_abilities():
            base = ABILITY_PARAM_DEFAULTS[ability]
            table = params.get(ability)
            table = dict(table) if isinstance(table, dict) else {}
            if ability == "witch_heal":
                table.pop("can_self_heal", None)
            for pkey, default in base.items():
                value = self._param_values.get((ability, pkey), default)
                if value != default:
                    table[pkey] = value
                else:
                    table.pop(pkey, None)
            if table:
                params[ability] = table
            else:
                params.pop(ability, None)
        return params

    # ==================== 事件 ====================
    def _clear_name_error(self, *_):
        if self._name_error.isVisible():
            self._name_error.setVisible(False)
            self._name_edit.setProperty("error", False)
            self._name_edit.style().unpolish(self._name_edit)
            self._name_edit.style().polish(self._name_edit)

    def _on_tag_toggled(self, tag_id, checked):
        if checked:
            self._selected_tags.add(tag_id)
        else:
            self._selected_tags.discard(tag_id)
        if hasattr(self, "_traits_scroll"):
            self._rebuild_traits()

    def _on_save(self):
        name = self._name_edit.text().strip()
        if not name:
            self._name_error.setVisible(True)
            self._name_edit.setProperty("error", True)
            self._name_edit.style().unpolish(self._name_edit)
            self._name_edit.style().polish(self._name_edit)
            self._name_edit.setFocus()
            return

        # 保留编辑器不负责的字段（abilities / meta / 显式 id）
        result = dict(self._character)
        old_id = (result.get("id") or "").strip()
        old_name = (result.get("name") or "").strip().lower()
        if not old_id or old_id == old_name:
            # 没有显式 id → 交给 snapshot_character 按新名字重新派生
            result.pop("id", None)

        result.update({
            "name": name,
            "camp": self._camp_edit.text().strip()
                    or tr("new_character_camp"),
            "desc": self._desc_edit.toPlainText().strip()
                    or tr("new_character_desc"),
            "tags": [t["id"] for t in TAG_DEFS
                     if t["id"] in self._selected_tags],
            "params": self._collect_params(),
        })
        self._result = result
        self.accept()

    def get_character(self):
        return self._result

    def showEvent(self, event):
        super().showEvent(event)
        self._name_edit.setFocus()
