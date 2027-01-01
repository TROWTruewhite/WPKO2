# -*- coding: utf-8 -*-
"""登录会话：离线昵称登录、邮箱注册 / 登录、退出、恢复会话

本模块不依赖 Qt，可独立测试；界面层通过 ``account`` 包的导出调用。

会话规则：
    · 登录成功后把 account_id 写入 accounts.json 的 session 字段，
      下次启动调用 restore_session() 即恢复登录状态；退出登录时清除。
    · remember=False 时只保留内存会话，同时清除磁盘上的持久会话。
    · 邮箱登录连续失败 5 次会锁定 30 秒（仅内存计数，防暴力尝试）。
    · 保存的账号 7 天内可快捷切换，超过期限需重新验证密码。
"""

import threading
import time
import uuid
from datetime import datetime, timedelta

from common.logger import get_logger
from .errors import AccountError
from .models import Account, PROVIDER_EMAIL, PROVIDER_OFFLINE
from .security import (
    hash_password, is_valid_email, normalize_email, verify_password,
    PASSWORD_MAX_LEN, PASSWORD_MIN_LEN, NICKNAME_MAX_LEN,
)
from .store import AccountStore

log = get_logger(__name__)

# 对外暴露的默认仓库（单例）；测试时可构造独立 AccountStore
store = AccountStore()

_lock = threading.RLock()
_memory_session: dict | None = None  # remember=False 时的内存会话

# 邮箱登录失败限流
_MAX_FAILS = 5
_LOCK_SECONDS = 30.0
_fail_state: dict[str, list] = {}  # email -> [fail_count, locked_until]
_QUICK_SWITCH_DAYS = 7


# ==================== 工具 ====================
def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _new_id() -> str:
    return "acc_" + uuid.uuid4().hex[:16]


def _clean_nickname(nickname: str) -> str:
    """校验并返回规范昵称；不合法时抛 AccountError。"""
    text = (nickname or "").strip()
    if not text or any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise AccountError("nickname_invalid")
    if len(text) > NICKNAME_MAX_LEN:
        raise AccountError("nickname_too_long")
    return text


def _session_from_store() -> dict | None:
    if _memory_session is not None:
        return _memory_session
    return store.session()


def _activate(account: Account, remember: bool = True) -> Account:
    """登记会话（调用方需持有 _lock）。"""
    global _memory_session
    data = {"account_id": account.id, "since": _now_iso()}
    try:
        if remember:
            _memory_session = None
            store.set_session(data)
        else:
            _memory_session = data
            store.set_session(None)
    except OSError as e:
        log.error("保存登录会话失败: %s", e)
        raise AccountError("store_failed") from e
    return account


# ==================== 查询 ====================
def current_user() -> Account | None:
    """当前已登录账号；未登录或会话指向不存在的账号时返回 None。"""
    with _lock:
        sess = _session_from_store()
        if not sess:
            return None
        acc = store.get(sess.get("account_id", ""))
        if acc is None:
            log.warning("会话指向的账号不存在，已视为未登录")
            return None
        return acc


def is_logged_in() -> bool:
    return current_user() is not None


def account_count() -> int:
    return len(store.all())


def list_accounts() -> list[Account]:
    """Return local accounts with most recently used accounts first."""
    with _lock:
        accounts = store.all()
        return sorted(
            accounts,
            key=lambda account: _last_login_timestamp(account.last_login_at),
            reverse=True,
        )


def _last_login_timestamp(value: str) -> float:
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            parsed = parsed.astimezone()
        return parsed.timestamp()
    except (TypeError, ValueError, OverflowError):
        return 0.0


def _last_login_is_recent(account: Account) -> bool:
    timestamp = _last_login_timestamp(account.last_login_at)
    if timestamp <= 0:
        return False
    elapsed = datetime.now().astimezone().timestamp() - timestamp
    return 0 <= elapsed <= timedelta(days=_QUICK_SWITCH_DAYS).total_seconds()


