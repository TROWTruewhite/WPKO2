# -*- coding: utf-8 -*-
"""TapTap 登录渠道（占位，发布时接入）

协议：TapTap OAuth 2.0（授权码模式）。

发布接入步骤：
    1. 在 config.json 写入 auth.providers.taptap：
           client_id / client_secret / redirect_uri
    2. build_authorize_url(state) 生成授权页 URL，在系统浏览器打开
    3. TapTap 回调携带 code 后，exchange_code(code) 用 POST 换 access_token
    4. 用 access_token 调 fetch_profile() 获取 openid / unionid / name
    5. 把结果封装成 ExternalIdentity 并调用 account.session.login_external()

注意：client_secret 只能保存在本机 config.json，切勿写进代码仓库。
文档参考：https://developer.taptap.cn/docs/sdk/tap-login/
"""

import json
import secrets
from urllib.parse import urlencode

from ..errors import AccountError, ProviderUnavailable
from .base import AuthProvider, ExternalIdentity, load_provider_config

TAPTAP_AUTHORIZE_URL = "https://accounts.taptap.cn/authorize"
TAPTAP_TOKEN_URL = "https://accounts.taptap.cn/oauth2/token"
TAPTAP_USERINFO_URL = "https://accounts.taptap.cn/api/open/v1/userinfo"


class TapTapProvider(AuthProvider):
    id = "taptap"
    title_key = "account_provider_taptap"
    kind = "oauth2"
    order = 21

    def __init__(self) -> None:
        self._state: str | None = None
        self._token: dict | None = None

    # ---------- 可用性 ----------
    def availability(self) -> tuple[bool, str]:
        # 暂未接入：发布时删掉这一行即可开启
        return False, "provider_coming_soon"

    def _config(self) -> dict:
        cfg = load_provider_config(self.id)
        for key in ("client_id", "client_secret", "redirect_uri"):
            if not cfg.get(key):
                raise ProviderUnavailable("provider_not_configured")
        return cfg

    # ---------- 第一步：跳转 ----------
    def build_authorize_url(self, state: str | None = None) -> str:
        cfg = self._config()
        self._state = state or secrets.token_urlsafe(16)
        params = {
            "client_id": cfg["client_id"],
            "redirect_uri": cfg["redirect_uri"],
            "response_type": "code",
            "scope": cfg.get("scope", "public_profile"),
            "state": self._state,
        }
        return f"{TAPTAP_AUTHORIZE_URL}?{urlencode(params)}"

    # ---------- 第二步：授权码换令牌 ----------
    def exchange_code(self, code: str, state: str = "") -> dict:
        # state 必须与发起授权时生成的一致，缺省或为空都视为校验失败
        if (not self._state or not state
                or not secrets.compare_digest(state, self._state)):
            raise AccountError("oauth_state_mismatch")
        self._state = None
        cfg = self._config()
        from . import http

        status, text = http.http_request(
            TAPTAP_TOKEN_URL, method="POST",
            data={
                "client_id": cfg["client_id"],
                "client_secret": cfg["client_secret"],
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": cfg["redirect_uri"],
            },
        )
        if status != 200:
            raise AccountError("oauth_failed", f"token HTTP {status}")
        token = http.parse_json_body(text)
        if not token.get("access_token"):
            raise AccountError("oauth_failed", "缺少 access_token")
        self._token = token
        return token

    # ---------- 第三步：取用户信息 ----------
    def fetch_profile(self) -> ExternalIdentity:
        if not self._token:
            raise AccountError("oauth_failed", "尚未换取 access_token")
        cfg = self._config()
        from . import http

        status, text = http.http_request(
            TAPTAP_USERINFO_URL,
            headers={"Authorization": f"Bearer {self._token['access_token']}"},
        )
        if status != 200:
            raise AccountError("oauth_failed", f"userinfo HTTP {status}")
        data = http.parse_json_body(text)
        inner = data.get("data") if isinstance(data.get("data"), dict) else data
        openid = str(inner.get("openid") or inner.get("unionid") or "")
        if not openid:
            raise AccountError("oauth_failed", "缺少 openid")
        return ExternalIdentity(
            provider=self.id,
            uid=openid,
            nickname=str(inner.get("name") or f"TapTap_{openid[-6:]}"),
            avatar=str(inner.get("avatar") or ""),
            raw=inner if isinstance(inner, dict) else {},
        )

    def login(self, **kwargs):
        raise ProviderUnavailable("provider_coming_soon")
