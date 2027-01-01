# -*- coding: utf-8 -*-
"""Steam 登录渠道（占位，发布时接入）

协议：Steam OpenID 2.0（浏览器跳转 + 回调校验），不涉及 client_secret。

发布接入步骤：
    1. 在 config.json 写入 auth.providers.steam.redirect_uri
       （Steam 开发者后台登记的回调地址，如 http://127.0.0.1:xxxx/steam/callback）
    2. 用 build_authorize_url(state) 生成跳转 URL，在系统浏览器打开
    3. Steam 回调到 redirect_uri 后，从查询参数取全部 openid.* 字段
    4. 调用 verify_callback(query_dict) → ExternalIdentity(uid=SteamID64, nickname)
    5. 调用 account.session.login_external(identity) 落库并建立会话
再把 login() 的 ProviderUnavailable 替换为以上真实流程即可。

文档参考：https://partner.steamgames.com/doc/features/auth
"""

import secrets
from urllib.parse import urlencode

from ..errors import AccountError, ProviderUnavailable
from .base import AuthProvider, ExternalIdentity, load_provider_config

STEAM_LOGIN_URL = "https://steamcommunity.com/openid/login"
OPENID_NS = "http://specs.openid.net/auth/2.0"
IDENTIFIER_SELECT = "http://specs.openid.net/auth/2.0/identifier_select"
STEAM_ID_PREFIX = "https://steamcommunity.com/openid/id/"


class SteamProvider(AuthProvider):
    id = "steam"
    title_key = "account_provider_steam"
    kind = "openid2"
    order = 20

    def __init__(self) -> None:
        self._confirmed: dict | None = None  # 用户尚未点击确认时的临时回调参数

    # ---------- 可用性 ----------
    def availability(self) -> tuple[bool, str]:
        # 暂未接入：即使填了配置也保持关闭，发布时删掉这一行即可
        return False, "provider_coming_soon"

    def _config(self) -> dict:
        cfg = load_provider_config(self.id)
        if not cfg.get("redirect_uri"):
            raise ProviderUnavailable("provider_not_configured")
        return cfg

    # ---------- 第一步：跳转 ----------
    def build_authorize_url(self, state: str | None = None) -> str:
        cfg = self._config()
        self._state = state or secrets.token_urlsafe(16)
        params = {
            "openid.ns": OPENID_NS,
            "openid.mode": "checkid_setup",
            "openid.return_to": cfg["redirect_uri"],
            "openid.realm": cfg.get("realm") or cfg["redirect_uri"],
            "openid.identity": IDENTIFIER_SELECT,
            "openid.claimed_id": IDENTIFIER_SELECT,
        }
        return f"{STEAM_LOGIN_URL}?{urlencode(params)}"

    # ---------- 第二步：浏览器回调 ----------
    def submit_callback(self, query: dict[str, str]) -> None:
        """保存回调参数；等待用户在弹出的确认界面点击「绑定并登录」。"""
        if not str(query.get("openid.claimed_id", "")).startswith(STEAM_ID_PREFIX):
            raise AccountError("oauth_failed", "缺少 Steam claimed_id")
        self._confirmed = dict(query)
        self._confirmed["openid.mode"] = "check_authentication"

    # ---------- 第三步：向 Steam 校验 ----------
    def verify_callback(self) -> ExternalIdentity:
        params = getattr(self, "_confirmed", None)
        if not params:
            raise AccountError("oauth_failed", "尚未收到 Steam 回调")
        self._confirmed = None
        from . import http

        status, text = http.http_request(
            STEAM_LOGIN_URL, method="POST", data=params
        )
        if status != 200 or "is_valid:true" not in text:
            raise AccountError("oauth_failed", "Steam 校验未通过")
        claimed = params.get("openid.claimed_id", "")
        steam_id = claimed.rsplit("/", 1)[-1]
        if not steam_id.isdigit():
            raise AccountError("oauth_failed", "Steam ID 非法")
        # 昵称与头像需要 Web API（ISteamUser/GetPlayerSummaries）另行获取，
        # 未配置 API Key 时先用 SteamID 作为本地昵称。
        return ExternalIdentity(
            provider=self.id, uid=steam_id,
            nickname=f"Steam_{steam_id[-6:]}", raw={"steam_id": steam_id},
        )

    def login(self, **kwargs):
        raise ProviderUnavailable("provider_coming_soon")
