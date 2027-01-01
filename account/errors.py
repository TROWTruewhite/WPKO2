# -*- coding: utf-8 -*-
"""账号业务异常与错误码

所有对界面层抛出的业务异常都带 ``code``，
界面层用 ``tr("account_err_" + code)`` 取对应文案。

状态类错误码（本地即可判定）：
    email_invalid          邮箱格式不正确
    email_taken            该邮箱已注册
    password_too_short     密码过短
    password_too_long      密码过长
    nickname_invalid       昵称不合法（为空 / 含控制字符）
    nickname_too_long      昵称过长
    invalid_credentials    邮箱或密码错误
    password_required     快捷切换需要密码验证
    account_not_found     本地账号不存在
    oauth_state_mismatch   OAuth state 校验失败
    oauth_failed           第三方登录失败（令牌交换 / 用户信息获取失败）
    network_error          网络请求失败
    store_failed           本地账号文件读写失败
    unknown                其他未知错误

发布类错误码（第三方渠道尚未启用时）：
    provider_coming_soon       渠道尚未接入（占位）
    provider_not_configured    渠道代码已就绪，但缺少发布配置
    provider_unknown_provider  未知登录渠道
    provider_unsupported       该渠道不支持此操作
"""


class AccountError(Exception):
    """账号业务异常基类"""

    def __init__(self, code: str = "unknown", message: str = ""):
        self.code = code
        self.message = message or code
        super().__init__(self.message)


class ProviderUnavailable(AccountError):
    """登录方式当前不可用（未开放 / 未配置 / 尚未接入）"""

    def __init__(self, code: str = "provider_coming_soon", message: str = ""):
        super().__init__(code, message)
