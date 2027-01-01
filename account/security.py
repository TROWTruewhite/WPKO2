# -*- coding: utf-8 -*-
"""密码安全与输入校验（仅标准库，不依赖界面）

密码使用 hashlib.scrypt 加盐哈希，格式：
    scrypt$n$r$p$<salt_hex>$<hash_hex>
任何地方都不保存、不记录明文密码。
"""

import hashlib
import hmac
import re
import secrets

# ==================== 策略常量 ====================
PASSWORD_MIN_LEN = 6
PASSWORD_MAX_LEN = 64
NICKNAME_MAX_LEN = 24
EMAIL_MAX_LEN = 254

# scrypt 参数（约 16 MiB 内存，桌面端单次校验耗时可接受）
_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
_SCRYPT_SALT_LEN = 16

# 实用邮箱格式：local@label.label(.label)*，要求至少一个点且顶级域不短于 2 位
_EMAIL_RE = re.compile(
    r"^[A-Za-z0-9._%+\-]+@"
    r"[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?)+$"
)

# ==================== 邮箱 ====================
def normalize_email(email: str) -> str:
    """去首尾空白并转小写，作为邮箱账号的唯一标识。"""
    return (email or "").strip().lower()


def is_valid_email(email: str) -> bool:
    """校验规范化后的邮箱地址。"""
    if not email or len(email) > EMAIL_MAX_LEN:
        return False
    if ".." in email:
        return False
    local, sep, domain = email.rpartition("@")
    if not sep or not local or len(local) > 64:
        return False
    if not _EMAIL_RE.fullmatch(email):
        return False
    tld = domain.rsplit(".", 1)[-1]
    return len(tld) >= 2


# ==================== 密码哈希 ====================
def hash_password(password: str) -> str:
    """生成加盐 scrypt 哈希字符串（每次调用使用新的随机盐）。"""
    salt = secrets.token_bytes(_SCRYPT_SALT_LEN)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    return (
        f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}"
        f"${salt.hex()}${digest.hex()}"
    )


def verify_password(password: str, stored: str) -> bool:
    """常量时间比较密码；存储格式非法时返回 False，不抛异常。"""
    try:
        algo, n_s, r_s, p_s, salt_hex, hash_hex = stored.split("$")
        if algo != "scrypt":
            return False
        n, r, p = int(n_s), int(r_s), int(p_s)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
    except (ValueError, AttributeError):
        return False
    # 防止被篡改的参数拖垮内存
    if n < 2 or n > (1 << 18) or n & (n - 1) or r < 1 or p < 1:
        return False
    if not expected or len(expected) > 128:
        return False
    try:
        digest = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected),
        )
    except (ValueError, MemoryError):
        return False
    return hmac.compare_digest(digest, expected)
