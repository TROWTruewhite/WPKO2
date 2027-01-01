# -*- coding: utf-8 -*-
"""
账号相关的卡片式浮窗

- AccountMenuDialog    账户入口：未登录时选择登录方式（含 Steam / TapTap 占位），
                       已登录时提供切换账号 / 退出登录
- AccountSwitchDialog  选择本机已保存的账号
- OfflineLoginDialog   离线昵称 + 密码登录（新账号 / 旧版无密码账号会设置密码）
- EmailLoginDialog     邮箱 + 密码登录
- EmailRegisterDialog  邮箱注册（邮箱 / 昵称 / 密码 / 确认密码）
- AccountSwitchPasswordDialog  超过 7 天未登录的账号切换时验证密码

四个表单都继承 _AccountFormDialog（基于 _ModalOverlay），只在用户点击提交时
调用 account.session；失败时按错误码在卡片内显示红色提示，并把对应输入框
标红（QLineEdit[error="true"]）。成功后 self.account 为登录到的 Account。

依赖：
    account.session  → login_offline / login_email / register_email / switch_account
    account.errors   → AccountError
    account.providers → provider_catalog（第三方渠道占位入口）
    ..constants      → BTN_PRIMARY_QSS / BTN_SECONDARY_QSS / LINE_EDIT_QSS
    .modal_overlay   → _ModalOverlay
    .hover_tip       → attach_hover_tip
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
    QWidget,
)

from common.i18n import tr
from common.logger import get_logger
from account import session
from account.errors import AccountError
from account.providers import provider_catalog
from account.security import (
    EMAIL_MAX_LEN, NICKNAME_MAX_LEN, PASSWORD_MAX_LEN,
)
from ..constants import BTN_PRIMARY_QSS, BTN_SECONDARY_QSS, LINE_EDIT_QSS
from .check_box import CheckBox
from .hover_tip import attach_hover_tip
from .modal_overlay import _ModalOverlay

log = get_logger(__name__)

_ERROR_QSS = "font-size: 12px; color: #d13b3f; background: transparent;"
_CAPTION_QSS = "font-size: 12px; color: #6a6d74; background: transparent;"

_DANGER_OUTLINE_QSS = """
QPushButton {
    background: rgba(209, 59, 63, 14);
    border: none;
    border-radius: 10px;
    color: #d13b3f;
    font-size: 13px;
    padding: 0 18px;
}
QPushButton:hover { background: rgba(209, 59, 63, 32); }
QPushButton:pressed { background: rgba(209, 59, 63, 58); }
"""

_PWD_TOGGLE_QSS = """
QPushButton {
    background: transparent;
    border: none;
    color: #6a6d74;
    font-size: 12px;
    padding: 0 4px;
}
QPushButton:hover { color: #1a1d24; }
QPushButton:pressed { color: #000000; }
"""

# 第三方渠道未开放时的占位按钮（置灰 + 虚线边框，文字自带「即将开放」）
_SOON_BTN_QSS = """
QPushButton {
    background: rgba(0, 0, 0, 4);
    border: 1px dashed rgba(0, 0, 0, 45);
    border-radius: 10px;
    color: #8a8d94;
    font-size: 13px;
    padding: 0 12px;
}
"""


def _format_last_login(account) -> str:
    if not account.last_login_at:
        return tr("account_never_logged_in")
    return account.last_login_at.replace("T", " ")[:16]


class AccountMenuDialog(_ModalOverlay):
    """账号入口：选择登录方式，或管理当前本地会话。"""

    def __init__(self, parent=None, account=None, title_text=None,
                 hint_text=None):
        self.account = account
        self._title_text = title_text
        self._hint_text = hint_text
        self.action = None
        super().__init__(parent, card_width=420)
        self._build_card_content()

    def _build_card_content(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(28, 26, 28, 24)
        lay.setSpacing(10)

        title = QLabel(
            (self._title_text or tr("account_menu_title"))
            if self.account is None else tr("account_signed_in_title")
        )
        title.setStyleSheet(
            "font-size: 19px; font-weight: bold; color: #1a1d24;"
            " background: transparent;"
        )
        lay.addWidget(title)

        if self.account is None:
            hint = QLabel(self._hint_text or tr("account_menu_hint"))
            hint.setWordWrap(True)
            hint.setStyleSheet(
                "font-size: 13px; color: #6a6d74; background: transparent;"
            )
            lay.addWidget(hint)
            # 有本地保存的账号时，提供快捷入口（退出登录 / 会话过期后都能用）
            actions = []
            if session.account_count() > 0:
                actions.append((
                    "switch", "account_saved_accounts_action",
                    BTN_SECONDARY_QSS,
                ))
            actions.extend([
                ("email_login", "account_section_email_title",
                 BTN_PRIMARY_QSS),
                ("register", "account_email_register_title",
                 BTN_SECONDARY_QSS),
                ("offline", "account_section_offline_title",
                 BTN_SECONDARY_QSS),
            ])
        else:
            identity = QLabel(
                tr("account_signed_in_as", nickname=self.account.nickname)
            )
            identity.setWordWrap(True)
            identity.setStyleSheet(
                "font-size: 14px; color: #5a5d64; background: transparent;"
            )
            lay.addWidget(identity)
            provider = tr("account_provider_" + self.account.provider)
            meta = QLabel(tr(
                "account_signed_in_meta",
                provider=provider,
                time=_format_last_login(self.account),
            ))
            meta.setWordWrap(True)
            meta.setStyleSheet(
                "font-size: 12px; color: #909098; background: transparent;"
            )
            lay.addWidget(meta)
            actions = [
                ("switch", "account_switch_action", BTN_PRIMARY_QSS),
                ("logout", "account_logout_action", _DANGER_OUTLINE_QSS),
            ]

        lay.addSpacing(2)
        for action, label_key, style in actions:
            button = QPushButton(tr(label_key), self._card)
            button.setCursor(Qt.PointingHandCursor)
            button.setFixedHeight(42)
            button.setAutoDefault(False)
            button.setStyleSheet(style)
            button.clicked.connect(
                lambda checked=False, selected=action: self._choose(selected)
            )
            lay.addWidget(button)

        if self.account is None:
            self._build_provider_section(lay)

        cancel = QPushButton(tr("editor_cancel"), self._card)
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.setFixedHeight(40)
        cancel.setAutoDefault(False)
        cancel.setStyleSheet(BTN_SECONDARY_QSS)
        cancel.clicked.connect(self.reject)
        lay.addWidget(cancel)

    def _build_provider_section(self, lay):
        """第三方渠道入口：Steam / TapTap 等已预留接口。

        渠道目录由 account.providers.provider_catalog() 提供：
        · available=False → 置灰占位，文字标注「即将开放」
        · available=True  → 可点击，选择 "provider:<id>" 动作交给外层
        """
        try:
            entries = [
                info for info in provider_catalog()
                if info.get("kind") in ("openid2", "oauth2")
            ]
        except Exception:
            log.exception("读取第三方登录渠道目录失败")
            return
        if not entries:
            return

        sep = QWidget(self._card)
        sep.setFixedHeight(1)
        sep.setStyleSheet("background: rgba(0, 0, 0, 14);")
        lay.addSpacing(6)
        lay.addWidget(sep)
        lay.addSpacing(2)

        caption = QLabel(tr("account_provider_section"), self._card)
        caption.setStyleSheet(
            "font-size: 12px; color: #6a6d74; background: transparent;"
        )
        lay.addWidget(caption)

        row = QHBoxLayout()
        row.setSpacing(8)
        for info in entries:
            pid = info["id"]
            title_key = info.get("title_key") or ""
            name = tr(title_key) if title_key else pid
            available = bool(info.get("available"))
            if available:
                button = QPushButton(name, self._card)
                button.setCursor(Qt.PointingHandCursor)
                button.setAutoDefault(False)
                button.setStyleSheet(BTN_SECONDARY_QSS)
                button.clicked.connect(
                    lambda checked=False, provider_id=pid:
                    self._choose("provider:" + provider_id)
                )
            else:
                button = QPushButton(
                    f"{name} · {tr('account_provider_soon')}", self._card
                )
                button.setEnabled(False)
                button.setAutoDefault(False)
                button.setStyleSheet(_SOON_BTN_QSS)
                attach_hover_tip(button, tr("account_provider_soon"))
            button.setFixedHeight(40)
            row.addWidget(button, 1)
        lay.addLayout(row)

        hint = QLabel(tr("account_provider_hint"), self._card)
        hint.setWordWrap(True)
        hint.setStyleSheet(
            "font-size: 12px; color: #909098; background: transparent;"
        )
        lay.addWidget(hint)

    def _choose(self, action):
        self.action = action
        self.accept()


class AccountSwitchDialog(_ModalOverlay):
    """Choose one of the locally saved accounts to switch to."""

    def __init__(self, parent=None, accounts=()):
        current = session.current_user()
        self.accounts = [
            account for account in accounts
            if current is None or account.id != current.id
        ]
        self.account = None
        super().__init__(parent, card_width=460)
        self._build_card_content()

    def _build_card_content(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(28, 26, 28, 24)
        lay.setSpacing(10)

        title = QLabel(tr("account_switch_action"), self._card)
        title.setStyleSheet(
            "font-size: 19px; font-weight: bold; color: #1a1d24;"
            " background: transparent;"
        )
        lay.addWidget(title)

        hint = QLabel(tr("account_switch_hint"), self._card)
        hint.setWordWrap(True)
        hint.setStyleSheet(
            "font-size: 13px; color: #6a6d74; background: transparent;"
        )
        lay.addWidget(hint)

        for account in self.accounts:
            provider = tr("account_provider_" + account.provider)
            last_login = _format_last_login(account)
            button = QPushButton(
                f"{account.nickname}  ·  {provider}\n"
                f"{tr('account_last_login')}: {last_login}",
                self._card,
            )
            button.setCursor(Qt.PointingHandCursor)
            button.setMinimumHeight(54)
            button.setAutoDefault(False)
            button.setStyleSheet(BTN_SECONDARY_QSS)
            button.clicked.connect(
                lambda checked=False, selected=account: self._choose(selected)
            )
            lay.addWidget(button)

        if not self.accounts:
            empty = QLabel(tr("account_no_other_accounts"), self._card)
            empty.setStyleSheet(
                "font-size: 13px; color: #6a6d74; background: transparent;"
            )
            lay.addWidget(empty)

        cancel = QPushButton(tr("editor_cancel"), self._card)
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.setFixedHeight(40)
        cancel.setAutoDefault(False)
        cancel.setStyleSheet(BTN_SECONDARY_QSS)
        cancel.clicked.connect(self.reject)
        lay.addWidget(cancel)

    def _choose(self, account):
        self.account = account
        self.accept()


# ==================== 表单基类 ====================
class _AccountFormDialog(_ModalOverlay):
    """标题 + 说明 + 若干输入框 + 记住登录 + 错误提示 + 取消/提交"""

    TITLE_KEY = ""
    HINT_KEY = ""
    SUBMIT_KEY = ""
    CARD_WIDTH = 440

    def __init__(self, parent=None):
        self._title_text = tr(self.TITLE_KEY)
        hint_args = getattr(self, "_hint_args", {})
        self._hint_text = (
            tr(self.HINT_KEY, **hint_args) if self.HINT_KEY else ""
        )
        self._submit_text = tr(self.SUBMIT_KEY)
        self.account = None          # 成功后为 Account
        self.error_code = ""         # 最近一次失败的 AccountError.code
        self._edits: dict[str, QLineEdit] = {}
        self._pwd_toggles: dict[str, QPushButton] = {}
        self._remember_box = None
        super().__init__(parent, card_width=self.CARD_WIDTH)
        self._build_card_content()

    # ---------- 骨架 ----------
    def _build_card_content(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(10)

        title = QLabel(self._title_text)
        title.setStyleSheet(
            "font-size: 18px; font-weight: bold; color: #1a1d24;"
            " background: transparent;"
        )
        lay.addWidget(title)

        if self._hint_text:
            hint = QLabel(self._hint_text)
            hint.setWordWrap(True)
            hint.setStyleSheet(
                "font-size: 13px; color: #6a6d74; background: transparent;"
            )
            lay.addWidget(hint)

        lay.addSpacing(2)
        self._build_fields(lay)

        self._remember_box = CheckBox(tr("account_remember"), self._card)
        self._remember_box.setChecked(True)
        self._remember_box.setFixedHeight(22)
        lay.addWidget(self._remember_box)

        self._error_label = QLabel("", self._card)
        self._error_label.setWordWrap(True)
        self._error_label.setMinimumHeight(16)
        self._error_label.setStyleSheet(_ERROR_QSS)
        lay.addWidget(self._error_label)

        lay.addSpacing(2)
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
        btn_row.addWidget(cancel_btn)

        self._confirm_btn = QPushButton(self._submit_text)
        self._confirm_btn.setCursor(Qt.PointingHandCursor)
        self._confirm_btn.setFixedHeight(40)
        self._confirm_btn.setMinimumWidth(98)
        self._confirm_btn.setAutoDefault(False)
        self._confirm_btn.setStyleSheet(BTN_PRIMARY_QSS)
        self._confirm_btn.clicked.connect(self._on_confirm)
        btn_row.addWidget(self._confirm_btn)

        lay.addLayout(btn_row)
        self._sync_confirm()

    def _add_field(self, lay, key, label_key, placeholder_key, *,
                   password=False, max_length=254):
        """加一个「小标签 + 输入框」，返回 QLineEdit。"""
        box = QVBoxLayout()
        box.setSpacing(5)

        cap = QLabel(tr(label_key), self._card)
        cap.setStyleSheet(_CAPTION_QSS)
        box.addWidget(cap)

        edit = QLineEdit(self._card)
        edit.setFixedHeight(42)
        edit.setMaxLength(max_length)
        edit.setStyleSheet(LINE_EDIT_QSS)
        edit.setPlaceholderText(tr(placeholder_key))
        if password:
            edit.setEchoMode(QLineEdit.EchoMode.Password)
        edit.textEdited.connect(self._on_edited)
        edit.returnPressed.connect(self._on_confirm)

        if password:
            # 密码框右侧加「显示/隐藏」切换，方便核对输入
            row = QHBoxLayout()
            row.setSpacing(6)
            row.addWidget(edit, 1)
            toggle = QPushButton(tr("account_pwd_show"), self._card)
            toggle.setCursor(Qt.PointingHandCursor)
            toggle.setFixedSize(46, 42)
            toggle.setFocusPolicy(Qt.NoFocus)
            toggle.setAutoDefault(False)
            toggle.setStyleSheet(_PWD_TOGGLE_QSS)
            toggle.clicked.connect(
                lambda checked=False, target=edit, btn=toggle:
                self._toggle_password_visibility(target, btn)
            )
            row.addWidget(toggle)
            box.addLayout(row)
            self._pwd_toggles[key] = toggle
        else:
            box.addWidget(edit)

        lay.addLayout(box)
        self._edits[key] = edit
        return edit

    @staticmethod
    def _toggle_password_visibility(edit, button):
        if edit.echoMode() == QLineEdit.EchoMode.Password:
            edit.setEchoMode(QLineEdit.EchoMode.Normal)
            button.setText(tr("account_pwd_hide"))
        else:
            edit.setEchoMode(QLineEdit.EchoMode.Password)
            button.setText(tr("account_pwd_show"))
        edit.setFocus()
        edit.end(False)

    def showEvent(self, event):
        super().showEvent(event)
        first = next(iter(self._edits.values()), None)
        if first is not None:
            first.setFocus()

    # ---------- 子类实现 ----------
    def _build_fields(self, lay):
        raise NotImplementedError

    def _can_submit(self) -> bool:
        raise NotImplementedError

    def _fields_for(self, code: str) -> tuple:
        """错误码 → 需要标红的输入框 key。"""
        return ()

    def _submit(self):
        raise NotImplementedError

    # ---------- 错误态 ----------
    @staticmethod
    def _mark(edit: QLineEdit, on: bool):
        edit.setProperty("error", "true" if on else "false")
        style = edit.style()
        style.unpolish(edit)
        style.polish(edit)
        edit.update()

    def _clear_error(self):
        self.error_code = ""
        self._error_label.setText("")
        for edit in self._edits.values():
            self._mark(edit, False)

    def _show_error(self, code: str, fields=(), detail: str = ""):
        self.error_code = code
        if code == "too_many_attempts" and detail:
            text = tr("account_err_too_many_attempts_seconds",
                      seconds=detail)
        else:
            text = tr("account_err_" + code)
        self._error_label.setText(text)
        focus_edit = None
        for key, edit in self._edits.items():
            marked = key in fields
            self._mark(edit, marked)
            if marked and focus_edit is None:
                focus_edit = edit
        if focus_edit is not None:
            focus_edit.setFocus()
            focus_edit.selectAll()

    # ---------- 交互 ----------
    def _remember(self) -> bool:
        return bool(self._remember_box is not None
                    and self._remember_box.isChecked())

    def _on_edited(self, *_):
        if self.error_code:
            self._clear_error()
        self._sync_confirm()

    def _sync_confirm(self, *_):
        if hasattr(self, "_confirm_btn"):
            self._confirm_btn.setEnabled(bool(self._can_submit()))

    def _on_confirm(self):
        if not self._confirm_btn.isEnabled():
            return
        self._clear_error()
        try:
            self._submit()
        except AccountError as e:
            code = e.code or "unknown"
            detail = ""
            if code == "too_many_attempts":
                msg = str(e.message or "")
                detail = msg if msg.isdigit() else ""
            log.info("账号表单提交失败：%s", code)
            self._show_error(code, self._fields_for(code), detail)
        except Exception:
            log.exception("账号表单提交出现未预期异常")
            self._show_error("unknown")


# ==================== 离线登录 ====================
class OfflineLoginDialog(_AccountFormDialog):
    """Create or sign in to a local nickname account."""

    TITLE_KEY = "account_section_offline_title"
    HINT_KEY = "account_offline_dialog_hint"
    SUBMIT_KEY = "account_offline_action"

    def _build_fields(self, lay):
        self._add_field(
            lay, "nickname",
            "account_field_nickname", "account_field_nickname_ph",
            max_length=NICKNAME_MAX_LEN,
        )
        self._add_field(
            lay, "password",
            "account_field_password", "account_field_password_new_ph",
            password=True, max_length=PASSWORD_MAX_LEN,
        )

    def _can_submit(self):
        edits = self._edits
        return bool(edits["nickname"].text().strip()
                    and edits["password"].text())

    def _fields_for(self, code):
        if code == "invalid_credentials":
            return ("nickname", "password")
        if code in ("password_too_short", "password_too_long"):
            return ("password",)
        return ("nickname",)

    def _submit(self):
        self.account = session.login_offline(
            self._edits["nickname"].text(),
            self._edits["password"].text(),
            remember=self._remember(),
        )
        self.accept()


class AccountSwitchPasswordDialog(_AccountFormDialog):
    """Verify a saved account password after its quick-switch grace period."""

    TITLE_KEY = "account_switch_password_title"
    HINT_KEY = "account_switch_password_hint"
    SUBMIT_KEY = "account_switch_password_action"

    def __init__(self, parent, account):
        self._target_account = account
        self._hint_args = {"nickname": account.nickname}
        super().__init__(parent)

    def _build_fields(self, lay):
        self._add_field(
            lay, "password",
            "account_field_password", "account_field_password_ph",
            password=True, max_length=PASSWORD_MAX_LEN,
        )

    def _can_submit(self):
        return bool(self._edits["password"].text())

    def _fields_for(self, code):
        if code == "invalid_credentials":
            return ("password",)
        return ()

    def _submit(self):
        self.account = session.switch_account(
            self._target_account.id,
            self._edits["password"].text(),
            remember=self._remember(),
        )
        self.accept()


# ==================== 邮箱登录 ====================
class EmailLoginDialog(_AccountFormDialog):
    """邮箱 + 密码登录。"""

    TITLE_KEY = "account_section_email_title"
    HINT_KEY = "account_email_login_dialog_hint"
    SUBMIT_KEY = "account_email_login_action"

    def _build_fields(self, lay):
        self._add_field(
            lay, "email",
            "account_field_email", "account_field_email_ph",
            max_length=EMAIL_MAX_LEN,
        )
        self._add_field(
            lay, "password",
            "account_field_password", "account_field_password_ph",
            password=True, max_length=PASSWORD_MAX_LEN,
        )

    def _can_submit(self):
        edits = self._edits
        return bool(edits["email"].text().strip()
                    and edits["password"].text())

    def _fields_for(self, code):
        if code == "email_invalid":
            return ("email",)
        if code == "invalid_credentials":
            return ("email", "password")
        return ()

    def _submit(self):
        self.account = session.login_email(
            self._edits["email"].text(),
            self._edits["password"].text(),
            remember=self._remember(),
        )
        self.accept()


# ==================== 邮箱注册 ====================
class EmailRegisterDialog(_AccountFormDialog):
    """邮箱注册：注册成功后自动登录。"""

    TITLE_KEY = "account_email_register_title"
    HINT_KEY = "account_email_register_dialog_hint"
    SUBMIT_KEY = "account_register_action"
    CARD_WIDTH = 460

    def _build_fields(self, lay):
        self._add_field(
            lay, "email",
            "account_field_email", "account_field_email_ph",
            max_length=EMAIL_MAX_LEN,
        )
        self._add_field(
            lay, "nickname",
            "account_field_nickname_optional",
            "account_field_nickname_optional_ph",
            max_length=NICKNAME_MAX_LEN,
        )
        self._add_field(
            lay, "password",
            "account_field_password", "account_field_password_new_ph",
            password=True, max_length=PASSWORD_MAX_LEN,
        )
        self._add_field(
            lay, "confirm",
            "account_field_confirm", "account_field_confirm_ph",
            password=True, max_length=PASSWORD_MAX_LEN,
        )

    def _on_edited(self, *_):
        super()._on_edited(*_)
        self._refresh_confirm_mismatch()

    def _refresh_confirm_mismatch(self):
        """两次密码不一致时实时提示并标红确认框，无需等提交才报错"""
        password = self._edits["password"].text()
        confirm = self._edits["confirm"].text()
        if confirm and password != confirm:
            self.error_code = "password_mismatch"
            self._error_label.setText(tr("account_err_password_mismatch"))
            self._mark(self._edits["confirm"], True)

    def _can_submit(self):
        edits = self._edits
        password = edits["password"].text()
        return bool(
            edits["email"].text().strip()
            and password
            and edits["confirm"].text()
            and password == edits["confirm"].text()
        )

    def _fields_for(self, code):
        return {
            "email_invalid": ("email",),
            "email_taken": ("email",),
            "password_too_short": ("password",),
            "password_too_long": ("password",),
            "password_mismatch": ("password", "confirm"),
            "nickname_invalid": ("nickname",),
            "nickname_too_long": ("nickname",),
        }.get(code, ())

    def _submit(self):
        edits = self._edits
        password = edits["password"].text()
        if password != edits["confirm"].text():
            raise AccountError("password_mismatch")
        self.account = session.register_email(
            edits["email"].text(),
            password,
            edits["nickname"].text(),
            remember=self._remember(),
        )
        self.accept()
