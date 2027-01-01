# -*- coding: utf-8 -*-
"""登录渠道抽象基类

所有渠道（离线 / 邮箱 / Steam / TapTap / 以后新增的渠道）都实现 AuthProvider：
    id            渠道唯一标识，写入 Account.provider
    title_key     i18n key，界面按钮文案用 tr(title_key)
    kind          渠道类型："local" | "email" | "openid2" | "oauth2"
    order         界面排序（小在前）
    availability() -> (是否可用, 不可用时的错误码)
    login(**kwargs) -> Account
        · 离线 / 邮箱：同步完成，直接返回已登录账号
        · 第三方：需要浏览器参与，由各自的 build_authorize_url / complete_login
          分步完成，login() 抛出 ProviderUnavailable 提示使用分步接口

新增渠道只需：
    1. 在本目录新建 <渠道>.py，继承 AuthProvider
    2. 在 providers/__init__.py 注册
    3. 在两份语言表加入 title_key 对应文案
"""

import json
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from ..errors import AccountError, ProviderUnavailable

_ROOT_DIR = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
_CONFIG_PATH = os.path.join(_ROOT_DIR, "config.json")


def load_provider_config(provider_id: str) -> dict[str, Any]:
    """读取 config.json 里的 auth.providers.<id> 配置；缺失或损坏返回 {}。"""
    try:
        with open(_CONFIG_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    auth = raw.get("auth")
    if not isinstance(auth, dict):
        return {}
    providers = auth.get("providers")
    if not isinstance(providers, dict):
        return {}
    cfg = providers.get(provider_id)
    return cfg if isinstance(cfg, dict) else {}


@dataclass
class ExternalIdentity:
    """第三方渠道返回的已核验身份（尚未映射到本地 Account）。"""

    provider: str
    uid: str
    nickname: str
    email: str = ""
    avatar: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


class AuthProvider(ABC):
    """登录渠道基类"""

    id: str = ""
    title_key: str = ""
    kind: str = ""
    order: int = 0

    def availability(self) -> tuple[bool, str]:
        """返回 (是否可用, 不可用错误码)。默认可用。"""
        return True, ""

    @abstractmethod
    def login(self, **kwargs) -> Any:
        """执行登录；同步渠道返回 Account，第三方渠道抛 ProviderUnavailable。"""
        raise NotImplementedError

    def describe(self) -> dict[str, Any]:
        ok, code = self.availability()
        return {
            "id": self.id,
            "title_key": self.title_key,
            "kind": self.kind,
            "available": ok,
            "reason": code,
        }


def _ensure_available(provider: AuthProvider) -> None:
    ok, code = provider.availability()
    if not ok:
        raise ProviderUnavailable(code)


__all__ = [
    "AccountError", "ProviderUnavailable",
    "AuthProvider", "ExternalIdentity",
    "load_provider_config", "_ensure_available",
]
