# -*- coding: utf-8 -*-
"""房间客户端：连接房间并完成 PIN 握手（B0.6）

非阻塞实现（QTcpSocket + 信号），不会卡住界面：
    connect_to_room(ip, port, pin)
        → joined(dict)         加入成功（保持连接）
        → failed(code, detail) 失败（已自动断开）
        → disconnected()       加入成功后连接断开
"""

from PySide6.QtCore import QObject, Signal, QTimer
from PySide6.QtNetwork import QAbstractSocket, QTcpSocket, QHostAddress

from common.logger import get_logger
from .protocol import (
    PROTOCOL_VERSION, encode_message, split_messages, make_join,
)

log = get_logger(__name__)

CONNECT_TIMEOUT_MS = 5000


class RoomClient(QObject):
    joined = Signal(dict)
    failed = Signal(str, str)
    disconnected = Signal()

    IDLE = 0
    CONNECTING = 1
    HANDSHAKING = 2
    JOINED = 3

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sock = None
        self._state = self.IDLE
        self._buffer = bytearray()
        self._host = ""
        self._port = 0
        self._pin = ""

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)

    # ==================== 状态 ====================
    def is_joined(self):
        return self._state == self.JOINED

    def is_busy(self):
        return self._state in (self.CONNECTING, self.HANDSHAKING)

    # ==================== 对外接口 ====================
    def connect_to_room(self, ip, port, pin=""):
        self._cleanup_socket()
        self._buffer.clear()
        self._host = str(ip).strip()
        self._port = int(port)
        self._pin = str(pin or "")
        self._state = self.CONNECTING

        sock = QTcpSocket(self)
        self._sock = sock
        sock.connected.connect(self._on_connected)
        sock.readyRead.connect(self._on_ready_read)
        sock.disconnected.connect(self._on_disconnected)
        sock.errorOccurred.connect(self._on_error)

        self._timer.start(CONNECT_TIMEOUT_MS)
        log.info("尝试连接房间：%s:%d", self._host, self._port)
        sock.connectToHost(QHostAddress(self._host), self._port)

    def disconnect_from_room(self):
        if self._state == self.IDLE:
            self._cleanup_socket()
            return
        self._state = self.IDLE
        self._timer.stop()
        self._cleanup_socket()
        log.info("已主动断开房间连接：%s:%d", self._host, self._port)

    # ==================== 内部 ====================
    def _cleanup_socket(self):
        sock = self._sock
        self._sock = None
        if sock is None:
            return
        try:
            sock.blockSignals(True)
            sock.abort()
            sock.deleteLater()
        except RuntimeError:
            pass

    def _fail(self, code, detail=""):
        if self._state == self.IDLE:
            return
        log.info("连接房间失败：%s（%s）", code, detail)
        self._state = self.IDLE
        self._timer.stop()
        self._cleanup_socket()
        self.failed.emit(code, detail or "")

    def _on_timeout(self):
        if self._state in (self.CONNECTING, self.HANDSHAKING):
            self._fail("timeout", "")

    def _on_connected(self):
        if self._state != self.CONNECTING or self._sock is None:
            return
        self._state = self.HANDSHAKING
        self._timer.start(CONNECT_TIMEOUT_MS)
        self._sock.write(encode_message(make_join(self._pin)))

    def _on_ready_read(self):
        if self._sock is None:
            return
        self._buffer.extend(bytes(self._sock.readAll()))
        for msg in split_messages(self._buffer):
            if self._state == self.JOINED:
                continue
            if self._state != self.HANDSHAKING:
                continue
            if msg.get("version") != PROTOCOL_VERSION:
                self._fail("protocol", "")
                return
            mtype = msg.get("type")
            if mtype == "join_ok":
                room = msg.get("room")
                if not isinstance(room, dict):
                    self._fail("protocol", "")
                    return
                self._state = self.JOINED
                self._timer.stop()
                data = {
                    "name": str(room.get("name") or ""),
                    "port": int(room.get("port") or self._port),
                    "has_pin": bool(room.get("has_pin")),
                    "players": int(room.get("players") or 1),
                    "ip": self._host,
                }
                log.info("已加入房间：%s（%s:%d）",
                         data["name"], self._host, self._port)
                self.joined.emit(data)
                return
            if mtype == "error":
                self._fail(str(msg.get("code") or "unknown"),
                           str(msg.get("message") or ""))
                return
            self._fail("protocol", "")
            return

    def _on_error(self, error):
        if self._state in (self.CONNECTING, self.HANDSHAKING):
            detail = ""
            sock = self._sock
            if sock is not None:
                try:
                    detail = sock.errorString()
                except RuntimeError:
                    detail = ""
            if error == QAbstractSocket.SocketError.ConnectionRefusedError:
                code = "refused"
            elif error == QAbstractSocket.SocketError.HostNotFoundError:
                code = "not_found"
            elif error == QAbstractSocket.SocketError.SocketTimeoutError:
                code = "timeout"
            elif error == QAbstractSocket.SocketError.RemoteHostClosedError:
                code = "closed"
            else:
                code = "network"
            self._fail(code, detail)

    def _on_disconnected(self):
        if self._state == self.JOINED:
            self._state = self.IDLE
            self._timer.stop()
            self._cleanup_socket()
            log.info("与房间的连接已断开：%s:%d", self._host, self._port)
            self.disconnected.emit()
        elif self._state in (self.CONNECTING, self.HANDSHAKING):
            self._fail("closed", "")
        else:
            self._cleanup_socket()