def switch_account(account_id: str, password: str | None = None,
                   remember: bool = True) -> Account:
    """Switch to a saved account; require its password after seven idle days."""
    with _lock:
        account = store.get(account_id)
        if account is None:
            raise AccountError("account_not_found")

        if account.password_hash and not _last_login_is_recent(account):
            if password is None:
                raise AccountError("password_required")
            if not verify_password(password, account.password_hash):
                raise AccountError("invalid_credentials")

        account.last_login_at = _now_iso()
        try:
            store.update(account)
        except OSError as e:
            log.error("更新账号登录时间失败: %s", e)
            raise AccountError("store_failed") from e

        _activate(account, remember)
        log.info("快捷切换账号成功：%s（%s）", account.nickname, account.provider)
        return account


def restore_session() -> Account | None:
    """启动时恢复上次记住的登录状态；失效会话会被清理。"""
    global _memory_session
    with _lock:
        acc = current_user()
        if acc is None:
            try:
                store.set_session(None)
            except OSError as e:
                log.warning("清理失效会话失败: %s", e)
            return None
        if acc.password_hash and not _last_login_is_recent(acc):
            _memory_session = {}
            try:
                store.set_session(None)
            except OSError as e:
                log.warning("清理过期会话失败: %s", e)
            log.info("登录会话超过 7 天，启动时要求重新验证密码")
            return None
        acc.last_login_at = _now_iso()
        try:
            store.update(acc)
        except OSError as e:
            log.warning("更新恢复会话的登录时间失败: %s", e)
        log.info("已恢复登录：%s（%s）", acc.nickname, acc.provider)
        return acc


# ==================== 离线登录 ====================
def login_offline(nickname: str, password: str,
                  remember: bool = True) -> Account:
    """Create or sign in to a local nickname account using a password."""
    with _lock:
        name = _clean_nickname(nickname)
        _check_password_policy(password)
        uid = name.casefold()
        now = _now_iso()
        try:
            acc = store.by_provider(PROVIDER_OFFLINE, uid)
            if acc is None:
                acc = Account(
                    id=_new_id(),
                    provider=PROVIDER_OFFLINE,
                    provider_uid=uid,
                    nickname=name,
                    password_hash=hash_password(password),
                    created_at=now,
                    last_login_at=now,
                )
                store.add(acc)
                log.info("离线账号已创建：%s", name)
            else:
                if (acc.password_hash
                        and not verify_password(password, acc.password_hash)):
                    raise AccountError("invalid_credentials")
                if not acc.password_hash:
                    acc.password_hash = hash_password(password)
                acc.nickname = name
                acc.last_login_at = now
                store.update(acc)
        except OSError as e:
            log.error("保存离线账号失败: %s", e)
            raise AccountError("store_failed") from e
        _activate(acc, remember)
        log.info("离线登录成功：%s", name)
        return acc


# ==================== 邮箱 ====================
def _check_password_policy(password: str) -> None:
    if not isinstance(password, str) or len(password) < PASSWORD_MIN_LEN:
        raise AccountError("password_too_short")
    if len(password) > PASSWORD_MAX_LEN:
        raise AccountError("password_too_long")


def _throttle_check(email: str) -> None:
    state = _fail_state.get(email)
    if state and state[0] >= _MAX_FAILS:
        remain = state[1] - time.monotonic()
        if remain > 0:
            raise AccountError("too_many_attempts", f"{remain:.0f}")
        _fail_state.pop(email, None)


def _throttle_fail(email: str) -> None:
    state = _fail_state.setdefault(email, [0, 0.0])
    state[0] += 1
    if state[0] >= _MAX_FAILS:
        state[1] = time.monotonic() + _LOCK_SECONDS


