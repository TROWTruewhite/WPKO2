# -*- coding: utf-8 -*-
"""登录渠道注册表

按 order 升序展示：离线(0) → 邮箱(10) → Steam(20) → TapTap(21)。
新增渠道：写一个 AuthProvider 子类并在 _PROVIDER_CLASSES 注册即可。
"""

from typing import TYPE_CHECKING

from .base import (
    AccountError, ProviderUnavailable, AuthProvider, ExternalIdentity,
    load_provider_config,
)

if TYPE_CHECKING:
    from .. import Account

from .local import LocalProvider
from .email import EmailProvider
from .steam import SteamProvider
from .taptap import TapTapProvider

_PROVIDER_CLASSES = (LocalProvider, EmailProvider, SteamProvider, TapTapProvider)
_providers: dict[str, AuthProvider] = {
    cls.id: cls() for cls in _PROVIDER_CLASSES
}


def get_provider(provider_id: str) -> AuthProvider:
    """按 id 取渠道实例；不存在抛 ProviderUnavailable("provider_unknown_provider")。"""
    provider = _providers.get(provider_id)
    if provider is None:
        raise ProviderUnavailable("provider_unknown_provider")
    return provider


def all_providers() -> list[AuthProvider]:
    return sorted(_providers.values(), key=lambda p: p.order)


def provider_catalog() -> list[dict]:
    """供界面渲染：每个渠道的 id / 标题 key / 是否可用 / 不可用原因。"""
    return [p.describe() for p in all_providers()]


def external_login(identity: ExternalIdentity) -> "Account":
    """第三方身份 → 本地账号（不存在则创建，存在则更新昵称）并建立会话。"""
    from .. import session

    return session.login_external(identity)


__all__ = [
    "AccountError", "ProviderUnavailable",
    "AuthProvider", "ExternalIdentity", "load_provider_config",
    "LocalProvider", "EmailProvider", "SteamProvider", "TapTapProvider",
    "get_provider", "all_providers", "provider_catalog", "external_login",
]
