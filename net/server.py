# -*- coding: utf-8 -*-
"""房间服务端：TCP 等待玩家加入 + UDP 响应局域网搜索 + 房间状态/聊天同步"""

import copy
import random
from datetime import datetime

from PySide6.QtCore import QObject, Signal, QTimer
from PySide6.QtNetwork import (
    QHostAddress, QTcpServer, QTcpSocket, QUdpSocket,
)

from common.i18n import tr
from common.logger import get_logger
from core.game_state import create_game
from core import events as core_events
from .protocol import (
    DISCOVERY_PORT, MAX_NAME_LEN, MAX_PIN_LEN, PROTOCOL_VERSION, clean_tags,
    encode_message, decode_message, split_messages, make_room_info,
    make_join_ok, make_join_pending, make_error, make_room_state,
    make_chat_message, make_chat_reject, make_report_ack, make_kicked,
    make_room_closed,
)

# 对局每步行动倒计时：默认 30 秒；白天放逐投票每人 15 秒
ACTION_TIMEOUT_SEC = 30
VOTE_TIMEOUT_SEC = 15

DEFAULT_ROOM_SETTINGS = {
    "allow_mic": True,
    "allow_free_join": True,
    "allow_mid_join": True,
    "allow_search": True,
    "allow_chat": True,
}

log = get_logger(__name__)

HANDSHAKE_TIMEOUT_MS = 3000
MAX_CHAT_LEN = 500

_ABILITY_I18N = {
    "wolf_kill": "runner_ability_wolf_kill",
    "seer_check": "runner_ability_seer_check",
    "witch_heal": "runner_ability_witch_heal",
    "witch_poison": "runner_ability_witch_poison",
    "guard_protect": "runner_ability_guard_protect",
    "hunter_shoot": "runner_ability_hunter_shoot",
    "idiot_flip": "runner_ability_idiot_flip",
    "knight_duel": "runner_ability_knight_duel",
}


