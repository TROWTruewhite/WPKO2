# -*- coding: utf-8 -*-
"""板子创建 / 编辑浮窗：名称、描述、标签、角色配置（完整角色 dict + 数量）"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QLabel, QLineEdit, QTextEdit, QPushButton,
    QVBoxLayout, QHBoxLayout, QGridLayout, QScrollArea,
    QFrame, QDialog,
)
from PySide6.QtGui import QColor

import copy

from common.character_utils import snapshot_character, same_character
from ..constants import (
    SCROLL_STYLE, BOARD_TAG_DEFS, BOARD_TAG_COLORS,
    BTN_PRIMARY_QSS, BTN_SECONDARY_QSS, LINE_EDIT_QSS, TEXT_EDIT_QSS,
)
from common.i18n import tr, board_tag_name
from .modal_overlay import _ModalOverlay
from .number_stepper import NumberStepper
from .role_picker import RolePickerDialog
from .star_rating import StarRatingWidget
from .board_rules_dialog import (
    BoardRulesDialog, describe_board_rules, normalize_vote_rules,
)
from core.rules import RULE_DEFAULTS

class BoardEditorDialog(_ModalOverlay):
    """板子创建 / 编辑浮窗"""

    def __init__(self, parent, font_family, board=None, is_new=True,
                 characters=None):
        self._font_family = font_family
        self._is_new = is_new
        self._board = dict(board) if board else {}
        # 角色 dict 列表（来自 CHA）
        self._characters = [snapshot_character(c)
                            for c in (characters or [])]
        self._available_roles = self._collect_available_roles()
        # (row_widget, role_dict, NumberStepper)
        self._role_rows = []
        self._selected_tags = set(self._board.get("tags", []))
        try:
            self._stars = int(self._board.get("stars", 0) or 0)
        except (TypeError, ValueError):
            self._stars = 0
        # 板子级规则与角色特性覆盖
        raw_rules = self._board.get("rules")
        self._rules_raw = (copy.deepcopy(raw_rules)
                           if isinstance(raw_rules, dict) else {})
        self._vote = normalize_vote_rules(self._rules_raw)
        raw_overrides = self._board.get("role_overrides")
        self._role_overrides = (copy.deepcopy(raw_overrides)
                                if isinstance(raw_overrides, dict) else {})
        self._result = None
        super().__init__(parent, card_width=620)
        self._build_card_content()

    # ==================== 数据 ====================
    def _collect_available_roles(self):
        """
        返回 [role_dict, ...]
        来源：CHA 全部角色 + 板子里已有但 CHA 已删的旧引用
        """
        seen = []
        for c in self._characters:
            if not any(same_character(c, s) for s in seen):
                seen.append(c)
        for r in self._board.get("roles", []):
            role = r.get("role") if isinstance(r, dict) else None
            if isinstance(role, dict) and role:
                role = snapshot_character(role)
                if not any(same_character(role, s) for s in seen):
                    seen.append(role)
        return seen

    # ==================== 界面 ====================
    def _build_card_content(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(28, 20, 28, 20)
        lay.setSpacing(10)

        title_text = (tr("board_editor_title_new") if self._is_new
                      else tr("board_editor_title_edit"))
        title = QLabel(title_text)
        title.setStyleSheet(
            "font-size: 20px; font-weight: bold; color: #1a1d24;"
            " background: transparent;"
        )
        lay.addWidget(title)

        # 星级
        stars_row = QHBoxLayout()
        stars_row.setSpacing(10)
        stars_row.addWidget(self._make_label(tr("board_editor_stars_label")))
        self._star_widget = StarRatingWidget(self._stars, max_stars=5)
        self._star_widget.valueChanged.connect(self._on_stars_changed)
        stars_row.addWidget(self._star_widget)
        hint = QLabel(tr("board_editor_stars_hint"))
        hint.setStyleSheet(
            "color: #b0b3ba; font-size: 11px; background: transparent;"
        )
        stars_row.addWidget(hint)
        stars_row.addStretch(1)
        lay.addLayout(stars_row)

        lay.addWidget(self._make_label(tr("board_editor_name_label")))
        self._name_edit = QLineEdit()
        self._name_edit.setText(self._board.get("name", ""))
        self._name_edit.setPlaceholderText(
            tr("board_editor_name_placeholder"))
        self._style_input(self._name_edit)
        lay.addWidget(self._name_edit)

        lay.addWidget(self._make_label(tr("board_editor_desc_label")))
        self._desc_edit = QTextEdit()
        self._desc_edit.setPlainText(self._board.get("desc", ""))
        self._desc_edit.setPlaceholderText(
            tr("board_editor_desc_placeholder"))
        self._desc_edit.setFixedHeight(68)
        self._desc_edit.setStyleSheet(TEXT_EDIT_QSS)
        lay.addWidget(self._desc_edit)

        lay.addWidget(self._make_label(tr("board_tags_label")))
        tags_grid = QGridLayout()
        tags_grid.setSpacing(8)
        self._tag_buttons = {}
        for i, tag in enumerate(BOARD_TAG_DEFS):
            tid = tag["id"]
            btn = self._make_board_tag_button(tid)
            self._tag_buttons[tid] = btn
            tags_grid.addWidget(btn, i // 3, i % 3)
        lay.addLayout(tags_grid)

        lay.addWidget(self._make_label(tr("board_editor_roles_label")))

        self._roles_scroll = QScrollArea()
        self._roles_scroll.setWidgetResizable(True)
        self._roles_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._roles_scroll.setFrameShape(QFrame.NoFrame)
        self._roles_scroll.setStyleSheet(SCROLL_STYLE)
        self._roles_scroll.setFixedHeight(128)

        self._roles_container = QWidget()
        self._roles_container.setStyleSheet("background: transparent;")
        self._roles_layout = QVBoxLayout(self._roles_container)
        self._roles_layout.setContentsMargins(0, 0, 0, 0)
        self._roles_layout.setSpacing(6)
        self._roles_layout.addStretch(1)
        self._roles_scroll.setWidget(self._roles_container)
        lay.addWidget(self._roles_scroll)

        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(10)
        self._add_role_btn = QPushButton()
        self._add_role_btn.setCursor(Qt.PointingHandCursor)
        self._add_role_btn.setFixedHeight(34)
        self._add_role_btn.setStyleSheet("""
            QPushButton {
                background: rgba(0, 0, 0, 5);
                border: 1px dashed rgba(0, 0, 0, 45);
                border-radius: 8px;
                color: #1a1d24;
                font-size: 13px;
                padding: 0 14px;
            }
            QPushButton:hover {
                background: #eef3fd;
                border-color: #5b8def;
                color: #2f5fc9;
            }
            QPushButton:disabled {
                color: #b0b3ba;
                background: rgba(0, 0, 0, 4);
                border-color: rgba(0, 0, 0, 20);
            }
        """)
        self._add_role_btn.clicked.connect(self._show_role_picker)
        bottom_row.addWidget(self._add_role_btn)

        self._total_label = QLabel()
        self._total_label.setStyleSheet(
            "color: #6a6d74; font-size: 13px; background: transparent;"
        )
        bottom_row.addWidget(self._total_label)
        bottom_row.addStretch(1)
        lay.addLayout(bottom_row)

        rules_row = QHBoxLayout()
        rules_row.setSpacing(10)
        self._rules_summary = QLabel()
        self._rules_summary.setMinimumWidth(0)
        self._rules_summary.setStyleSheet(
            "color: #6a6d74; font-size: 12px; background: transparent;"
        )
        rules_row.addWidget(self._rules_summary, 1)

        self._rules_btn = QPushButton(tr("board_editor_rules_btn"))
        self._rules_btn.setCursor(Qt.PointingHandCursor)
        self._rules_btn.setFixedHeight(34)
        self._rules_btn.setAutoDefault(False)
        self._rules_btn.setStyleSheet("""
            QPushButton {
                background: rgba(0, 0, 0, 5);
                border: 1px solid rgba(0, 0, 0, 45);
                border-radius: 8px;
                color: #1a1d24;
                font-size: 13px;
                padding: 0 14px;
            }
            QPushButton:hover {
                background: #eef3fd;
                border-color: #5b8def;
                color: #2f5fc9;
            }
        """)
        self._rules_btn.clicked.connect(self._open_rules_dialog)
        rules_row.addWidget(self._rules_btn)
        lay.addLayout(rules_row)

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

        # 填充已有角色
        for r in self._board.get("roles", []):
            if not isinstance(r, dict):
                continue
            role = r.get("role")
            if not isinstance(role, dict) or not role:
                continue
            self._add_role_row(snapshot_character(role),
                               r.get("count", 1))
        self._update_total()
        self._update_add_btn_state()
        self._update_rules_summary()

    def _on_stars_changed(self, v):
        self._stars = v

    # ==================== 规则与角色特性 ====================
    def _current_rules(self):
        """把当前投票规则合并回板子 rules（保留 win 等其他字段）"""
        merged = copy.deepcopy(self._rules_raw)
        vote = normalize_vote_rules({"vote": self._vote})
        if vote != RULE_DEFAULTS["vote"] or "vote" in merged:
            merged["vote"] = vote
        return merged

    def _update_rules_summary(self):
        text = describe_board_rules({
            "rules": self._current_rules(),
            "role_overrides": self._role_overrides,
        })
        if not text:
            text = tr("board_editor_rules_default")
        self._rules_summary.setText(text)
        self._rules_summary.setToolTip(text)

    def _open_rules_dialog(self):
        board = {
            "roles": [
                {"role": snapshot_character(role), "count": spin.value()}
                for _, role, spin in self._role_rows
            ],
            "rules": self._current_rules(),
            "role_overrides": self._role_overrides,
        }
        dialog = BoardRulesDialog(self, self._font_family, board=board)
        if dialog.exec() != QDialog.Accepted:
            return
        result = dialog.get_result()
        if result is None:
            return
        vote, overrides, sheriff = result
        self._vote = normalize_vote_rules({"vote": vote})
        self._role_overrides = overrides
        if isinstance(sheriff, dict):
            self._rules_raw["sheriff"] = sheriff
        elif isinstance(sheriff, bool):
            self._rules_raw["sheriff"] = {"enabled": sheriff}
        self._update_rules_summary()

    # ==================== 小控件 ====================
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

    def _make_board_tag_button(self, tag_id):
        color = QColor(BOARD_TAG_COLORS.get(tag_id, "#999999"))
        r, g, b = color.red(), color.green(), color.blue()

        btn = QPushButton(board_tag_name(tag_id))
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

    def _on_tag_toggled(self, tag_id, checked):
        if checked:
            self._selected_tags.add(tag_id)
        else:
            self._selected_tags.discard(tag_id)

    # ==================== 角色行 ====================
    def _show_role_picker(self):
        used = [role for _, role, _ in self._role_rows]
        candidates = [
            r for r in self._available_roles
            if not any(same_character(r, u) for u in used)
        ]
        if not candidates:
            return

        picker = RolePickerDialog(self, self._font_family, candidates)
        if picker.exec() != QDialog.Accepted:
            return
        role = picker.get_role()
        if not role:
            return
        self._add_role_row(snapshot_character(role), 1)

    def _add_role_row(self, role, count=1):
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        row_lay = QHBoxLayout(row)
        row_lay.setContentsMargins(0, 0, 0, 0)
        row_lay.setSpacing(6)

        name_label = QLabel(role.get("name") or "?")
        name_label.setFixedHeight(34)
        name_label.setStyleSheet("""
            QLabel {
                background: #f5f6f8;
                border: 1px solid rgba(0, 0, 0, 10);
                border-radius: 8px;
                padding: 0 10px;
                font-size: 13px;
                color: #1a1d24;
            }
        """)
        name_label.setToolTip(
            f"{role.get('name', '')}\n{role.get('camp', '')}\n"
            f"{role.get('desc', '')[:60]}…"
        )

        spin = NumberStepper(
            self._font_family, value=int(count), minimum=1, maximum=99,
        )
        spin.valueChanged.connect(self._update_total)

        del_btn = QPushButton("×")
        del_btn.setFixedSize(34, 34)
        del_btn.setCursor(Qt.PointingHandCursor)
        del_btn.setStyleSheet("""
            QPushButton {
                background: rgba(0, 0, 0, 6);
                border: none;
                border-radius: 8px;
                color: #5a5d64;
                font-size: 16px;
                font-weight: bold;
            }
            QPushButton:hover {
                background: rgba(209, 59, 63, 22);
                color: #d13b3f;
            }
        """)
        del_btn.clicked.connect(
            lambda checked=False, r=row: self._remove_role_row(r)
        )

        row_lay.addWidget(name_label, 1)
        row_lay.addWidget(spin)
        row_lay.addWidget(del_btn)

        idx = self._roles_layout.count() - 1
        self._roles_layout.insertWidget(idx, row)
        self._role_rows.append((row, role, spin))

        self._update_total()
        self._update_add_btn_state()

    def _remove_role_row(self, row):
        for i, (r, _, _) in enumerate(self._role_rows):
            if r is row:
                self._roles_layout.removeWidget(r)
                r.deleteLater()
                del self._role_rows[i]
                break
        self._update_total()
        self._update_add_btn_state()

    def _update_total(self):
        total = sum(spin.value() for _, _, spin in self._role_rows)
        self._total_label.setText(tr("board_editor_total", n=total))

    def _update_add_btn_state(self):
        used = [role for _, role, _ in self._role_rows]
        has_left = any(
            not any(same_character(r, u) for u in used)
            for r in self._available_roles
        )
        self._add_role_btn.setEnabled(has_left)
        if has_left:
            self._add_role_btn.setText(tr("board_editor_add_role"))
        else:
            self._add_role_btn.setText(tr("board_editor_no_character"))

    # ==================== 保存 ====================
    def _on_save(self):
        name = self._name_edit.text().strip()
        if not name:
            self._name_edit.setFocus()
            return

        roles = []
        for _, role, spin in self._role_rows:
            cnt = spin.value()
            if cnt <= 0:
                continue
            roles.append({
                "role": snapshot_character(role),
                "count": cnt,
            })

        self._result = {
            "name": name,
            "desc": self._desc_edit.toPlainText().strip(),
            "stars": self._stars,
            "tags": [t["id"] for t in BOARD_TAG_DEFS
                     if t["id"] in self._selected_tags],
            "roles": roles,
        }
        # 保留模组自带字段（id / meta），编辑保存时不丢失
        for key in ("id", "meta"):
            if key in self._board:
                self._result[key] = copy.deepcopy(self._board[key])
        rules = self._current_rules()
        if rules:
            self._result["rules"] = rules
        if self._role_overrides:
            self._result["role_overrides"] = copy.deepcopy(
                self._role_overrides)
        self.accept()

    def get_board(self):
        return self._result

    def showEvent(self, event):
        super().showEvent(event)
        self._name_edit.setFocus()