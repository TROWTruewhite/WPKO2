# -*- coding: utf-8 -*-
"""局域网房间搜索（B0.6）

按 IPv4 范围（前缀 + 最后一段 0 ~ N）向每台主机的固定 UDP 发现端口发送
搜索包，包内携带端口范围（0 ~ M）；房间 TCP 端口在范围内才回复。

扫描放在独立 QThread 中执行，避免阻塞界面；支持 cancel()。
"""

import secrets
import select
import socket
import sys
import time

from PySide6.QtCore import QThread, Signal

from common.logger import get_logger
from .protocol import (
    DISCOVERY_PORT, encode_message, decode_message, make_discover,
)

log = get_logger(__name__)

SCAN_TIMEOUT = 1.2  # 发送完毕后等待响应的秒数


class RoomScanner(QThread):
    """一次房间搜索任务；完成后发出 scanFinished(list[dict])"""

    scanFinished = Signal(list)

    def __init__(self, ip_prefix, ip_end, port_end,
                 timeout=SCAN_TIMEOUT, parent=None):
        super().__init__(parent)
        self._prefix = str(ip_prefix).strip().strip(".")
        self._ip_end = int(ip_end)
        self._port_end = int(port_end)
        self._timeout = float(timeout)
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    # ==================== 线程入口 ====================
    def run(self):
        nonce = secrets.token_hex(8)
        probe = encode_message(make_discover(0, self._port_end, nonce))
        rooms = {}
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.bind(("0.0.0.0", 0))
            sock.setblocking(False)
            # Windows 下收到 ICMP 端口不可达会让后续 recvfrom 抛 WSAECONNRESET，
            # 关闭该行为（不支持时忽略，下方 recvfrom 也会兜底捕获）。
            if sys.platform == "win32":
                try:
                    sock.ioctl(socket.SIO_UDP_CONNRESET, False)
                except (AttributeError, OSError, ValueError):
                    pass

            total = self._ip_end + 1
            for i in range(total):
                if self._cancelled:
                    return
                ip = f"{self._prefix}.{i}"
                try:
                    sock.sendto(probe, (ip, DISCOVERY_PORT))
                except OSError:
                    pass

            deadline = time.monotonic() + self._timeout
            while not self._cancelled:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                try:
                    readable, _, _ = select.select(
                        [sock], [], [], min(0.05, remaining))
                except (OSError, ValueError):
                    break
                if not readable:
                    continue
                while True:
                    try:
                        data, addr = sock.recvfrom(4096)
                    except BlockingIOError:
                        break
                    except ConnectionResetError:
                        # 某些主机返回 ICMP 端口不可达，忽略继续收
                        break
                    except OSError:
                        break
                    self._collect(data, addr, nonce, rooms)
        except OSError as e:
            log.warning("搜索房间失败: %s", e)
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

        if self._cancelled:
            return
        result = sorted(
            rooms.values(),
            key=lambda r: (r["name"], r["ip"], r["port"]),
        )
        try:
            self.scanFinished.emit(result)
        except RuntimeError:
            pass

    def _collect(self, data, addr, nonce, rooms):
        msg = decode_message(data)
        if not msg or msg.get("type") != "room":
            return
        if str(msg.get("nonce") or "") != nonce:
            return
        ip = addr[0]
        prefix = self._prefix + "."
        if not ip.startswith(prefix):
            return
        try:
            last = int(ip[len(prefix):])
            port = int(msg.get("port"))
            players = int(msg.get("players") or 0)
        except (TypeError, ValueError):
            return
        if not (0 <= last <= self._ip_end):
            return
        if not (1 <= port <= self._port_end):
            return
        key = (ip, port)
        if key in rooms:
            return
        rooms[key] = {
            "name": str(msg.get("name") or ""),
            "ip": ip,
            "port": port,
            "has_pin": bool(msg.get("has_pin")),
            "players": players,
            "tags": [str(t) for t in (msg.get("tags") or []) if t][:8],
            "board": str(msg.get("board") or ""),
            "allow_mic": bool(msg.get("allow_mic", True)),
            "allow_free_join": bool(msg.get("allow_free_join", True)),
        }