class RoomServer(QObject):
    """一个本机房间：支持 12 个座位（1 号为主持人），同步聊天 / 状态 / 踢出"""

    clients_changed = Signal(int)
    state_changed = Signal(dict)     # 房间状态（host UI 用）
    chat_received = Signal(dict)     # 客户端的聊天 / 系统事件（host UI 用）
    join_requested = Signal(int)     # 关闭「自由加入」时，新玩家的加入申请（请求 id）
    report_received = Signal(dict)   # 收到玩家举报（仅房主界面可见）

    def __init__(self, room_name, port, pin="", parent=None, host_name="",
                 board=None, tags=None, settings=None):
        super().__init__(parent)
        self._name = str(room_name or "").strip()
        self._port = int(port)
        self._pin = str(pin or "")
        self._host_name = str(host_name or "").strip() or tr("kill_room_host")
        self._settings = dict(DEFAULT_ROOM_SETTINGS)
        if isinstance(settings, dict):
            for key in self._settings:
                if key in settings:
                    self._settings[key] = bool(settings[key])
        self._board = copy.deepcopy(board) if isinstance(board, dict) else None
        self._tags = clean_tags(tags)
        self._blacklist = []      # [{"name": str, "ip": str}, ...] 房间黑名单
        self._reports = []        # 房间内举报记录（仅房主可查）
        self._turn_total = 0      # 当前步骤倒计时总秒数（0 表示未计时）
        self._turn_timer = QTimer(self)
        self._turn_timer.setSingleShot(True)
        self._turn_timer.timeout.connect(self._on_turn_timeout)
        self._pending = {}        # QTcpSocket -> {"id": int, "name": str}（待房主审批）
        self._pending_seq = 0
        self._started = False
        self._vote = None          # {"id": int, "desc": str, "options": [str], "votes": {seat: choice}}
        self._vote_seq = 0
        self._game_state = None
        self._game_engine = None
        self._game_board = None
        self._game_req = None
        self._game_notes = {}      # seat -> [private notice, ...]
        self._game_events_seen = 0
        self._absent_seats = set()  # 对局中掉线 / 被踢的座位（自动跳过其行动）

        self._running = False
        self._tcp = QTcpServer(self)
        self._tcp.newConnection.connect(self._on_new_connection)
        self._udp = QUdpSocket(self)
        self._udp.readyRead.connect(self._on_udp_ready)

        self._buffers = {}      # QTcpSocket -> bytearray
        self._joined = set()    # 已通过验证的连接
        self._timers = {}       # QTcpSocket -> QTimer（握手超时）
        self._clients = {}      # QTcpSocket -> {"name": str, "seat": int}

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
    def host_name(self):
        return self._host_name

    @property
    def tags(self):
        return list(self._tags)

    @property
    def settings(self):
        return dict(self._settings)

    @property
    def board(self):
        return self._board

    @property
    def blacklist(self):
        return [dict(entry) for entry in self._blacklist]

    @property
    def is_running(self):
        return self._running

    @property
    def player_count(self):
        return len(self._joined)

    # ==================== 启动 / 停止 ====================
    def start(self):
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
        for sock in list(self._joined):
            self._send(sock, make_room_closed())
        self._running = False
        self._vote = None
        self._started = False
        self._game_state = None
        self._game_engine = None
        self._game_board = None
        self._game_req = None
        self._game_notes = {}
        self._game_events_seen = 0
        self._absent_seats = set()
        self._blacklist = []
        self._reports = []
        try:
            self._turn_timer.stop()
        except RuntimeError:
            pass
        self._turn_total = 0
        for sock in list(self._buffers.keys()):
            self._drop_client(sock)
        self._pending.clear()
        self._joined.clear()
        self._clients.clear()
        self._buffers.clear()
        self._tcp.close()
        self._udp.close()
        log.info("房间已关闭：%s（端口 %d）", self._name, self._port)
        try:
            self.clients_changed.emit(0)
        except RuntimeError:
            pass

    # ==================== 状态 / 广播 ====================
    def _seats_payload(self):
        seats = []
        for seat in range(1, 13):
            if seat == 1:
                seats.append({
                    "seat": 1,
                    "name": self._host_name,
                    "info": tr("kill_room_host_role"),
                    "occupied": True,
                })
                continue
            found = None
            for info in self._clients.values():
                if info.get("seat") == seat:
                    found = info
                    break
            if found is not None:
                seats.append({
                    "seat": seat,
                    "name": found.get("name") or tr(
                        "kill_room_guest_name", n=seat),
                    "info": tr("kill_room_player_role"),
                    "occupied": True,
                })
            else:
                seats.append({
                    "seat": seat, "name": "", "info": "", "occupied": False,
                })
        return seats

    def _eligible_vote_seats(self):
        seats = {1}
        for info in self._clients.values():
            try:
                seat = int(info.get("seat") or 0)
            except (TypeError, ValueError):
                seat = 0
            if seat > 1:
                seats.add(seat)
        return seats

    def _vote_payload(self):
        if not isinstance(self._vote, dict):
            return None
        votes = [
            {"seat": int(seat), "choice": int(choice)}
            for seat, choice in sorted(
                (self._vote.get("votes") or {}).items(),
                key=lambda kv: int(kv[0]))
        ]
        return {
            "id": int(self._vote.get("id") or 0),
            "desc": str(self._vote.get("desc") or ""),
            "options": list(self._vote.get("options") or []),
            "votes": votes,
            "total": len(self._eligible_vote_seats()),
        }

    def current_state(self):
        return {
            "name": self._name,
            "port": self._port,
            "has_pin": self.has_pin,
            "players": self.player_count,
            "tags": list(self._tags),
            "seats": self._seats_payload(),
            "settings": dict(self._settings),
            "board": self._board,
            "started": bool(self._started),
            "vote": self._vote_payload(),
            "game": self._game_public(),
            "game_private": self._game_private_for_seat(1),
        }

    def update_room_state(self, name=None, settings=None, board=None,
                          tags=None, pin=None, blacklist=None):
        if name:
            self._name = str(name).strip()[:MAX_NAME_LEN] or self._name
        if isinstance(settings, dict):
            self._settings.update(settings)
        if board is not None:
            self._board = board
        if tags is not None:
            self._tags = clean_tags(tags)
        if pin is not None:
            self._pin = str(pin)[:MAX_PIN_LEN]
        if blacklist is not None:
            self._blacklist = self._clean_blacklist(blacklist)
        self._broadcast_state()

    def set_started(self, started=True):
        """标记对局开始 / 结束，并把状态同步给全部客户端"""
        self._started = bool(started)
        self._broadcast_state()

    # ==================== 狼人杀核心对局 ====================
    def _occupied_seats(self):
        result = [(1, self._host_name)]
        for info in self._clients.values():
            try:
                seat = int(info.get("seat") or 0)
            except (TypeError, ValueError):
                seat = 0
            if seat > 1:
                result.append((
                    seat,
                    str(info.get("name") or tr(
                        "kill_room_guest_name", n=seat)),
                ))
        result.sort(key=lambda x: x[0])
        return result

    @staticmethod
    def _board_role_pool(board):
        pool = []
        for entry in (board or {}).get("roles") or []:
            if not isinstance(entry, dict):
                continue
            role = entry.get("role")
            if not isinstance(role, dict):
                continue
            try:
                count = int(entry.get("count", 0) or 0)
            except (TypeError, ValueError):
                count = 0
            for _ in range(max(0, count)):
                pool.append(copy.deepcopy(role))
        return pool

    # ==================== 黑名单 ====================
    def _clean_blacklist(self, entries):
        """规范化黑名单：按昵称 / IP 去重，最多 50 条；仅写昵称时补齐当前在线 IP"""
        result = []
        seen = set()
        for raw in entries or []:
            if isinstance(raw, str):
                raw = {"name": raw, "ip": ""}
            if not isinstance(raw, dict):
                continue
            name = str(raw.get("name") or "").strip()[:MAX_NAME_LEN]
            ip = str(raw.get("ip") or "").strip()[:64]
            if not name and not ip:
                continue
            if not ip and name:
                # 从当前在线玩家中找同名玩家补全其 IP，防止改名绕过
                for info in self._clients.values():
                    if str(info.get("name") or "") == name:
                        ip = str(info.get("ip") or "")
                        if ip:
                            break
            key = (name, ip)
            if key in seen:
                continue
            seen.add(key)
            result.append({"name": name, "ip": ip})
            if len(result) >= 50:
                break
        return result

    def _is_blacklisted(self, name, ip):
        """按昵称拉黑（同名账号一律拒绝）；仅填 IP 的条目按 IP 拒绝。

        这样同一台机器多开测试时，拉黑某个昵称不会误伤本机其它账号。
        """
        name = str(name or "").strip()
        ip = str(ip or "").strip()
        for entry in self._blacklist:
            e_name = str(entry.get("name") or "")
            e_ip = str(entry.get("ip") or "")
            if e_name:
                if name and e_name == name:
                    return True
            elif e_ip and ip and e_ip == ip:
                return True
        return False

    @staticmethod
    def _peer_ip(sock):
        try:
            addr = sock.peerAddress()
            text = addr.toString() if addr is not None else ""
            return text[7:] if text.startswith("::ffff:") else text
        except (RuntimeError, AttributeError):
            return ""

    def _game_active(self):
        state = self._game_state
        engine = self._game_engine
        return bool(
            state is not None and engine is not None
            and not engine.is_finished() and state.winner is None)

    def _game_phase_name(self):
        """当前对局阶段名（与下发给客户端的一致）"""
        state = self._game_state
        engine = self._game_engine
        if state is None or engine is None:
            return "day"
        if engine.is_finished() or state.winner is not None:
            return "game_over"
        req = self._game_req
        if req:
            return {
                "night": "night",
                "skill": "day_skill",
                "hunter": "hunter",
                "vote": "vote",
                "sheriff_signup": "sheriff",
                "sheriff_vote": "sheriff",
            }.get(req.get("type"), "day")
        return state.phase or "day"

    def _game_public(self):
        if self._game_state is None or self._game_engine is None:
            return {"started": False, "active": False, "finished": False}
        state = self._game_state
        engine = self._game_engine
        finished = bool(engine.is_finished() or state.winner is not None)
        req = None if finished else self._game_req
        phase = self._game_phase_name()
        acting = []
        if isinstance(req, dict):
            try:
                acting = [int(s) for s in (req.get("seats") or [])]
            except (TypeError, ValueError):
                acting = []
        timeout_total = 0
        timeout_left = 0.0
        if not finished and isinstance(req, dict) and self._turn_timer.isActive():
            timeout_total = int(self._turn_total)
            try:
                timeout_left = max(
                    0.0, self._turn_timer.remainingTime() / 1000.0)
            except RuntimeError:
                timeout_left = 0.0
        return {
            "started": True,
            "active": not finished,
            "finished": finished,
            "day": int(state.day),
            "phase": phase,
            "acting": acting,
            "timeout_total": timeout_total,
            "timeout_left": round(timeout_left, 2),
            "alive": [p.seat for p in state.players if p.alive],
            "dead": [
                {"seat": p.seat, "name": p.name, "role": p.role_name}
                for p in state.players if not p.alive
            ],
            "sheriff_seat": state.sheriff_seat,
            "winner": state.winner,
        }

    def _game_private_for_seat(self, seat):
        empty = {
            "role": None, "alive": False, "notices": [],
            "prompt": None, "wolf_teammates": [], "sheriff": False,
            "finished": False, "winner": None,
        }
        state = self._game_state
        if state is None:
            return empty
        try:
            seat = int(seat)
        except (TypeError, ValueError):
            return empty
        player = state.by_seat(seat)
        if player is None:
            return empty
        role = player.role if isinstance(player.role, dict) else {}
        finished = bool(
            self._game_engine is not None
            and (self._game_engine.is_finished()
                 or state.winner is not None))
        prompt = None
        req = self._game_req
        if req and not finished and seat in (req.get("seats") or []):
            prompt = copy.deepcopy(req)
        teammates = []
        if player.is_wolf:
            for other in state.players:
                if other.is_wolf and other.seat != seat:
                    teammates.append({
                        "seat": other.seat,
                        "name": other.name,
                        "alive": bool(other.alive),
                    })
        return {
            "role": {
                "name": player.role_name,
                "camp": str(role.get("camp") or ""),
                "desc": str(role.get("desc") or ""),
                "abilities": sorted(player.abilities),
            },
            "alive": bool(player.alive),
            "notices": list(self._game_notes.get(seat, []))[-6:],
            "prompt": prompt,
            "wolf_teammates": teammates,
            "is_wolf": bool(player.is_wolf),
            "sheriff": bool(state.is_sheriff(seat)),
            "finished": finished,
            "winner": state.winner,
        }

    def start_game(self, board=None):
        """按当前房间成员与板子创建 core 对局；返回 (ok, 错误文本)"""
        if not self._running:
            return False, tr("kill_game_err_not_running")
        board = board if isinstance(board, dict) else self._board
        if not board:
            return False, tr("kill_game_err_no_board")
        occupied = self._occupied_seats()
        pool = self._board_role_pool(board)
        if not pool:
            return False, tr("kill_game_err_bad_board")
        if len(pool) != len(occupied):
            return False, tr(
                "kill_game_err_players", need=len(pool), have=len(occupied))
        random.shuffle(pool)
        assignments = {}
        names = [""] * 12
        for (seat, name), role in zip(occupied, pool):
            assignments[seat] = role
            if 1 <= seat <= 12:
                names[seat - 1] = name
        try:
            state, engine = create_game(
                copy.deepcopy(board), names=names, assignments=assignments)
        except Exception as exc:
            log.exception("创建狼人杀对局失败")
            return False, tr("kill_game_err_start", detail=str(exc))
        self._game_board = copy.deepcopy(board)
        self._game_state = state
        self._game_engine = engine
        self._game_req = None
        self._game_notes = {}
        self._game_events_seen = 0
        self._absent_seats = set()
        self._started = True
        self._vote = None
        engine.start()
        board_name = str(board.get("name") or "")
        self.broadcast_system(
            tr("kill_game_banner_started", board=board_name),
            include_host_ui=True)
        self._advance_game()
        return True, ""

    def submit_game_action(self, seat, target):
        """提交 core 当前动作请求；成功返回 True 并推进到下一步"""
        engine = self._game_engine
        req = self._game_req
        if engine is None or not isinstance(req, dict):
            return False
        try:
            seat = int(seat)
        except (TypeError, ValueError):
            return False
        if seat not in (req.get("seats") or []):
            return False
        try:
            if target is not None:
                target = int(target)
        except (TypeError, ValueError):
            return False
        if not engine.submit(seat, target):
            return False
        self._advance_game()
        return True

    def _advance_game(self):
        engine = self._game_engine
        if engine is None:
            return
        self._game_req = engine.next_action()
        self._resolve_absent_actions()
        self._process_game_events()
        self._restart_turn_timer()
        self._broadcast_state()

    # ==================== 每步行动倒计时 ====================
    @staticmethod
    def _timeout_for_request(req):
        """白天放逐投票每人 15 秒，其余行动默认 30 秒"""
        if isinstance(req, dict) and req.get("type") == "vote":
            return VOTE_TIMEOUT_SEC
        return ACTION_TIMEOUT_SEC

    def _restart_turn_timer(self):
        try:
            self._turn_timer.stop()
        except RuntimeError:
            return
        req = self._game_req
        if (not self._running or not self._game_active()
                or not isinstance(req, dict) or not (req.get("seats") or [])):
            self._turn_total = 0
            return
        total = self._timeout_for_request(req)
        self._turn_total = total
        self._turn_timer.start(int(total * 1000))

    def _on_turn_timeout(self):
        """超时未行动：自动跳过（强制行动则取第一个可选目标）并进入下一步"""
        if not self._running or not self._game_active():
            return
        req = self._game_req
        if not isinstance(req, dict) or not (req.get("seats") or []):
            return
        try:
            seat = int(req["seats"][0])
        except (TypeError, ValueError):
            return
        target = None
        if not req.get("allow_skip"):
            targets = req.get("targets") or []
            target = targets[0] if targets else None
        log.info("行动超时：%s 座位 %s（%s），自动处理",
                 self._name, seat, req.get("type"))
        try:
            self.broadcast_system(
                tr("kill_game_timeout_notice", seat=seat),
                include_host_ui=True)
        except RuntimeError:
            pass
        if not self.submit_game_action(seat, target):
            self._restart_turn_timer()
            self._broadcast_state()

    def _resolve_absent_actions(self):
        """掉线 / 被踢座位轮到行动时自动跳过（强制行动则随机选一个目标），避免卡局"""
        engine = self._game_engine
        if engine is None:
            return
        guard = 0
        while self._game_active() and isinstance(self._game_req, dict) and guard < 64:
            guard += 1
            req = self._game_req
            try:
                seats = [int(s) for s in (req.get("seats") or [])]
            except (TypeError, ValueError):
                seats = []
            if not seats or not all(s in self._absent_seats for s in seats):
                break
            targets = req.get("targets") or []
            if req.get("allow_skip"):
                target = None
            elif targets:
                target = targets[0]
            else:
                break
            if not engine.submit(seats[0], target):
                break
            self._game_req = engine.next_action()

    def _process_game_events(self):
        state = self._game_state
        if state is None:
            return
        events = state.events[self._game_events_seen:]
        self._game_events_seen = len(state.events)
        public_msgs = []
        for ev in events:
            etype = ev.get("type")
            payload = ev.get("payload") or {}
            day = int(ev.get("day") or state.day)
            actor = ev.get("actor")
            target = ev.get("target")
            if etype == core_events.EVENT_PHASE_CHANGE:
                detail = payload.get("detail")
                if detail == "night_start":
                    public_msgs.append(tr("kill_game_night_start", day=day))
                elif detail == "dawn":
                    public_msgs.append(tr("kill_game_day_start", day=day))
                elif detail == "vote_start":
                    try:
                        rnd = int(payload.get("round") or 1)
                    except (TypeError, ValueError):
                        rnd = 1
                    if rnd > 1:
                        public_msgs.append(
                            tr("kill_game_revote_start", day=day))
                    else:
                        public_msgs.append(
                            tr("kill_game_vote_start", day=day))
            elif etype == core_events.EVENT_SHERIFF_START:
                public_msgs.append(tr("kill_game_sheriff_start"))
            elif etype == core_events.EVENT_SHERIFF_CANDIDATES:
                cands = payload.get("candidates") or []
                if cands:
                    public_msgs.append(tr(
                        "kill_game_sheriff_candidates",
                        seats="、".join(str(s) for s in cands)))
                else:
                    public_msgs.append(tr("kill_game_sheriff_no_candidate"))
            elif etype == core_events.EVENT_SHERIFF_PK:
                cands = payload.get("candidates") or []
                public_msgs.append(tr(
                    "kill_game_sheriff_pk",
                    seats="、".join(str(s) for s in cands)))
            elif etype == core_events.EVENT_SHERIFF_RESULT:
                if payload.get("kind") == "final":
                    sheriff = payload.get("sheriff")
                    if sheriff is not None:
                        public_msgs.append(
                            tr("kill_game_sheriff_elected", seat=sheriff))
                    else:
                        reason = str(payload.get("reason") or "")
                        key = ("kill_game_sheriff_pk_tie"
                               if reason == "pk_tie"
                               else "kill_game_sheriff_none")
                        public_msgs.append(tr(key))
            elif etype == core_events.EVENT_PLAYER_DIE:
                p = state.by_seat(target)
                role_name = p.role_name if p is not None else ""
                cause = str(payload.get("cause") or "night")
                key = {
                    "vote": "kill_game_out_vote",
                    "duel": "kill_game_out_duel",
                    "hunter": "kill_game_out_hunter",
                }.get(cause, "kill_game_out_night")
                if key == "kill_game_out_night":
                    # 夜晚出局不公开身份，保留悬念
                    public_msgs.append(tr(key, seat=target))
                else:
                    public_msgs.append(tr(key, seat=target, role=role_name))
            elif etype == core_events.EVENT_WITCH_HEAL:
                if actor is not None and target is not None:
                    self._game_notes.setdefault(int(actor), []).append(
                        tr("kill_game_witch_healed", target=target))
            elif etype == core_events.EVENT_WITCH_POISON:
                if actor is not None and target is not None:
                    self._game_notes.setdefault(int(actor), []).append(
                        tr("kill_game_witch_poisoned", target=target))
            elif etype == core_events.EVENT_GUARD_PROTECT:
                if actor is not None and target is not None:
                    self._game_notes.setdefault(int(actor), []).append(
                        tr("kill_game_guard_protected", target=target))
            elif etype == core_events.EVENT_IDIOT_FLIP:
                public_msgs.append(tr("kill_game_idiot_flip", seat=target))
            elif etype == core_events.EVENT_HUNTER_SHOOT:
                if target is None:
                    public_msgs.append(
                        tr("kill_game_hunter_skip", seat=actor))
            elif etype == core_events.EVENT_KNIGHT_DUEL:
                result = str(payload.get("result") or "")
                key = ("kill_game_knight_wolf" if result == "wolf"
                       else "kill_game_knight_good")
                public_msgs.append(tr(
                    key, actor=actor, target=target))
            elif etype == core_events.EVENT_VOTE_RESULT:
                counts = payload.get("counts") or {}
                tally = []
                for seat_key, cnt in sorted(
                        counts.items(),
                        key=lambda kv: (-float(kv[1]), str(kv[0]))):
                    try:
                        value = float(cnt)
                        shown = (int(value) if value.is_integer()
                                 else round(value, 1))
                        tally.append(tr(
                            "kill_game_vote_count_item",
                            seat=int(seat_key), count=shown))
                    except (TypeError, ValueError):
                        continue
                if tally:
                    public_msgs.append(tr(
                        "kill_game_vote_counts", votes="、".join(tally)))
                if payload.get("immune") is not None:
                    public_msgs.append(tr(
                        "kill_game_idiot_immune",
                        seat=payload.get("immune")))
                elif (payload.get("exiled") is None
                      and payload.get("flipped") is None
                      and bool(payload.get("tie"))):
                    public_msgs.append(tr("kill_game_vote_tie"))
            elif etype == core_events.EVENT_SEER_CHECK:
                if actor is not None and target is not None:
                    result = str(payload.get("result") or "")
                    key = ("kill_game_seer_wolf" if result == "wolf"
                           else "kill_game_seer_good")
                    note = tr(
                        "kill_game_seer_result",
                        target=target,
                        result=tr(key),
                    )
                    self._game_notes.setdefault(int(actor), []).append(note)
            elif etype == core_events.EVENT_GAME_OVER:
                winner = str(payload.get("winner") or state.winner or "")
                win_text = tr(
                    "runner_winner_good" if winner == "good"
                    else "runner_winner_wolf")
                lines = [tr("kill_game_over", winner=win_text)]
                for p in state.players:
                    status = tr("kill_game_alive" if p.alive
                                else "kill_game_dead")
                    lines.append(tr(
                        "kill_game_role_line",
                        seat=p.seat, name=p.name, role=p.role_name,
                        status=status))
                public_msgs.append("\n".join(lines))
        for msg in public_msgs:
            if msg:
                self.broadcast_system(msg, include_host_ui=True)

    # ==================== 房间投票 ====================
    def start_vote(self, desc, options):
        if not self._running:
            return False
        desc = str(desc or "").strip()[:200]
        opts = [str(o or "").strip()[:60] for o in (options or [])]
        opts = [o for o in opts if o][:4]
        if not desc or len(opts) < 2:
            return False
        self._vote_seq += 1
        self._vote = {
            "id": self._vote_seq,
            "desc": desc,
            "options": opts,
            "votes": {},
        }
        self._broadcast_state()
        return True

    def cast_vote(self, seat, choice):
        """提交某个座位的投票：choice=-1 表示弃票"""
        vote = self._vote
        if not isinstance(vote, dict):
            return False
        try:
            seat = int(seat)
            choice = int(choice)
        except (TypeError, ValueError):
            return False
        if seat not in self._eligible_vote_seats():
            return False
        votes = vote.get("votes") or {}
        if seat in votes:
            return False
        options = vote.get("options") or []
        if choice != -1 and not (0 <= choice < len(options)):
            return False
        votes[seat] = choice
        vote["votes"] = votes
        self._maybe_finish_vote()
        return True

    def _maybe_finish_vote(self):
        vote = self._vote
        if not isinstance(vote, dict):
            return
        eligible = self._eligible_vote_seats()
        votes = vote.get("votes") or {}
        if eligible and all(seat in votes for seat in eligible):
            self._finish_vote()
        else:
            self._broadcast_state()

    def _finish_vote(self):
        vote = self._vote
        if not isinstance(vote, dict):
            return
        self._vote = None
        options = list(vote.get("options") or [])
        counts = [0] * len(options)
        abstain = 0
        for choice in (vote.get("votes") or {}).values():
            try:
                choice = int(choice)
            except (TypeError, ValueError):
                continue
            if choice < 0:
                abstain += 1
            elif choice < len(counts):
                counts[choice] += 1
        lines = [tr("kill_vote_result_title", desc=vote.get("desc") or "")]
        for i, option in enumerate(options):
            lines.append(tr(
                "kill_vote_result_option",
                n=i + 1, option=option, count=counts[i],
            ))
        lines.append(tr("kill_vote_result_abstain", count=abstain))
        self.broadcast_system("\n".join(lines), include_host_ui=True)
        self._broadcast_state()

    def _broadcast_state(self):
        base = self.current_state()
        for sock in list(self._joined):
            info = self._clients.get(sock) or {}
            seat = int(info.get("seat") or 0)
            state = dict(base)
            state["you_seat"] = seat
            state["game_private"] = self._game_private_for_seat(seat)
            self._send(sock, make_room_state(state))
        try:
            if self._running:
                self.state_changed.emit(base)
        except RuntimeError:
            pass

    def _seat_is_wolf(self, seat):
        state = self._game_state
        if state is None:
            return False
        try:
            player = state.by_seat(int(seat))
        except (TypeError, ValueError):
            return False
        return bool(player is not None and player.is_wolf)

    def _broadcast_chat(self, msg, include_sender=True):
        channel = str(msg.get("channel") or "public")
        for sock in list(self._joined):
            if channel == "wolf":
                info = self._clients.get(sock) or {}
                if not self._seat_is_wolf(info.get("seat")):
                    continue
            self._send(sock, msg)

    # ---------- 聊天权限：夜晚禁言 / 狼人频道 / 出局禁言 ----------
    def _check_chat_allowed(self, seat, channel):
        """返回 None 表示允许发言，否则返回拒绝原因码"""
        if not self._settings.get("allow_chat", True):
            return "disabled"
        channel = str(channel or "public")
        try:
            seat = int(seat)
        except (TypeError, ValueError):
            return "dead"
        if channel not in ("public", "wolf"):
            return "channel"
        state = self._game_state
        active = self._game_active()
        if not active:
            # 非对局中（未开始 / 已结束）只允许公共频道
            return None if channel == "public" else "wolf_channel"
        player = state.by_seat(seat)
        if player is None or not player.alive:
            return "dead"
        phase = self._game_phase_name()
        if channel == "wolf":
            if not player.is_wolf:
                return "not_wolf"
            if phase != "night":
                return "wolf_channel"
            return None
        if phase == "night":
            return "night"
        return None

    def _host_can_see_channel(self, channel):
        """房主界面是否应看到某频道消息（狼人频道仅房主座位是狼人时可见）"""
        if channel != "wolf":
            return True
        return self._seat_is_wolf(1)

    def send_chat(self, seat, text, channel="public", name="", kind="text"):
        """玩家发言 / 发表情（房主座位 1 与客户端共用）：

        成功返回 (True, "")，失败返回 (False, 原因码)
        kind: "text" 普通文本 / "sticker" 表情（发送时按大图显示）
        """
        text = str(text or "").strip()[:MAX_CHAT_LEN]
        if not text:
            return False, "empty"
        channel = str(channel or "public")
        code = self._check_chat_allowed(seat, channel)
        if code:
            return False, code
        if not name:
            for info in self._clients.values():
                try:
                    if int(info.get("seat") or 0) == int(seat):
                        name = str(info.get("name") or "")
                        break
                except (TypeError, ValueError):
                    continue
        name = name or tr("kill_room_guest_name", n=int(seat))
        msg = make_chat_message(
            text, name=name, seat=int(seat), channel=channel,
            time_text=datetime.now().strftime("%H:%M"), kind=kind)
        self._broadcast_chat(msg)
        if self._host_can_see_channel(channel):
            try:
                self.chat_received.emit(msg)
            except RuntimeError:
                pass
        return True, ""

    # ==================== 玩家举报 ====================
    REPORT_REASONS = ("cheat", "profanity", "afk", "grief", "other")

    def submit_report(self, reporter_seat, target, reason, detail=""):
        """记录一条举报：仅通知房主界面；举报方由调用处单独回执"""
        if not self._running:
            return False, None
        try:
            reporter_seat = int(reporter_seat)
            target = int(target)
        except (TypeError, ValueError):
            return False, None
        names = dict(self._occupied_seats())
        if reporter_seat not in names or target not in names:
            return False, None
        if target == reporter_seat:
            return False, None
        reason = str(reason or "other")
        if reason not in self.REPORT_REASONS:
            reason = "other"
        detail = str(detail or "").strip()[:100]
        report = {
            "reporter_seat": reporter_seat,
            "reporter_name": names.get(reporter_seat, ""),
            "target_seat": target,
            "target_name": names.get(target, ""),
            "reason": reason,
            "detail": detail,
            "time": datetime.now().strftime("%H:%M"),
        }
        self._reports.append(report)
        if len(self._reports) > 100:
            self._reports = self._reports[-100:]
        log.info("收到举报：%s 举报 %s（%s）",
                 report["reporter_name"], report["target_name"], reason)
        try:
            self.report_received.emit(dict(report))
        except RuntimeError:
            pass
        return True, dict(report)

    @property
    def reports(self):
        return [dict(r) for r in self._reports]

    def broadcast_system(self, text, include_host_ui=False):
        text = str(text or "").strip()[:MAX_CHAT_LEN]
        if not text:
            return
        msg = make_chat_message(
            text, system=True, time_text=datetime.now().strftime("%H:%M"))
        self._broadcast_chat(msg)
        if include_host_ui:
            try:
                self.chat_received.emit(msg)
            except RuntimeError:
                pass

    def kick_seat(self, seat):
        seat = int(seat or 0)
        if seat <= 1:
            return False
        target = None
        for sock, info in list(self._clients.items()):
            if info.get("seat") == seat:
                target = sock
                break
        if target is None:
            return False
        info = self._clients.get(target) or {}
        name = info.get("name") or tr("kill_room_guest_name", n=seat)
        self._send(target, make_kicked("kicked by host"))
        try:
            target.blockSignals(True)
            target.abort()
        except RuntimeError:
            pass
        try:
            self._on_client_leave(target, info, reason="kicked", name=name)
        except RuntimeError:
            pass
        return True

    def _on_client_leave(self, sock, info, reason="left", name=""):
        self._stop_timer(sock)
        self._buffers.pop(sock, None)
        self._joined.discard(sock)
        self._clients.pop(sock, None)
        try:
            sock.deleteLater()
        except RuntimeError:
            pass
        if name:
            try:
                key = ("kill_room_kicked_notice" if reason == "kicked"
                       else "kill_room_leave_notice")
                self.broadcast_system(tr(key, name=name), include_host_ui=True)
            except RuntimeError:
                pass
        try:
            self.clients_changed.emit(len(self._joined))
            seat = int(info.get("seat") or 0)
            if seat > 1 and self._game_active():
                # 对局中离开：登记为缺席座位，轮到其行动时自动跳过
                self._absent_seats.add(seat)
                self._resolve_absent_actions()
                self._process_game_events()
                self._restart_turn_timer()
            if isinstance(self._vote, dict):
                (self._vote.get("votes") or {}).pop(seat, None)
                self._maybe_finish_vote()
            else:
                self._broadcast_state()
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
            if not self._settings.get("allow_search", True):
                continue
            board = self._board if isinstance(self._board, dict) else {}
            reply = make_room_info(
                self._name, self._port, self.has_pin,
                self.player_count, nonce=str(msg.get("nonce") or ""),
                tags=self._tags,
                board_name=str(board.get("name") or ""),
                allow_mic=self._settings.get("allow_mic", True),
                allow_free_join=self._settings.get("allow_free_join", True),
            )
            self._udp.writeDatagram(encode_message(reply), host, host_port)

    # ==================== TCP 连接 ====================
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
        try:
            fn(*args)
        except RuntimeError:
            pass

    def _send(self, sock, msg):
        try:
            sock.write(encode_message(msg))
            sock.flush()
        except RuntimeError:
            pass

    def _free_seat(self):
        used = {int(i.get("seat") or 0) for i in self._clients.values()}
        for seat in range(2, 13):
            if seat not in used:
                return seat
        return None

    def _on_client_ready(self, sock):
        buf = self._buffers.get(sock)
        if buf is None:
            return
        buf.extend(bytes(sock.readAll()))
        for msg in split_messages(buf):
            self._handle_message(sock, msg)

    def _handle_message(self, sock, msg):
        mtype = msg.get("type")
        if mtype == "join":
            if sock in self._joined or sock in self._pending:
                return
            if msg.get("version") != PROTOCOL_VERSION:
                self._reject(sock, "version", "protocol version mismatch")
                return
            raw_name = str(msg.get("name") or "").strip()[:MAX_NAME_LEN]
            if raw_name == tr("kill_room_default_player"):
                raw_name = ""
            if self._is_blacklisted(raw_name, self._peer_ip(sock)):
                log.info("加入被拒绝（黑名单）：%s（%s）",
                         self._name, raw_name or self._peer_ip(sock))
                self._reject(sock, "blacklisted", "you are blacklisted")
                return
            provided = str(msg.get("pin") or "")
            if self._pin and provided != self._pin:
                log.info("加入被拒绝（PIN 错误）")
                self._reject(sock, "wrong_pin", "wrong room pin")
                return
            if not self._settings.get("allow_mid_join", True) and self._joined:
                self._reject(sock, "full", "late join disabled")
                return
            seat = self._free_seat()
            if seat is None:
                self._reject(sock, "full", "room is full")
                return
            name = str(msg.get("name") or "").strip()[:MAX_NAME_LEN]
            if not name or name == tr("kill_room_default_player"):
                name = tr("kill_room_guest_name", n=seat)
            if not self._settings.get("allow_free_join", True):
                # 关闭自由加入：先挂起，等房主在界面上同意
                self._stop_timer(sock)
                self._pending_seq += 1
                req_id = self._pending_seq
                self._pending[sock] = {"id": req_id, "name": name}
                self._send(sock, make_join_pending())
                log.info("加入申请待房主确认：%s（%s）", self._name, name)
                try:
                    self.join_requested.emit(req_id)
                except RuntimeError:
                    pass
                return
            self._complete_join(sock, name, seat)
            return

        if sock not in self._joined:
            self._reject(sock, "bad_request", "join required")
            return

        if mtype == "chat":
            info = self._clients.get(sock) or {}
            seat = int(info.get("seat") or 0)
            name = info.get("name") or ""
            text = str(msg.get("text") or "").strip()[:MAX_CHAT_LEN]
            channel = str(msg.get("channel") or "public")
            kind = str(msg.get("kind") or "text")
            ok, code = self.send_chat(
                seat, text, channel, name=name, kind=kind)
            if not ok and code and code != "empty":
                self._send(sock, make_chat_reject(code))
            return

        if mtype == "report":
            info = self._clients.get(sock) or {}
            seat = int(info.get("seat") or 0)
            ok, _report = self.submit_report(
                seat, msg.get("target"), msg.get("reason"), msg.get("detail"))
            if ok:
                self._send(sock, make_report_ack(
                    int(msg.get("target") or 0),
                    str(msg.get("reason") or "other"), True))
            return

        if mtype == "vote":
            info = self._clients.get(sock) or {}
            seat = int(info.get("seat") or 0)
            self.cast_vote(seat, msg.get("choice", -1))
            return

        if mtype == "game_action":
            info = self._clients.get(sock) or {}
            seat = int(info.get("seat") or 0)
            self.submit_game_action(seat, msg.get("target"))
            return

    def _complete_join(self, sock, name, seat):
        """通过所有校验后把连接加入房间并广播状态"""
        self._joined.add(sock)
        self._clients[sock] = {
            "name": name, "seat": seat, "ip": self._peer_ip(sock)}
        self._stop_timer(sock)
        board = self._board if isinstance(self._board, dict) else {}
        room = {
            "name": self._name,
            "port": self._port,
            "has_pin": self.has_pin,
            "players": len(self._joined),
            "tags": list(self._tags),
            "board": str(board.get("name") or ""),
        }
        self._send(sock, make_join_ok(room))
        log.info("玩家加入房间：%s（%s，座位 %d，当前 %d 人）",
                 self._name, name, seat, len(self._joined))
        try:
            self.clients_changed.emit(len(self._joined))
        except RuntimeError:
            pass
        self.broadcast_system(
            tr("kill_room_join_notice", name=name), include_host_ui=True)
        self._broadcast_state()

    # ==================== 加入申请审批 ====================
    def pending_name(self, req_id):
        """按请求 id 返回待审批玩家昵称；不存在返回 None"""
        try:
            req_id = int(req_id)
        except (TypeError, ValueError):
            return None
        for info in self._pending.values():
            if int(info.get("id") or 0) == req_id:
                return str(info.get("name") or "")
        return None

    def answer_join_request(self, req_id, allow):
        """房主处理加入申请：allow=True 同意加入，False 拒绝"""
        try:
            req_id = int(req_id)
        except (TypeError, ValueError):
            return False
        target = None
        info = {}
        for sock, entry in list(self._pending.items()):
            if int(entry.get("id") or 0) == req_id:
                target = sock
                info = entry
                break
        if target is None:
            return False
        self._pending.pop(target, None)
        if not self._running or target not in self._buffers:
            self._drop_client(target)
            return False
        name = str(info.get("name") or "")
        if not allow:
            log.info("房主拒绝了加入申请：%s（%s）", self._name, name)
            self._reject(target, "rejected", "host rejected")
            return True
        seat = self._free_seat()
        if seat is None:
            self._reject(target, "full", "room is full")
            return False
        if not name:
            name = tr("kill_room_guest_name", n=seat)
        self._complete_join(target, name, seat)
        return True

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
        self._pending.pop(sock, None)
        self._buffers.pop(sock, None)
        self._joined.discard(sock)
        self._clients.pop(sock, None)
        try:
            sock.blockSignals(True)
            sock.abort()
            sock.deleteLater()
        except RuntimeError:
            pass

    def _on_client_disconnected(self, sock):
        was_joined = sock in self._joined
        info = self._clients.get(sock) or {}
        if was_joined:
            name = info.get("name") or tr(
                "kill_room_guest_name", n=int(info.get("seat") or 0))
            log.info("玩家离开房间：%s（%s，剩余 %d 人）",
                     self._name, name, max(0, len(self._joined) - 1))
            self._on_client_leave(sock, info, reason="left", name=name)
        else:
            self._pending.pop(sock, None)
            self._stop_timer(sock)
            self._buffers.pop(sock, None)
            try:
                sock.deleteLater()
            except RuntimeError:
                pass
