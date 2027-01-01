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
    make_chat, make_vote, make_game_action, make_report,
)

log = get_logger(__name__)

CONNECT_TIMEOUT_MS = 5000
JOIN_APPROVAL_TIMEOUT_MS = 60000


class RoomClient(QObject):
    joined = Signal(dict)
    failed = Signal(str, str)
    disconnected = Signal()
    joinPending = Signal()         # 房间关闭了自由加入，等待房主同意
    roomState = Signal(dict)       # 房间状态（玩家列表 / 房间设置 / 当前板子）
    chatMessage = Signal(dict)     # 收到聊天或系统消息
    chatRejected = Signal(str)     # 发言被服务器拒绝（夜晚 / 已出局 / 频道限制等）
    reportAck = Signal(dict)       # 举报已提交给房主（仅举报方收到回执）
    kicked = Signal(str)           # 被房主踢出
    roomClosed = Signal()          # 房主解散房间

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
        self._name = ""
        self._last_state = None
        self._waiting_approval = False

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)

    # ==================== 状态 ====================
    def is_joined(self):
        return self._state == self.JOINED

    def is_busy(self):
        return self._state in (self.CONNECTING, self.HANDSHAKING)

    # ==================== 对外接口 ====================
    def current_state(self):
        return self._last_state

    def connect_to_room(self, ip, port, pin="", name=""):
        self._cleanup_socket()
        self._buffer.clear()
        self._host = str(ip).strip()
        self._port = int(port)
        self._pin = str(pin or "")
        self._name = str(name or "")
        self._last_state = None
        self._waiting_approval = False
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
            self._fail(
                "approval_timeout" if self._waiting_approval else "timeout",
                "")

    def _on_connected(self):
        if self._state != self.CONNECTING or self._sock is None:
            return
        self._state = self.HANDSHAKING
        self._timer.start(CONNECT_TIMEOUT_MS)
        self._sock.write(encode_message(make_join(self._pin, self._name)))

    def send_chat(self, text, channel="public", kind="text"):
        if self._state != self.JOINED or self._sock is None:
            return False
        try:
            self._sock.write(encode_message(make_chat(text, channel, kind)))
            self._sock.flush()
            return True
        except Exception:
            return False

    def send_report(self, target, reason, detail=""):
        """向房主举报某位玩家：target 为座位号，reason 为理由码"""
        if self._state != self.JOINED or self._sock is None:
            return False
        try:
            self._sock.write(encode_message(
                make_report(target, reason, detail)))
            self._sock.flush()
            return True
        except Exception:
            return False

    def send_vote(self, choice):
        """向房间提交投票选择：0..n-1 为选项下标，-1 为弃票"""
        if self._state != self.JOINED or self._sock is None:
            return False
        try:
            self._sock.write(encode_message(make_vote(choice)))
            self._sock.flush()
            return True
        except Exception:
            return False

    def send_game_action(self, target):
        """提交狼人杀核心动作：target 为座位号或 None（跳过 / 弃票 / 空选）"""
        if self._state != self.JOINED or self._sock is None:
            return False
        try:
            self._sock.write(encode_message(make_game_action(target)))
            self._sock.flush()
            return True
        except Exception:
            return False

    def _on_ready_read(self):
        if self._sock is None:
            return
        self._buffer.extend(bytes(self._sock.readAll()))
        for msg in split_messages(self._buffer):
            if self._state == self.JOINED:
                mtype = msg.get("type")
                if mtype == "room_state":
                    room = msg.get("room")
                    if isinstance(room, dict):
                        self._last_state = room
                        self.roomState.emit(room)
                elif mtype == "chat":
                    self.chatMessage.emit(msg)
                elif mtype == "chat_reject":
                    self.chatRejected.emit(str(msg.get("code") or ""))
                elif mtype == "report_ack":
                    self.reportAck.emit(dict(msg))
                elif mtype == "kicked":
                    reason = str(msg.get("reason") or "")
                    self._state = self.IDLE
                    self._timer.stop()
                    self._cleanup_socket()
                    log.info("已被房主移出房间：%s", self._host)
                    self.kicked.emit(reason)
                    return
                elif mtype == "room_closed":
                    self._state = self.IDLE
                    self._timer.stop()
                    self._cleanup_socket()
                    log.info("房主已解散房间：%s", self._host)
                    self.roomClosed.emit()
                    return
                continue
            if self._state != self.HANDSHAKING:
                continue
            if msg.get("version") != PROTOCOL_VERSION:
                self._fail("protocol", "")
                return
            mtype = msg.get("type")
            if mtype == "join_pending":
                # 房间关闭了自由加入：继续等待，给房主留出确认时间
                self._waiting_approval = True
                self._timer.start(JOIN_APPROVAL_TIMEOUT_MS)
                log.info("已发送加入申请，等待房主同意：%s:%d",
                         self._host, self._port)
                self.joinPending.emit()
                continue
            if mtype == "join_ok":
                room = msg.get("room")
                if not isinstance(room, dict):
                    self._fail("protocol", "")
                    return
                self._state = self.JOINED
                self._waiting_approval = False
                self._timer.stop()
                data = {
                    "name": str(room.get("name") or ""),
                    "port": int(room.get("port") or self._port),
                    "has_pin": bool(room.get("has_pin")),
                    "players": int(room.get("players") or 1),
                    "ip": self._host,
                    "tags": [str(t) for t in (room.get("tags") or []) if t],
                    "board": str(room.get("board") or ""),
                }
                log.info("已加入房间：%s（%s:%d）",
                         data["name"], self._host, self._port)
                self.joined.emit(data)
                continue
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
