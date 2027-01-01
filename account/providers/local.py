# -*- coding: utf-8 -*-
"""离线登录渠道（当前版本默认、无需联网）"""

from .base import AuthProvider


class LocalProvider(AuthProvider):
    """本地昵称登录：同昵称对应同一账号，并使用密码验证身份。"""

    id = "offline"
    title_key = "account_provider_offline"
    kind = "local"
    order = 0

    def availability(self):
        return True, ""

    def login(self, nickname: str = "", password: str = "", **kwargs):
        from .. import session

        return session.login_offline(
            nickname, password, remember=kwargs.get("remember", True)
        )
