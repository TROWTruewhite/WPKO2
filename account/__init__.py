# -*- coding: utf-8 -*-
"""
账号子系统（不依赖 Qt，界面层通过本包调用）

层次：
    models      账号数据模型 Account
    security    邮箱 / 密码校验与 scrypt 哈希
    store       accounts.json 持久化（原子写入）
    session     登录状态（离线昵称 / 邮箱注册登录 / 第三方登录 / 退出 / 恢复）
    providers   登录渠道：offline(可用) / email(可用) / steam(占位) / taptap(占位)

典型用法：
    from account import session, AccountError
    session.restore_session()                       # 启动时恢复
    session.login_offline("狼王", "secret123")        # 离线登录
    session.register_email("a@b.com", "secret")      # 邮箱注册（自动登录）
    session.login_email("a@b.com", "secret")         # 邮箱登录
    session.current_user() / session.is_logged_in()
    session.logout()

说明：整个子系统除标准库与 common.logger 外无其他依赖；导入时不读写磁盘、
不发起任何网络请求。
"""

from .errors import AccountError, ProviderUnavailable
from .models import Account
from . import security, session, store
from . import providers

__all__ = [
    "Account", "AccountError", "ProviderUnavailable",
    "security", "session", "store", "providers",
]
