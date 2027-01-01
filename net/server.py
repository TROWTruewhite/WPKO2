# -*- coding: utf-8 -*-
"""房间服务端：TCP 等待玩家加入 + UDP 响应局域网搜索（B0.6）

只负责"把房间开起来并接受加入"：
    - 玩家 TCP 连上后需在 3 秒内发送 join 消息（携带正确 PIN）
    - 校验通过后保持连接，并返回 join_ok 房间信息
    - 进入对局后的逻辑不在本模块范围内
"""

from PySide6.QtCore import QObject, Signal, QTimer
from PySide6.QtNetwork import (
    QHostAddress, QTcpServer, QTcpSocket, QUdpSocket,
)

from common.logger import get_logger
from .protocol import (
    DISCOVERY_PORT, PROTOCOL_VERSION, encode_message, decode_message,
    split_messages, make_room_info, make_join_ok, make_error,
)

log = get_logger(__name__)

HANDSHAKE_TIMEOUT_MS = 3000


class RoomServer(QObject):
    """一个本机房间：TCP 端口监听加入，UDP 发现端口响应搜索"""

    clients_changed = Signal(int)

    def __init__(self, room_name, port, pin="", parent=None):
        super().__init__(parent)
        self._name = str(room_name or "").strip()
        self._port = int(port)
        self._pin = str(pin or "")

        self._running = False
        self._tcp = QTcpServer(self)
        self._tcp.newConnection.connect(self._on_new_connection)
        self._udp = QUdpSocket(self)
        self._udp.readyRead.connect(self._on_udp_ready)

        self._buffers = {}      # QTcpSocket -> bytearray
        self._joined = set()    # 已通过验证的连接
        self._timers = {}       # QTcpSocket -> QTimer（握手超时）

    # ==================== 属性 ====================
    @property
    def name(self):
        return self._name

    @property
    def port(self):
        return self._port

    @property
    def pin(self):
        return self._pin

    @property
    def has_pin(self):
        return bool(self._pin)

    @property
    def is_running(self):
        return self._running

    @property
    def player_count(self):
        return len(self._joined)

    # ==================== 启动 / 停止 ====================
    def start(self):
        """返回 (ok, error_detail)。失败时已清理资源，不会残留半开状态。"""
        if self._running:
            return False, "already running"
        if not (1 <= self._port <= 65535):
            return False, "invalid port"
        if not self._name:
            return False, "empty room name"

        any_v4 = QHostAddress(QHostAddress.SpecialAddress.AnyIPv4)
        if not self._tcp.listen(any_v4, self._port):
            detail = self._tcp.errorString()
            self._tcp.close()
            return False, detail

        mode = (QUdpSocket.BindFlag.ShareAddress
                | QUdpSocket.BindFlag.ReuseAddressHint)
        if not self._udp.bind(any_v4, DISCOVERY_PORT, mode):
            detail = self._udp.errorString()
            self._udp.close()
            self._tcp.close()
            return False, detail

        self._running = True
        log.info(
            "房间已启动：%s（TCP %d，UDP 发现 %d，PIN=%s）",
            self._name, self._port, DISCOVERY_PORT,
            "有" if self._pin else "无",
        )
        return True, ""

    def stop(self):
        if not self._running and not self._buffers:
            return
        self._running = False
        for sock in list(self._buffers.keys()):
            self._drop_client(sock)
        self._joined.clear()
        self._buffers.clear()
        self._tcp.close()
        self._udp.close()
        log.info("房间已关闭：%s（端口 %d）", self._name, self._port)
        try:
            self.clients_changed.emit(0)
        except RuntimeError:
            pass

    # ==================== UDP 搜索响应 ====================
    def _on_udp_ready(self):
        while self._udp.hasPendingDatagrams():
            size = self._udp.pendingDatagramSize()
            if size <= 0:
                break
            data, host, host_port = self._udp.readDatagram(size)
            msg = decode_message(data)
            if not msg or msg.get("type") != "discover":
                continue
            try:
                port_min = int(msg.get("port_min", 0))
                port_max = int(msg.get("port_max", 65535))
            except (TypeError, ValueError):
                continue
            if not (port_min <= self._port <= port_max):
                continue
            reply = make_room_info(
                self._name, self._port, self.has_pin,
                self.player_count, nonce=str(msg.get("nonce") or ""),
            )
            self._udp.writeDatagram(encode_message(reply), host, host_port)

    # ==================== TCP 加入 ====================
    def _on_new_connection(self):
        while self._tcp.hasPendingConnections():
            sock = self._tcp.nextPendingConnection()
            if sock is None:
                break
            self._buffers[sock] = bytearray()
            sock.readyRead.connect(
                lambda s=sock: self._safe_call(self._on_client_ready, s))
            sock.disconnected.connect(
                lambda s=sock: self._safe_call(
                    self._on_client_disconnected, s))

            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(
                lambda s=sock: self._safe_call(
                    self._on_handshake_timeout, s))
            self._timers[sock] = timer
            timer.start(HANDSHAKE_TIMEOUT_MS)

    def _safe_call(self, fn, *args):
        """对象析构后仍可能收到排队的 socket 信号，静默忽略"""
        try:
            fn(*args)
        except RuntimeError:
            pass

    def _on_client_ready(self, sock):
        buf = self._buffers.get(sock)
        if buf is None:
            return
        buf.extend(bytes(sock.readAll()))
        for msg in split_messages(buf):
            self._handle_message(sock, msg)

    def _handle_message(self, sock, msg):
        if msg.get("type") == "join":
            if sock in self._joined:
                return  # 重复 join，忽略
            version = msg.get("version")
            if version != PROTOCOL_VERSION:
                self._reject(sock, "version", "protocol version mismatch")
                return
            provided = str(msg.get("pin") or "")
            if self._pin and provided != self._pin:
                log.info("加入被拒绝（PIN 错误）")
                self._reject(sock, "wrong_pin", "wrong room pin")
                return
            self._joined.add(sock)
            self._stop_timer(sock)
            room = {
                "name": self._name,
                "port": self._port,
                "has_pin": self.has_pin,
                "players": len(self._joined),
            }
            sock.write(encode_message(make_join_ok(room)))
            sock.flush()
            log.info("玩家加入房间：%s（当前 %d 人）",
                     self._name, len(self._joined))
            self.clients_changed.emit(len(self._joined))
            return

        # 尚未加入时收到其他消息
        if sock not in self._joined:
            self._reject(sock, "bad_request", "join required")

    def _reject(self, sock, code, message):
        if sock not in self._buffers:
            return
        try:
            sock.write(encode_message(make_error(code, message)))
            sock.flush()
            sock.disconnectFromHost()
        except RuntimeError:
            self._drop_client(sock)

    def _on_handshake_timeout(self, sock):
        if sock in self._buffers and sock not in self._joined:
            self._reject(sock, "timeout", "handshake timeout")

    def _stop_timer(self, sock):
        timer = self._timers.pop(sock, None)
        if timer is not None:
            timer.stop()
            timer.deleteLater()

    def _drop_client(self, sock):
        self._stop_timer(sock)
        self._buffers.pop(sock, None)
        self._joined.discard(sock)
        try:
            sock.blockSignals(True)
            sock.abort()
            sock.deleteLater()
        except RuntimeError:
            pass

    def _on_client_disconnected(self, sock):
        was_joined = sock in self._joined
        self._stop_timer(sock)
        self._buffers.pop(sock, None)
        self._joined.discard(sock)
        try:
            sock.deleteLater()
        except RuntimeError:
            pass
        if was_joined:
            log.info("玩家离开房间：%s（剩余 %d 人）",
                     self._name, len(self._joined))
            try:
                self.clients_changed.emit(len(self._joined))
            except RuntimeError:
                pass
