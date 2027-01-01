# -*- coding: utf-8 -*-
"""邮箱 + 密码渠道（纯本地校验，不发送邮件、不联网）"""

from .base import AuthProvider


class EmailProvider(AuthProvider):
    """邮箱注册 / 登录：密码以 scrypt 加盐哈希保存在本机 accounts.json。"""

    id = "email"
    title_key = "account_provider_email"
    kind = "email"
    order = 10

    def availability(self):
        return True, ""

    def login(self, email: str = "", password: str = "", **kwargs):
        from .. import session

        return session.login_email(
            email, password, remember=kwargs.get("remember", True)
        )

    def register(self, email: str = "", password: str = "",
                 nickname: str = "", **kwargs):
        from .. import session

        return session.register_email(
            email, password, nickname, remember=kwargs.get("remember", True)
        )
