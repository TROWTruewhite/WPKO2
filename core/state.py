# -*- coding: utf-8 -*-
"""
游戏状态

Player     单个座位
GameState  整局状态

State 只持有数据，不做流程控制。流程控制在 engine.py。
"""

import copy
import random

from .roles import (
    infer_abilities, is_wolf, get_params, board_role_overrides,
)
from .rules import normalize_rules


class Player:
    """一个座位"""

    __slots__ = (
        "seat", "name", "role", "alive", "abilities", "usage", "can_vote",
        "overrides",
    )

    def __init__(self, seat, name, role, overrides=None):
        self.seat = int(seat)
        self.name = name or f"玩家{seat}"
        self.role = copy.deepcopy(role) if role else {}
        self.alive = True
        self.abilities = infer_abilities(self.role)
        # 技能已使用次数：{ability: n}，由 engine 在真正生效时累加
        self.usage = {}
        # 投票权（白痴翻牌后会失去投票权）
        self.can_vote = True
        # 板子对该角色特性的覆盖：{ability: {param: value}}
        self.overrides = copy.deepcopy(overrides) if isinstance(
            overrides, dict) else {}

    @property
    def is_wolf(self):
        return is_wolf(self.role)

    @property
    def role_name(self):
        return self.role.get("name", "")

    def has(self, ability):
        return ability in self.abilities

    def used(self, ability):
        """该技能已经用了几次"""
        return int(self.usage.get(ability, 0))

    def params(self, ability, key=None, default=None):
        """读该玩家的技能参数（角色 params ← 板子 overrides 覆盖）"""
        return get_params(self.role, ability, key, default,
                          overrides=self.overrides)

    def remaining(self, ability):
        """该技能还剩几次；没声明 uses 的技能返回 None（不限次）"""
        total = self.params(ability, "uses")
        if total is None:
            return None
        try:
            total = int(total)
        except (TypeError, ValueError):
            return None
        return max(0, total - self.used(ability))

    def consume(self, ability):
        """记一次使用"""
        self.usage[ability] = self.used(ability) + 1

    def to_dict(self):
        return {
            "seat": self.seat,
            "name": self.name,
            "role": copy.deepcopy(self.role),
            "abilities": sorted(self.abilities),
            "alive": self.alive,
            "usage": dict(self.usage),
            "can_vote": bool(self.can_vote),
            "overrides": copy.deepcopy(self.overrides),
        }

    def __repr__(self):
        return (
            f"<Player {self.seat} {self.name} {self.role_name}"
            f" {'活' if self.alive else '死'}>"
        )


class GameState:
    """整局状态"""

    def __init__(self, players, board=None):
        self.players = list(players)
        self.board = copy.deepcopy(board) if board else {}
        # 规则：默认值 + 板子（模组）rules 覆盖
        self.rules = normalize_rules(
            self.board.get("rules") if isinstance(self.board, dict) else None)

        self.day = 1
        self.phase = None
        self.winner = None
        self.sheriff_seat = None   # 当前警长座位（None 表示无警长）

        self.events = []

        # 夜晚临时状态：每进入夜晚清空
        # 列表字段支持同一技能有多名持有者（如两名女巫 / 两名守卫）
        self.night_state = {
            "wolf_targets": [],
            "seer_target": None,
            "heal_targets": [],
            "heal_actors": [],          # 本晚用过解药的座位（同夜禁双开用）
            "poison_targets": [],
            "guard_targets": [],
            "guard_actors": {},         # seat -> 本晚守护目标（挡毒用）
            "last_guard_targets": {},   # seat -> 上一晚守护目标（跨夜保留）
            "heal_target": None,
            "poison_target": None,
            "guard_target": None,
            "last_guard_target": None,
        }

        # 投票临时状态：每进入投票清空
        self.vote_state = {
            "votes": {},
        }

        # 待处理的猎人开枪队列
        self.hunter_queue = []

    # ---------- 座位查询 ----------
    def by_seat(self, seat):
        for p in self.players:
            if p.seat == seat:
                return p
        return None

    def is_sheriff(self, seat):
        return self.sheriff_seat is not None and int(seat) == int(self.sheriff_seat)

    def sheriff_player(self):
        if self.sheriff_seat is None:
            return None
        p = self.by_seat(self.sheriff_seat)
        return p if p is not None and p.alive else None

    def alive_players(self):
        return [p for p in self.players if p.alive]

    def alive_wolves(self):
        return [p for p in self.alive_players() if p.is_wolf]

    def alive_goods(self):
        return [p for p in self.alive_players() if not p.is_wolf]

    def wolves(self):
        return [p for p in self.players if p.is_wolf]

    def goods(self):
        return [p for p in self.players if not p.is_wolf]

    # ---------- 事件 ----------
    def push_event(self, event):
        self.events.append(event)

    # ---------- 夜/昼切换时重置 ----------
    def reset_night_state(self):
        last_guard = self.night_state.get("last_guard_target")
        last_guard_map = dict(self.night_state.get("last_guard_targets") or {})
        self.night_state = {
            "wolf_targets": [],
            "seer_target": None,
            "heal_targets": [],
            "heal_actors": [],
            "poison_targets": [],
            "guard_targets": [],
            "guard_actors": {},
            "last_guard_targets": last_guard_map,
            "heal_target": None,
            "poison_target": None,
            "guard_target": None,
            "last_guard_target": last_guard,
        }

    def reset_vote_state(self):
        self.vote_state = {"votes": {}}


# ==================== 从板子发牌 ====================
def build_players_from_board(board, names=None, seed=None, assignments=None):
    """
    从板子发牌

    参数：
        board: CON 导出的板子 dict
        names: 可选，按座位号给出玩家名，长度不足时用「玩家N」补
        seed:  可选，固定随机种子便于测试
        assignments: 可选，{座位号: 角色 dict}（记录模式下手动分发的身份）；
                     提供时不再随机洗牌，且必须覆盖板子的全部座位，
                     否则抛 ValueError

    返回：
        已洗牌、已分配座位号的 [Player, ...]
    """
    rng = random.Random(seed)

    role_pool = []
    for entry in board.get("roles", []) or []:
        role = entry.get("role")
        if not isinstance(role, dict):
            continue
        try:
            cnt = int(entry.get("count", 0))
        except (TypeError, ValueError):
            cnt = 0
        for _ in range(max(0, cnt)):
            role_pool.append(copy.deepcopy(role))

    def _name_for(seat):
        if names and 0 <= seat - 1 < len(names):
            return (names[seat - 1] or "").strip()
        return ""

    if assignments is not None:
        players = []
        for raw_seat, role in sorted(assignments.items()):
            try:
                seat = int(raw_seat)
            except (TypeError, ValueError):
                continue
            if isinstance(role, str):
                role = next(
                    (r for r in role_pool if r.get("name") == role), None)
            if seat <= 0 or not isinstance(role, dict):
                continue
            players.append(Player(
                seat, _name_for(seat), role,
                overrides=board_role_overrides(board, role),
            ))
        if len(players) != len(role_pool):
            raise ValueError(
                f"身份分发数量不匹配：需要 {len(role_pool)} 个座位，"
                f"实际 {len(players)} 个")
        return players

    rng.shuffle(role_pool)

    players = []
    for i, role in enumerate(role_pool):
        seat = i + 1
        players.append(Player(
            seat, _name_for(seat), role,
            overrides=board_role_overrides(board, role),
        ))

    return players