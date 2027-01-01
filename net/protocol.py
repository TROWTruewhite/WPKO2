# -*- coding: utf-8 -*-
"""WPKO2 联机协议（B0.6）

协议概览：
    1. 创建房间
       房间在本地 TCP 端口监听玩家连接，同时在固定的 UDP 发现端口
       DISCOVERY_PORT 上响应局域网搜索。

    2. 搜索房间
       扫描端向 IPv4 范围（最后一段 0 ~ N）内的每台主机发送 UDP 搜索包，
       包内携带端口范围（0 ~ M）；房间监听端口落在该范围内时才回复，
       回复中带有房间名、端口、是否需要 PIN、当前人数。

    3. 加入房间
       TCP 连接房间端口后发送一行 JSON（含 PIN）；
       房间校验通过返回 join_ok，否则返回 error 并断开。

所有文本消息均为 UTF-8 JSON + 换行（\\n）分帧。
"""

import json
import socket

MAGIC = "WPKO2"
PROTOCOL_VERSION = 1

# 房间默认 TCP 端口（创建房间表单默认值）
DEFAULT_ROOM_PORT = 5000

# 局域网发现用的固定 UDP 端口（与房间 TCP 端口相互独立）
DISCOVERY_PORT = 37920

MAX_NAME_LEN = 32
MAX_PIN_LEN = 32
MAX_TAGS = 6
MAX_TAG_LEN = 12


def clean_tags(tags):
    """规范化房间标签：去空、去重、限长、限数量"""
    result = []
    for raw in tags or []:
        text = str(raw or "").strip()[:MAX_TAG_LEN]
        if not text or text in result:
            continue
        result.append(text)
        if len(result) >= MAX_TAGS:
            break
    return result


# ==================== 消息编码 / 解码 ====================
def encode_message(obj) -> bytes:
    """把字典编码为一行 JSON（UTF-8 + 换行）"""
    return (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")


def decode_message(data):
    """解码一条消息；必须是带正确 magic 的 JSON 对象，否则返回 None"""
    try:
        if isinstance(data, str):
            text = data
        else:
            # bytes / bytearray / PySide6 QByteArray 统一转成 bytes 再解码
            text = bytes(data).decode("utf-8")
        obj = json.loads(text.strip())
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, TypeError):
        return None
    if not isinstance(obj, dict) or obj.get("magic") != MAGIC:
        return None
    return obj


def split_messages(buffer: bytearray):
    """从缓冲区中切出所有完整行，返回 (消息列表, 剩余缓冲区)"""
    messages = []
    while True:
        idx = buffer.find(b"\n")
        if idx < 0:
            break
        raw = bytes(buffer[:idx])
        del buffer[:idx + 1]
        if not raw.strip():
            continue
        message = decode_message(raw)
        if message is not None:
            messages.append(message)
    return messages


# ==================== 各类消息 ====================
def make_discover(port_min, port_max, nonce=""):
    return {
        "magic": MAGIC,
        "type": "discover",
        "version": PROTOCOL_VERSION,
        "port_min": int(port_min),
        "port_max": int(port_max),
        "nonce": nonce,
    }


def make_room_info(name, port, has_pin, players, nonce="",
                   tags=None, board_name="", allow_mic=True,
                   allow_free_join=True):
    return {
        "magic": MAGIC,
        "type": "room",
        "version": PROTOCOL_VERSION,
        "name": name,
        "port": int(port),
        "has_pin": bool(has_pin),
        "players": int(players),
        "tags": clean_tags(tags),
        "board": str(board_name or ""),
        "allow_mic": bool(allow_mic),
        "allow_free_join": bool(allow_free_join),
        "nonce": nonce,
    }


def make_join_pending():
    return {
        "magic": MAGIC,
        "type": "join_pending",
        "version": PROTOCOL_VERSION,
    }


def make_join(pin="", name=""):
    return {
        "magic": MAGIC,
        "type": "join",
        "version": PROTOCOL_VERSION,
        "pin": pin or "",
        "name": str(name or "")[:MAX_NAME_LEN],
    }


def make_chat(text, channel="public", kind="text"):
    return {
        "magic": MAGIC,
        "type": "chat",
        "version": PROTOCOL_VERSION,
        "text": str(text or ""),
        "channel": str(channel or "public"),
        "kind": str(kind or "text"),
    }