def register_email(email: str, password: str, nickname: str = "",
                   remember: bool = True) -> Account:
    """邮箱注册：校验 → 查重 → scrypt 哈希 → 写入 accounts.json → 自动登录。"""
    with _lock:
        norm = normalize_email(email)
        if not is_valid_email(norm):
            raise AccountError("email_invalid")
        _check_password_policy(password)
        raw_nick = (nickname or "").strip() or norm.split("@", 1)[0]
        name = _clean_nickname(raw_nick[:NICKNAME_MAX_LEN])
        try:
            if store.by_email(norm) is not None:
                raise AccountError("email_taken")
        except OSError as e:
            log.error("查询账号失败: %s", e)
            raise AccountError("store_failed") from e
        now = _now_iso()
        acc = Account(
            id=_new_id(),
            provider=PROVIDER_EMAIL,
            provider_uid=norm,
            nickname=name,
            email=norm,
            password_hash=hash_password(password),
            created_at=now,
            last_login_at=now,
        )
        try:
            store.add(acc)
        except OSError as e:
            log.error("保存邮箱账号失败: %s", e)
            raise AccountError("store_failed") from e
        _activate(acc, remember)
        log.info("邮箱注册成功并已登录：%s", norm)
        return acc


def login_email(email: str, password: str, remember: bool = True) -> Account:
    """邮箱 + 密码登录。错误文案统一为「邮箱或密码错误」以免暴露注册情况。"""
    with _lock:
        norm = normalize_email(email)
        if not is_valid_email(norm):
            raise AccountError("email_invalid")
        if not password:
            raise AccountError("invalid_credentials")
        _throttle_check(norm)
        try:
            acc = store.by_email(norm)
        except OSError as e:
            log.error("查询账号失败: %s", e)
            raise AccountError("store_failed") from e
        if (
            acc is None
            or acc.provider != PROVIDER_EMAIL
            or not acc.password_hash
            or not verify_password(password, acc.password_hash)
        ):
            _throttle_fail(norm)
            log.info("邮箱登录失败：%s", norm)
            raise AccountError("invalid_credentials")
        _fail_state.pop(norm, None)
        acc.last_login_at = _now_iso()
        try:
            store.update(acc)
        except OSError as e:
            log.error("更新登录时间失败: %s", e)
            raise AccountError("store_failed") from e
        _activate(acc, remember)
        log.info("邮箱登录成功：%s", norm)
        return acc


# ==================== 第三方身份落库（发布接入用） ====================
def login_external(identity, remember: bool = True) -> Account:
    """把第三方渠道核验过的身份映射成本地账号并建立会话。

    identity 为 providers.base.ExternalIdentity；同 (provider, uid) 视为同一账号。
    """
    with _lock:
        provider = (getattr(identity, "provider", "") or "").strip()
        uid = (getattr(identity, "uid", "") or "").strip()
        if not provider or not uid or provider in (PROVIDER_OFFLINE, PROVIDER_EMAIL):
            raise AccountError("oauth_failed", "第三方身份不完整")
        nickname = _clean_nickname(
            (getattr(identity, "nickname", "") or uid)[:NICKNAME_MAX_LEN]
        )
        now = _now_iso()
        try:
            acc = store.by_provider(provider, uid)
            if acc is None:
                acc = Account(
                    id=_new_id(),
                    provider=provider,
                    provider_uid=uid,
                    nickname=nickname,
                    email="",
                    created_at=now,
                    last_login_at=now,
                )
                store.add(acc)
                log.info("第三方账号已创建：%s / %s", provider, nickname)
            else:
                acc.nickname = nickname
                acc.last_login_at = now
                store.update(acc)
        except OSError as e:
            log.error("保存第三方账号失败: %s", e)
            raise AccountError("store_failed") from e
        _activate(acc, remember)
        log.info("第三方登录成功：%s / %s", provider, uid)
        return acc


# ==================== 退出 ====================
def logout() -> None:
    """退出当前账号并清除记住的会话（幂等）。"""
    global _memory_session
    with _lock:
        acc = current_user()
        _memory_session = None
        try:
            if store.session() is not None:
                store.set_session(None)
        except OSError as e:
            log.warning("清除持久会话失败: %s", e)
        if acc is not None:
            log.info("已退出登录：%s", acc.nickname)


# ==================== 测试辅助 ====================
def use_store(custom_store: AccountStore) -> None:
    """替换默认仓库（仅供单元测试使用）。"""
    global store, _memory_session
    with _lock:
        store = custom_store
        _memory_session = None
        _fail_state.clear()
