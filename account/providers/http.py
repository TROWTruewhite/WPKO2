# -*- coding: utf-8 -*-
"""第三方登录用到的极简 HTTP 工具（仅标准库 urllib，懒加载）

只有第三方渠道真正开始登录流程时才会被调用；模块导入本身不发任何请求。
所有网络异常统一转成 AccountError("network_error")，由界面层给出提示。
"""

import json
import urllib.error
import urllib.parse
import urllib.request

from ..errors import AccountError

DEFAULT_TIMEOUT = 10


def http_request(url: str, *, method: str = "GET",
                 params: dict | None = None,
                 data: dict | None = None,
                 headers: dict | None = None,
                 timeout: float = DEFAULT_TIMEOUT) -> tuple[int, str]:
    """发送 HTTP 请求，返回 (状态码, 响应文本)。不抛 HTTPError（4xx/5xx 照常返回）。"""
    if params:
        sep = "&" if "?" in url else "?"
        url = url + sep + urllib.parse.urlencode(params)
    body = None
    if data is not None:
        body = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers=headers or {},
        method=method.upper(),
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode("utf-8", errors="replace")
            return resp.status, text
    except urllib.error.HTTPError as e:
        try:
            text = e.read().decode("utf-8", errors="replace")
        except Exception:
            text = ""
        return e.code, text
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise AccountError("network_error", str(e)) from e


def parse_json_body(text: str) -> dict:
    """解析 JSON 对象响应；失败抛 oauth_failed。"""
    try:
        data = json.loads(text)
    except (TypeError, ValueError) as e:
        raise AccountError("oauth_failed", "响应不是合法 JSON") from e
    if not isinstance(data, dict):
        raise AccountError("oauth_failed", "响应顶层不是对象")
    return data