def make_report(target, reason, detail=""):
    return {
        "magic": MAGIC,
        "type": "report",
        "version": PROTOCOL_VERSION,
        "target": int(target),
        "reason": str(reason or "other"),
        "detail": str(detail or "")[:100],
    }


def make_report_ack(target, reason, ok=True):
    return {
        "magic": MAGIC,
        "type": "report_ack",
        "version": PROTOCOL_VERSION,
        "target": int(target),
        "reason": str(reason or "other"),
        "ok": bool(ok),
    }


def make_vote(choice):
    return {
        "magic": MAGIC,
        "type": "vote",
        "version": PROTOCOL_VERSION,
        "choice": int(choice),
    }


def make_game_action(target):
    return {
        "magic": MAGIC,
        "type": "game_action",
        "version": PROTOCOL_VERSION,
        "target": None if target is None else int(target),
    }


def make_room_state(room):
    return {
        "magic": MAGIC,
        "type": "room_state",
        "version": PROTOCOL_VERSION,
        "room": room if isinstance(room, dict) else {},
    }


def make_chat_message(text, name="", seat=0, system=False, time_text="",
                      channel="public", kind="text"):
    return {
        "magic": MAGIC,
        "type": "chat",
        "version": PROTOCOL_VERSION,
        "text": str(text or ""),
        "name": str(name or ""),
        "seat": int(seat or 0),
        "system": bool(system),
        "time": str(time_text or ""),
        "channel": str(channel or "public"),
        "kind": "sticker" if (kind == "sticker" and not system) else "text",
    }


def make_chat_reject(code=""):
    return {
        "magic": MAGIC,
        "type": "chat_reject",
        "version": PROTOCOL_VERSION,
        "code": str(code or ""),
    }


def make_kicked(reason=""):
    return {
        "magic": MAGIC,
        "type": "kicked",
        "version": PROTOCOL_VERSION,
        "reason": str(reason or ""),
    }


def make_room_closed():
    return {
        "magic": MAGIC,
        "type": "room_closed",
        "version": PROTOCOL_VERSION,
    }


def make_join_ok(room):
    return {
        "magic": MAGIC,
        "type": "join_ok",
        "version": PROTOCOL_VERSION,
        "room": {
            "name": room.get("name") or "",
            "port": int(room.get("port") or 0),
            "has_pin": bool(room.get("has_pin")),
            "players": int(room.get("players") or 0),
            "tags": clean_tags(room.get("tags")),
            "board": str(room.get("board") or ""),
        },
    }


def make_error(code, message=""):
    return {
        "magic": MAGIC,
        "type": "error",
        "version": PROTOCOL_VERSION,
        "code": code,
        "message": message,
    }


# ==================== 本机 IPv4 地址 ====================
def _valid_ipv4(ip):
    try:
        parts = ip.split(".")
        if len(parts) != 4:
            return False
        return all(0 <= int(p) <= 255 for p in parts)
    except (ValueError, AttributeError):
        return False


def detect_local_ipv4():
    """探测本机当前用于对外通信的 IPv4 地址（失败返回 127.0.0.1）"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            # UDP connect 不会真的发包，只用来让系统选出默认路由的网卡地址
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
        finally:
            s.close()
        if _valid_ipv4(ip) and not ip.startswith("127."):
            return ip
    except OSError:
        pass

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None,
                                       socket.AF_INET):
            ip = info[4][0]
            if _valid_ipv4(ip) and not ip.startswith("127."):
                return ip
    except OSError:
        pass
    return "127.0.0.1"


def local_ipv4_addresses():
    """本机所有可用的 IPv4 地址（非回环优先；都没有时返回 127.0.0.1）"""
    result = []

    def _add(ip):
        if _valid_ipv4(ip) and ip not in result:
            result.append(ip)

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None,
                                       socket.AF_INET):
            _add(info[4][0])
    except OSError:
        pass
    _add(detect_local_ipv4())

    non_loopback = [ip for ip in result if not ip.startswith("127.")]
    if non_loopback:
        return non_loopback
    return ["127.0.0.1"]


def default_ipv4_prefix():
    """默认搜索前缀：本机 IPv4 的前三段，例如 192.168.1"""
    ip = detect_local_ipv4()
    return ".".join(ip.split(".")[:3])
