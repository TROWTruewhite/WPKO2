# -*- coding: utf-8 -*-
"""账号数据本地持久化

默认写到项目根目录的 accounts.json：
    {
      "version": 1,
      "accounts": [ { ...Account... } ],
      "session": { "account_id": "...", "since": "ISO 时间" } | null
    }

写入采用「临时文件 + os.replace」原子替换，避免中途崩溃导致文件损坏；
文件损坏时会先备份为 accounts.json.corrupt 再按空数据处理。
"""

import json
import os
import threading
from typing import Any

from common.logger import get_logger
from .models import Account, PROVIDER_EMAIL

log = get_logger(__name__)

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_ACCOUNT_PATH = os.path.join(_BASE_DIR, "accounts.json")
SCHEMA_VERSION = 1


class AccountStore:
    """账号与会话状态的 JSON 仓库（进程内缓存 + 线程锁）。"""

    def __init__(self, path: str | os.PathLike | None = None):
        self._path = (
            os.fspath(path) if path is not None else DEFAULT_ACCOUNT_PATH
        )
        self._lock = threading.RLock()
        self._accounts: list[Account] = []
        self._session: dict[str, Any] | None = None
        self._loaded = False

    @property
    def path(self) -> str:
        return self._path

    # ==================== 读取 ====================
    def _ensure_loaded(self) -> None:
        if not self._loaded:
            self._load()

    def reload(self) -> None:
        with self._lock:
            self._load()

    def _load(self) -> None:
        accounts: list[Account] = []
        session: dict[str, Any] | None = None
        raw: Any = {}
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except FileNotFoundError:
            raw = {}
        except (json.JSONDecodeError, OSError) as e:
            log.error("读取 accounts.json 失败: %s", e)
            self._backup_broken_file()
            raw = {}

        if isinstance(raw, dict):
            items = raw.get("accounts")
            if isinstance(items, list):
                for item in items:
                    acc = Account.from_dict(item)
                    if acc is None:
                        log.warning("accounts.json 存在无效账号记录，已跳过")
                        continue
                    accounts.append(acc)
            sess = raw.get("session")
            if isinstance(sess, dict) and isinstance(
                sess.get("account_id"), str
            ):
                session = sess
        elif raw:
            log.warning("accounts.json 顶层不是对象，按空数据处理")

        self._accounts = accounts
        self._session = session
        self._loaded = True
        log.debug(
            "accounts.json 读取完成（%d 个账号，%s登录状态）",
            len(accounts),
            "有" if session else "无",
        )

    def _backup_broken_file(self) -> None:
        backup = self._path + ".corrupt"
        try:
            os.replace(self._path, backup)
            log.warning("已把损坏的 accounts.json 备份为 %s", backup)
        except OSError as e:
            log.warning("备份损坏的 accounts.json 失败: %s", e)

    # ==================== 写入 ====================
    def _persist(
        self,
        accounts: list[Account],
        session: dict[str, Any] | None,
    ) -> None:
        payload = {
            "version": SCHEMA_VERSION,
            "accounts": [a.to_dict() for a in accounts],
            "session": session,
        }
        tmp = self._path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self._path)
        except OSError:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
        log.debug(
            "accounts.json 已保存（%d 个账号，%s登录状态）",
            len(accounts),
            "有" if session else "无",
        )

    # ==================== 查询 ====================
    def all(self) -> list[Account]:
        with self._lock:
            self._ensure_loaded()
            return list(self._accounts)

    def get(self, account_id: str) -> Account | None:
        with self._lock:
            self._ensure_loaded()
            for acc in self._accounts:
                if acc.id == account_id:
                    return acc
            return None

    def by_email(self, email: str) -> Account | None:
        with self._lock:
            self._ensure_loaded()
            for acc in self._accounts:
                if acc.provider == PROVIDER_EMAIL and acc.email == email:
                    return acc
            return None

    def by_provider(self, provider: str, uid: str) -> Account | None:
        with self._lock:
            self._ensure_loaded()
            for acc in self._accounts:
                if acc.provider == provider and acc.provider_uid == uid:
                    return acc
            return None

    # ==================== 变更 ====================
    def add(self, account: Account) -> None:
        with self._lock:
            self._ensure_loaded()
            accounts = [*self._accounts, account]
            self._persist(accounts, self._session)
            self._accounts = accounts

    def update(self, account: Account) -> None:
        with self._lock:
            self._ensure_loaded()
            if not any(a.id == account.id for a in self._accounts):
                raise KeyError(f"账号不存在: {account.id}")
            accounts = [
                account if a.id == account.id else a
                for a in self._accounts
            ]
            self._persist(accounts, self._session)
            self._accounts = accounts

    # ==================== 会话状态 ====================
    def session(self) -> dict[str, Any] | None:
        with self._lock:
            self._ensure_loaded()
            return dict(self._session) if self._session else None

    def set_session(self, session: dict[str, Any] | None) -> None:
        with self._lock:
            self._ensure_loaded()
            saved = dict(session) if session else None
            self._persist(self._accounts, saved)
            self._session = saved
