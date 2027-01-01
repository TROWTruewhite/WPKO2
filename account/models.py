# -*- coding: utf-8 -*-
"""账号数据模型（纯数据，不依赖 Qt）"""

from dataclasses import asdict, dataclass, fields
from typing import Any

# 登录方式 id
PROVIDER_OFFLINE = "offline"
PROVIDER_EMAIL = "email"


@dataclass
class Account:
    """一个本地账号记录。

    - 离线账号：provider="offline"，provider_uid 为昵称的 casefold 结果
    - 邮箱账号：provider="email"，provider_uid 为规范化邮箱，password_hash 存 scrypt 结果
    - 第三方登录（Steam / TapTap 等）预留：provider 为对应 id，provider_uid 为平台用户标识
    """

    id: str
    provider: str
    provider_uid: str
    nickname: str
    email: str = ""
    password_hash: str = ""
    created_at: str = ""
    last_login_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: Any) -> "Account | None":
        """从 JSON 字典还原；缺少关键字段或类型不对时返回 None。"""
        if not isinstance(raw, dict):
            return None
        names = {f.name for f in fields(cls)}
        values = {k: v for k, v in raw.items() if k in names}
        required = ("id", "provider", "provider_uid", "nickname")
        if any(
            not isinstance(values.get(k), str) or not values[k]
            for k in required
        ):
            return None
        if any(not isinstance(v, str) for v in values.values()):
            return None
        return cls(**values)
