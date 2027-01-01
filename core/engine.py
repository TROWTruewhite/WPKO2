# -*- coding: utf-8 -*-
"""
游戏引擎

对外接口：
    engine = GameEngine(state)
    engine.start()

    while True:
        req = engine.next_action()
        if req is None:
            break
        # 根据 req 渲染 UI，用户选择后：
        engine.submit(seat, target)

    engine.is_finished()      # True 表示分胜负
    state.events              # 完整事件流

动作请求 req 结构：
    {
        "type":     "night" | "hunter" | "vote",
        "ability":  技能常量（vote 为 None）,
        "team":     bool          # night: 是否团队技能
        "seats":    [int, ...]    # 允许提交的座位
        "targets":  [int, ...]    # 可选目标
        "allow_skip": bool
        "role_name": str          # 技能来源角色名
        "day":      int
        "phase":    "night" | "hunter" | "vote"
    }

submit 校验：
    seat 必须在 req["seats"]
    target 必须在 req["targets"] 或 None（skip）
"""

import random
from collections import deque

from .events import (
    EVENT_GAME_START, EVENT_PHASE_CHANGE, EVENT_PLAYER_DIE,
    EVENT_WOLF_KILL, EVENT_SEER_CHECK, EVENT_WITCH_HEAL,
    EVENT_WITCH_POISON, EVENT_GUARD_PROTECT, EVENT_HUNTER_SHOOT,
    EVENT_IDIOT_FLIP, EVENT_KNIGHT_DUEL,
    EVENT_VOTE_CAST, EVENT_VOTE_RESULT,
    EVENT_SHERIFF_START, EVENT_SHERIFF_CANDIDATES,
    EVENT_SHERIFF_VOTE_START, EVENT_SHERIFF_VOTE_CAST,
    EVENT_SHERIFF_PK, EVENT_SHERIFF_RESULT, EVENT_SHERIFF_REMOVED,
    PHASE_NIGHT, PHASE_DAY, PHASE_HUNTER, PHASE_SKILL, PHASE_VOTE,
    PHASE_SHERIFF, make_event,
)
from .roles import (
    ABILITY_WOLF_KILL, ABILITY_SEER_CHECK,
    ABILITY_WITCH_HEAL, ABILITY_WITCH_POISON,
    ABILITY_GUARD_PROTECT, ABILITY_HUNTER_SHOOT,
    ABILITY_IDIOT_FLIP, ABILITY_KNIGHT_DUEL,
    DAY_ACTION_ABILITIES,
    extract_night_order, get_character_id,
)
from .rules import (
    get_vote_rules, get_sheriff_rules, TIE_MODE_RANDOM, TIE_MODE_REVOTE,
)
from .win import check_win, apply_win


class GameEngine:
    """游戏状态机"""

    def __init__(self, state):
        self.state = state
        self._night_order = extract_night_order(state.board)

        self._started = False
        self._finished = False
        self._phase = None              # 引擎阶段：night / vote / ...
        self._pending = None            # 当前等待提交的请求

        # 夜晚状态
        self._night_index = 0
        self._night_pending = deque()
        self._night_current = None
        self._night_repeat_left = 0     # 团队技能本晚还能重复几次（per_night）

        # 猎人
        self._hunter_queue = deque()

        # 白天主动技能（骑士决斗等）
        self._day_queue = []
        self._day_index = 0
        self._skip_vote_today = False

        # 投票状态
        self._vote_order = []
        self._vote_index = 0
        self._vote_round = 1
        self._vote_candidates = None    # 平票重投时只允许投这些座位

        # 警长竞选状态
        self._sheriff_done = False
        self._sheriff_stage = None      # signup / vote / pk_vote / done
        self._sheriff_order = []
        self._sheriff_index = 0
        self._sheriff_candidates = []
        self._sheriff_pk = []
        self._sheriff_targets = []
        self._sheriff_votes = {}
        self._sheriff_round = 1

        # 平票随机出局用的随机源（测试可替换为固定种子）
        self._rng = random.Random()

    # ==================== 对外 ====================
    def start(self):
        if self._started:
            return
        self._started = True

        self.state.push_event(make_event(
            EVENT_GAME_START,
            self.state.day,
            PHASE_NIGHT,
            payload={
                "players": [p.to_dict() for p in self.state.players],
                "board": self.state.board,
                "night_order": list(self._night_order),
            },
        ))
        self._begin_night()

    def is_finished(self):
        return self._finished

    def phase_snapshot(self):
        """
        当前阶段的行动队列（给界面展示“剩余行动”用）。

        返回：
            {
                "phase": "night" | "vote" | "hunter",
                "day": int,
                "remaining": int,
                "slots": [{"label": str, "status": "done"|"current"|"pending"}],
            }
            未开始 / 已结束返回 None
        """
        if not self._started or self._finished or self._phase is None:
            return None

        day = self.state.day

        if self._phase == "night":
            slots = []
            for i, entry in enumerate(self._night_order):
                if i < self._night_index:
                    status = "done"
                elif i == self._night_index:
                    status = "current"
                elif self._eligible_seats(
                        entry["ability"],
                        None if entry.get("team") else entry.get("role_id")):
                    status = "pending"
                else:
                    # 该技能本晚无人可用（角色已出局等）→ 不会产生行动
                    status = "skip"
                slots.append({
                    "label": entry["role_name"],
                    "status": status,
                })
            remaining = sum(
                1 for s in slots if s["status"] in ("current", "pending"))
            return {"phase": "night", "day": day,
                    "remaining": remaining, "slots": slots}

        if self._phase == "vote":
            slots = []
            for i, seat in enumerate(self._vote_order):
                if i < self._vote_index:
                    status = "done"
                elif i == self._vote_index:
                    status = "current"
                else:
                    status = "pending"
                slots.append({"label": str(seat), "status": status})
            remaining = sum(
                1 for s in slots if s["status"] != "done")
            return {"phase": "vote", "day": day,
                    "remaining": remaining, "slots": slots}

        if self._phase == "sheriff":
            slots = []
            for i, seat in enumerate(self._sheriff_order):
                status = "done" if i < self._sheriff_index else (
                    "current" if i == self._sheriff_index else "pending")
                slots.append({"label": str(seat), "status": status})
            remaining = sum(
                1 for s in slots if s["status"] != "done")
            return {"phase": "sheriff", "day": day,
                    "remaining": remaining, "slots": slots}

        if self._hunter_queue:
            slots = [
                {"label": str(q["seat"]), "status": "current"}
                for q in self._hunter_queue
            ]
            return {"phase": "hunter", "day": day,
                    "remaining": len(slots), "slots": slots}

        if self._phase == "day_skill":
            slots = []
            for i, entry in enumerate(self._day_queue):
                if i < self._day_index:
                    status = "done"
                elif i == self._day_index:
                    status = "current"
                else:
                    p = self.state.by_seat(entry["seat"])
                    rem = p.remaining(entry["ability"]) if p else 0
                    status = "pending" if (p and p.alive
                                           and (rem is None or rem > 0)) \
                        else "skip"
                slots.append({
                    "label": entry.get("role_name") or entry["ability"],
                    "status": status,
                })
            remaining = sum(
                1 for s in slots if s["status"] in ("current", "pending"))
            return {"phase": "skill", "day": day,
                    "remaining": remaining, "slots": slots}

        return None

    def next_action(self):
        """返回下一个动作请求；返回 None 表示游戏结束"""
        if self._pending is not None:
            return self._pending

        while True:
            # 对局已经分出胜负时不再处理任何行动（包括已入队的猎人开枪）
            if self._finished or not self._started:
                return None

            # 猎人优先
            if self._hunter_queue:
                self._pending = self._make_hunter_request()
                return self._pending

            if self._phase == "night":
                req = self._next_night_action()
                if req is None:
                    self._settle_night()
                    if self._finished:
                        return None
                    if self._should_elect_sheriff():
                        self._begin_sheriff_election()
                    else:
                        self._start_day_skills()
                    continue
                self._pending = req
                return req

            if self._phase == "sheriff":
                req = self._next_sheriff_action()
                if req is None:
                    self._start_day_skills()
                    continue
                self._pending = req
                return req

            if self._phase == "day_skill":
                if self._hunter_queue:
                    continue  # 由循环顶部处理
                req = self._next_day_skill_action()
                if req is None:
                    if self._skip_vote_today:
                        self._skip_vote_today = False
                        self.state.day += 1
                        self._begin_night()
                    else:
                        self._begin_vote()
                        self._phase = "vote"
                    continue
                self._pending = req
                return req

            if self._phase == "vote":
                req = self._next_vote_action()
                if req is None:
                    self._settle_vote()
                    if self._finished:
                        return None
                    # 平票重投时 _settle_vote 会重新进入 vote 阶段
                    continue
                self._pending = req
                return req

            if self._phase == "next_day_or_hunter":
                if self._hunter_queue:
                    continue
                self.state.day += 1
                self._begin_night()
                continue

            return None

    def submit(self, seat, target):
        """提交当前动作；成功返回 True，失败返回 False"""
        p = self._pending
        if p is None:
            return False
        if seat not in p["seats"]:
            return False
        if target is not None and target not in p["targets"]:
            return False
        if target is None and not p["allow_skip"]:
            return False

        kind = p["type"]

        if kind == "night":
            self._apply_night_action(seat, p["ability"], target)
            # 只移除真正提交动作的座位：同技能多名持有者时，
            # 不能用 popleft 误删排在前面但尚未行动的座位
            if seat in self._night_pending:
                self._night_pending.remove(seat)
            elif self._night_pending:
                self._night_pending.popleft()
            if not self._night_pending:
                # 狼人每晚固定只能开一刀（同一技能的狼人共享一个行动槽）；
                # 拥有不同击杀技能的狼人会在夜晚顺序中各自占槽。
                self._night_index += 1
            self._pending = None
            return True

        if kind == "skill":
            if target is not None:
                self._apply_day_skill(seat, p["ability"], target)
            # 跳过不消耗技能次数，下次白天仍可发动
            self._day_index += 1
            self._pending = None
            return True

        if kind == "hunter":
            self._apply_hunter_action(seat, target)
            self._hunter_queue.popleft()
            self._pending = None
            return True

        if kind == "vote":
            self.state.vote_state["votes"][seat] = target
            self.state.push_event(make_event(
                EVENT_VOTE_CAST,
                self.state.day,
                PHASE_VOTE,
                actor=seat, target=target,
            ))
            self._vote_index += 1
            self._pending = None
            return True

        if kind == "sheriff_signup":
            if target is not None:
                self._sheriff_candidates.append(seat)
            self._sheriff_index += 1
            self._pending = None
            return True

        if kind == "sheriff_vote":
            self._sheriff_votes[seat] = target
            self.state.push_event(make_event(
                EVENT_SHERIFF_VOTE_CAST,
                self.state.day, PHASE_SHERIFF,
                actor=seat, target=target,
                payload={"round": self._sheriff_round},
            ))
            self._sheriff_index += 1
            self._pending = None
            return True

        return False

    # ==================== 警长竞选 ====================
    def _should_elect_sheriff(self):
        if self._sheriff_done or self.state.day != 1:
            return False
        rules = get_sheriff_rules(self.state.rules)
        return bool(rules.get("enabled", False))

    def _begin_sheriff_election(self):
        self._phase = "sheriff"
        self.state.phase = PHASE_SHERIFF
        self._sheriff_candidates = []
        self._sheriff_pk = []
        self._sheriff_votes = {}
        self._sheriff_round = 1
        self._sheriff_stage = "signup"
        self._sheriff_index = 0
        self._sheriff_order = sorted(
            p.seat for p in self.state.alive_players())
        self._sheriff_targets = []
        self.state.push_event(make_event(
            EVENT_PHASE_CHANGE, self.state.day, PHASE_SHERIFF,
            payload={"detail": "sheriff_start"},
        ))
        self.state.push_event(make_event(
            EVENT_SHERIFF_START, self.state.day, PHASE_SHERIFF,
            payload={"seats": list(self._sheriff_order)},
        ))

    def _next_sheriff_action(self):
        while True:
            if self._sheriff_stage == "done":
                return None

            if self._sheriff_stage == "signup":
                while self._sheriff_index < len(self._sheriff_order):
                    seat = self._sheriff_order[self._sheriff_index]
                    player = self.state.by_seat(seat)
                    if player is None or not player.alive:
                        self._sheriff_index += 1
                        continue
                    return {
                        "type": "sheriff_signup",
                        "ability": None,
                        "team": False,
                        "seats": [seat],
                        "targets": [seat],
                        "allow_skip": True,
                        "role_name": "",
                        "day": self.state.day,
                        "phase": "sheriff",
                        "step": "signup",
                    }
                self._after_sheriff_signup()
                continue

            if self._sheriff_stage in ("vote", "pk_vote"):
                allow_abstain = bool(
                    self._vote_rules().get("allow_abstain", True))
                while self._sheriff_index < len(self._sheriff_order):
                    seat = self._sheriff_order[self._sheriff_index]
                    voter = self.state.by_seat(seat)
                    if (voter is None or not voter.alive
                            or not voter.can_vote):
                        self._sheriff_index += 1
                        continue
                    targets = [
                        s for s in self._sheriff_targets
                        if (self.state.by_seat(s) is not None
                            and self.state.by_seat(s).alive)
                    ]
                    if not targets:
                        self._sheriff_index += 1
                        continue
                    return {
                        "type": "sheriff_vote",
                        "ability": None,
                        "team": False,
                        "seats": [seat],
                        "targets": targets,
                        "allow_skip": allow_abstain or not targets,
                        "role_name": "",
                        "day": self.state.day,
                        "phase": "sheriff",
                        "step": self._sheriff_stage,
                        "round": self._sheriff_round,
                        "pk": self._sheriff_stage == "pk_vote",
                    }
                self._settle_sheriff_votes()
                continue

            return None

    def _after_sheriff_signup(self):
        candidates = sorted(set(self._sheriff_candidates))
        self.state.push_event(make_event(
            EVENT_SHERIFF_CANDIDATES, self.state.day, PHASE_SHERIFF,
            payload={"candidates": candidates},
        ))
        if not candidates:
            self._finish_sheriff(None, "no_candidate")
            return
        if len(candidates) == 1:
            self._finish_sheriff(candidates[0], "single_candidate")
            return
        self._begin_sheriff_vote(candidates, round_no=1)

    def _begin_sheriff_vote(self, candidates, round_no):
        candidates = sorted(set(candidates))
        self._sheriff_round = round_no
        if round_no == 1:
            self._sheriff_stage = "vote"
            excluded = set(candidates)   # 上警玩家不参与警长投票
        else:
            self._sheriff_stage = "pk_vote"
            # PK 后仅台下玩家可投票（PK 台上的候选人不投票）
            excluded = set(candidates)
        self._sheriff_targets = candidates
        self._sheriff_order = sorted(
            p.seat for p in self.state.alive_players()
            if p.can_vote and p.seat not in excluded
        )
        self._sheriff_index = 0
        self._sheriff_votes = {}
        self.state.push_event(make_event(
            EVENT_SHERIFF_VOTE_START, self.state.day, PHASE_SHERIFF,
            payload={"round": round_no, "candidates": candidates,
                     "voters": list(self._sheriff_order)},
        ))

    def _begin_sheriff_pk(self, tied):
        self._sheriff_pk = sorted(set(tied))
        self.state.push_event(make_event(
            EVENT_SHERIFF_PK, self.state.day, PHASE_SHERIFF,
            payload={"candidates": list(self._sheriff_pk)},
        ))
        self._begin_sheriff_vote(self._sheriff_pk, round_no=2)

    def _settle_sheriff_votes(self):
        counts = {}
        for voter, target in self._sheriff_votes.items():
            if target is None:
                continue
            counts[target] = counts.get(target, 0) + 1
        top = []
        if counts:
            max_v = max(counts.values())
            top = sorted(seat for seat, cnt in counts.items()
                         if cnt == max_v)
        self.state.push_event(make_event(
            EVENT_SHERIFF_RESULT, self.state.day, PHASE_SHERIFF,
            payload={"kind": "round", "round": self._sheriff_round,
                     "counts": {str(k): v for k, v in counts.items()},
                     "votes": {str(k): v for k, v in self._sheriff_votes.items()},
                     "top": top},
        ))
        if len(top) == 1:
            self._finish_sheriff(top[0], "elected")
            return
        if self._sheriff_round == 1:
            # 第一轮平票：进入 PK 台
            pk = top if top else list(self._sheriff_targets)
            self._begin_sheriff_pk(pk)
            return
        # PK 仍平票：取消警长身份
        self._finish_sheriff(None, "pk_tie")

    def _finish_sheriff(self, seat, reason):
        self._sheriff_done = True
        self._sheriff_stage = "done"
        self.state.sheriff_seat = seat
        self.state.push_event(make_event(
            EVENT_SHERIFF_RESULT, self.state.day, PHASE_SHERIFF,
            payload={"kind": "final", "sheriff": seat, "reason": reason},
        ))

    # ==================== 夜晚 ====================
    def _begin_night(self):
        self._phase = "night"
        self.state.phase = PHASE_NIGHT
        self.state.reset_night_state()

        self._night_index = 0
        self._night_pending = deque()
        self._night_current = None
        self._night_repeat_left = 0
        self._day_queue = []
        self._day_index = 0
        self._skip_vote_today = False

        self.state.push_event(make_event(
            EVENT_PHASE_CHANGE,
            self.state.day,
            PHASE_NIGHT,
            payload={"detail": "night_start"},
        ))

    def _next_night_action(self):
        while True:
            # 当前槽有 pending 座位 → 继续问
            if self._night_pending:
                seat = self._night_pending[0]
                player = self.state.by_seat(seat)
                if player is None or not player.alive:
                    self._night_pending.popleft()
                    if not self._night_pending:
                        self._night_index += 1
                    continue
                req = self._build_night_request(seat)
                if not req["targets"]:
                    # 没有合法目标（解药无人可救等）→ 自动跳过
                    self._night_pending.popleft()
                    if not self._night_pending:
                        self._night_index += 1
                    continue
                return req

            # 进入下一个槽
            if self._night_index >= len(self._night_order):
                return None

            entry = self._night_order[self._night_index]
            ability = entry["ability"]
            role_name = entry["role_name"]
            team = entry["team"]

            # 个人技能只询问当前角色条目的持有者；团队技能所有持有者共用一槽
            role_id = None if team else entry.get("role_id")
            alive_seats = self._eligible_seats(ability, role_id)
            if not alive_seats:
                self._night_index += 1
                continue

            self._night_current = {
                "ability": ability,
                "role_name": role_name,
                "team": team,
                "seats": alive_seats,
            }
            # 团队技能（狼刀）每晚上限一次；不同击杀技能各自独立成槽
            self._night_repeat_left = 0

            if team:
                self._night_pending = deque([alive_seats[0]])
            else:
                self._night_pending = deque(alive_seats)
            # 下一轮循环进入 pending 分支
            continue

    def _eligible_seats(self, ability, role_id=None):
        """本晚能行动、且还愿意/还允许行动的座位

        role_id 不为空时只保留该角色的持有者（团队技能传 None 表示全部持有者）。
        """
        seats = []
        for p in self.state.alive_players():
            if role_id is not None and get_character_id(p.role) != role_id:
                continue
            if not p.has(ability):
                continue
            remaining = p.remaining(ability)
            if remaining is not None and remaining <= 0:
                continue
            if (ability == ABILITY_SEER_CHECK
                    and not self._frequency_allows(p, ability)):
                continue
            seats.append(p.seat)
        return seats

    def _frequency_allows(self, player, ability):
        """seer_check.frequency：nightly / odd_night / even_night"""
        freq = player.params(ability, "frequency", "nightly")
        if freq == "odd_night":
            return self.state.day % 2 == 1
        if freq == "even_night":
            return self.state.day % 2 == 0
        return True

    def _build_night_request(self, seat):
        current = self._night_current
        ability = current["ability"]
        targets = self._valid_night_targets(ability, seat)
        # 团队技能允许多名狼人任选其一提交；个人技能只有当前排到的座位能提交
        seats = (current["seats"] if current["team"] else [seat])
        return {
            "type": "night",
            "ability": ability,
            "team": current["team"],
            "seats": seats,
            "targets": targets,
            "allow_skip": True,
            "role_name": current["role_name"],
            "day": self.state.day,
            "phase": "night",
        }

    def _valid_night_targets(self, ability, actor_seat):
        alive = [p.seat for p in self.state.alive_players()]
        ns = self.state.night_state
        actor = self.state.by_seat(actor_seat)

        def _param(key, default):
            if actor is None:
                return default
            return actor.params(ability, key, default)

        if ability == ABILITY_WOLF_KILL:
            used = set(ns.get("wolf_targets") or [])
            targets = [s for s in alive if s not in used]
            if not _param("self_kill", True):
                # 不允许自刀：把狼人从可选目标里去掉
                targets = [s for s in targets
                           if not self.state.by_seat(s).is_wolf]
            return targets

        if ability == ABILITY_SEER_CHECK:
            # 大部分操作允许对自己使用：预言家可以查验自己
            return list(alive)

        if ability == ABILITY_WITCH_HEAL:
            if actor is not None and actor.remaining(ability) == 0:
                return []
            healed = set(ns.get("heal_targets") or [])
            targets = [s for s in (ns.get("wolf_targets") or [])
                       if s not in healed]
            # 除首夜外不能自救；首夜是否可自救由 first_night_self_heal 决定
            allow_self = (self.state.day == 1
                          and bool(_param("first_night_self_heal", True)))
            if not allow_self:
                targets = [s for s in targets if s != actor_seat]
            return [s for s in targets if s in alive]

        if ability == ABILITY_WITCH_POISON:
            if actor is not None and actor.remaining(ability) == 0:
                return []
            # 首夜能否开毒
            if not _param("first_night", True) and self.state.day == 1:
                return []
            # 同一晚用了解药就不能再开毒
            if (not _param("same_night_as_heal", True)
                    and actor_seat in (ns.get("heal_actors") or [])):
                return []
            allow_self = bool(_param("can_self_poison", True))
            poisoned = set(ns.get("poison_targets") or [])
            return [s for s in alive
                    if (allow_self or s != actor_seat) and s not in poisoned]

        if ability == ABILITY_GUARD_PROTECT:
            allow_self = bool(_param("can_guard_self", True))
            targets = [s for s in alive if allow_self or s != actor_seat]
            if _param("cannot_repeat_target", True):
                # 按座位记录各自的上一晚目标，多名守卫互不影响
                last_map = ns.get("last_guard_targets") or {}
                last = last_map.get(actor_seat)
                targets = [s for s in targets if s != last]
            return targets

        return []

    def _apply_night_action(self, seat, ability, target):
        ns = self.state.night_state
        actor = self.state.by_seat(seat)

        if ability == ABILITY_WOLF_KILL:
            if target is not None:
                ns.setdefault("wolf_targets", []).append(target)
            self.state.push_event(make_event(
                EVENT_WOLF_KILL,
                self.state.day, PHASE_NIGHT,
                actor=seat, target=target,
            ))

        elif ability == ABILITY_SEER_CHECK:
            ns["seer_target"] = target
            result = "unknown"
            if target is not None:
                tp = self.state.by_seat(target)
                if tp:
                    result = "wolf" if tp.is_wolf else "good"
            self.state.push_event(make_event(
                EVENT_SEER_CHECK,
                self.state.day, PHASE_NIGHT,
                actor=seat, target=target,
                payload={"result": result},
            ))

        elif ability == ABILITY_WITCH_HEAL:
            ns["heal_target"] = target
            if target is not None:
                ns.setdefault("heal_targets", []).append(target)
                ns.setdefault("heal_actors", []).append(seat)
                if actor is not None:
                    actor.consume(ability)
            self.state.push_event(make_event(
                EVENT_WITCH_HEAL,
                self.state.day, PHASE_NIGHT,
                actor=seat, target=target,
            ))

        elif ability == ABILITY_WITCH_POISON:
            ns["poison_target"] = target
            if target is not None:
                ns.setdefault("poison_targets", []).append(target)
                if actor is not None:
                    actor.consume(ability)
            self.state.push_event(make_event(
                EVENT_WITCH_POISON,
                self.state.day, PHASE_NIGHT,
                actor=seat, target=target,
            ))

        elif ability == ABILITY_GUARD_PROTECT:
            ns["guard_target"] = target
            if target is not None:
                ns.setdefault("guard_targets", []).append(target)
                ns.setdefault("guard_actors", {})[seat] = target
                ns.setdefault("last_guard_targets", {})[seat] = target
                ns["last_guard_target"] = target
            self.state.push_event(make_event(
                EVENT_GUARD_PROTECT,
                self.state.day, PHASE_NIGHT,
                actor=seat, target=target,
            ))

    def _settle_night(self):
        ns = self.state.night_state
        wolf_targets = list(ns.get("wolf_targets") or [])
        heal_targets = set(t for t in (ns.get("heal_targets") or [])
                           if t is not None)
        if ns.get("heal_target") is not None:
            heal_targets.add(ns["heal_target"])
        guard_targets = set(t for t in (ns.get("guard_targets") or [])
                            if t is not None)
        if ns.get("guard_target") is not None:
            guard_targets.add(ns["guard_target"])
        poison_targets = set(t for t in (ns.get("poison_targets") or [])
                             if t is not None)
        if ns.get("poison_target") is not None:
            poison_targets.add(ns["poison_target"])

        deaths = {}     # seat -> cause
        conflict = bool(
            (self.state.rules or {}).get("guard_heal_conflict", False))

        # 天亮了事件先于出局公告推送，界面可据此按「天亮了 → 昨晚出局」顺序提示
        self.state.push_event(make_event(
            EVENT_PHASE_CHANGE, self.state.day, PHASE_DAY,
            payload={"detail": "dawn"},
        ))

        # 狼人击杀：被守护或被救 → 存活；若规则要求"同守同救死亡"则冲突时死亡
        for seat in wolf_targets:
            guarded = seat in guard_targets
            healed = seat in heal_targets
            if conflict and guarded and healed:
                deaths[seat] = "night"
                continue
            if guarded or healed:
                continue
            deaths[seat] = "night"

        # 毒药：无视救药，并覆盖同座的死因；
        # 守卫若开启 block_poison（守护可挡毒）则被守住的座位不中毒
        for seat in poison_targets:
            if self._guard_blocks_poison(seat):
                continue
            deaths[seat] = "poison"

        for seat, cause in deaths.items():
            player = self.state.by_seat(seat)
            self._kill_player(player, cause, PHASE_NIGHT)

        winner = check_win(self.state)
        if winner:
            apply_win(self.state, winner, "night")
            self._finished = True

    def _guard_blocks_poison(self, seat):
        """本晚守到 seat 的守卫里是否有人开启了「守护可挡毒」"""
        actors = self.state.night_state.get("guard_actors") or {}
        for guard_seat, target in actors.items():
            if target != seat:
                continue
            guard = self.state.by_seat(guard_seat)
            if guard is not None and guard.params(
                    ABILITY_GUARD_PROTECT, "block_poison", False):
                return True
        return False

    # 死因 → hunter_shoot 参数名（决定这种死法能不能开枪）
    _HUNTER_CAUSE_PARAMS = {
        "night": "on_night_death",
        "poison": "on_night_death",
        "vote": "on_vote_death",
        "duel": "on_duel_death",
        "hunter": "on_hunter_death",
    }

    def _maybe_queue_hunter(self, player, cause):
        """死亡后按 hunter_shoot 参数决定是否进入开枪队列"""
        if not player.has(ABILITY_HUNTER_SHOOT):
            return
        if cause == "poison" and player.params(
                ABILITY_HUNTER_SHOOT, "poison_blocks", False):
            return
        key = self._HUNTER_CAUSE_PARAMS.get(cause)
        if key and not player.params(ABILITY_HUNTER_SHOOT, key, True):
            return
        self._hunter_queue.append({"seat": player.seat, "cause": cause})

    def _kill_player(self, player, cause, phase):
        """统一出局处理：标记死亡 + 推送事件 + 触发死亡技能（猎人开枪等）"""
        if player is None or not player.alive:
            return False
        player.alive = False
        self.state.push_event(make_event(
            EVENT_PLAYER_DIE,
            self.state.day, phase,
            target=player.seat,
            payload={"cause": cause},
        ))
        if self.state.sheriff_seat == player.seat:
            self.state.sheriff_seat = None
            self.state.push_event(make_event(
                EVENT_SHERIFF_REMOVED, self.state.day, phase,
                target=player.seat,
                payload={"cause": cause},
            ))
        self._maybe_queue_hunter(player, cause)
        return True

    # ==================== 白天技能 ====================
    def _start_day_skills(self):
        """夜间结算后进入白天：收集当天可发动的白天技能（骑士决斗等）"""
        queue = []
        for p in self.state.players:
            if not p.alive:
                continue
            for ability in DAY_ACTION_ABILITIES:
                if not p.has(ability):
                    continue
                remaining = p.remaining(ability)
                if remaining is not None and remaining <= 0:
                    continue
                queue.append({
                    "seat": p.seat,
                    "ability": ability,
                    "role_name": p.role_name,
                })
        self._day_queue = queue
        self._day_index = 0
        self._skip_vote_today = False

        if queue:
            self._phase = "day_skill"
            self.state.phase = PHASE_SKILL
            self.state.push_event(make_event(
                EVENT_PHASE_CHANGE,
                self.state.day, PHASE_SKILL,
                payload={"detail": "day_skill_start"},
            ))
        else:
            self._begin_vote()
            self._phase = "vote"

    def _next_day_skill_action(self):
        if self._skip_vote_today:
            return None
        while self._day_index < len(self._day_queue):
            entry = self._day_queue[self._day_index]
            seat = entry["seat"]
            ability = entry["ability"]
            player = self.state.by_seat(seat)
            if player is None or not player.alive:
                self._day_index += 1
                continue
            remaining = player.remaining(ability)
            if remaining is not None and remaining <= 0:
                self._day_index += 1
                continue
            targets = self._valid_day_targets(ability, seat)
            if not targets:
                self._day_index += 1
                continue
            return {
                "type": "skill",
                "ability": ability,
                "team": False,
                "seats": [seat],
                "targets": targets,
                "allow_skip": True,
                "role_name": entry.get("role_name") or player.role_name,
                "day": self.state.day,
                "phase": "skill",
            }
        return None

    def _valid_day_targets(self, ability, actor_seat):
        alive = [p.seat for p in self.state.alive_players()]
        if ability == ABILITY_KNIGHT_DUEL:
            return [s for s in alive if s != actor_seat]
        return []

    def _apply_day_skill(self, seat, ability, target):
        actor = self.state.by_seat(seat)
        if actor is None or not actor.alive or target is None:
            return
        if ability == ABILITY_KNIGHT_DUEL:
            target_p = self.state.by_seat(target)
            if target_p is None or not target_p.alive:
                return
            actor.consume(ability)
            hit_wolf = bool(target_p.is_wolf)
            self.state.push_event(make_event(
                EVENT_KNIGHT_DUEL,
                self.state.day, PHASE_SKILL,
                actor=seat, target=target,
                payload={"result": "wolf" if hit_wolf else "good"},
            ))
            if hit_wolf:
                self._kill_player(target_p, "duel", PHASE_SKILL)
                # 决斗命中狼人：当天白天立即结束，直接进入黑夜
                self._skip_vote_today = True
            elif actor.params(ability, "on_miss_dies", True):
                self._kill_player(actor, "duel", PHASE_SKILL)
            winner = check_win(self.state)
            if winner:
                apply_win(self.state, winner, "duel")
                self._finished = True

    # ==================== 猎人 ====================
    def _make_hunter_request(self):
        seat = self._hunter_queue[0]["seat"]
        hunter = self.state.by_seat(seat)
        targets = [
            p.seat for p in self.state.alive_players()
            if p.seat != seat
        ]
        must_shoot = bool(
            hunter.params(ABILITY_HUNTER_SHOOT, "must_shoot", False)
            if hunter is not None else False)
        # 必须开枪：不能跳过；但场上没有可开枪目标时仍允许跳过，避免卡死
        allow_skip = (not must_shoot) or (not targets)
        return {
            "type": "hunter",
            "ability": ABILITY_HUNTER_SHOOT,
            "team": False,
            "seats": [seat],
            "targets": targets,
            "allow_skip": allow_skip,
            "role_name": "",
            "day": self.state.day,
            "phase": "hunter",
        }

    def _apply_hunter_action(self, seat, target):
        if target is None:
            self.state.push_event(make_event(
                EVENT_HUNTER_SHOOT,
                self.state.day, PHASE_HUNTER,
                actor=seat, target=None,
                payload={"skipped": True},
            ))
            return

        target_p = self.state.by_seat(target)
        if target_p is None or not target_p.alive:
            return

        self.state.push_event(make_event(
            EVENT_HUNTER_SHOOT,
            self.state.day, PHASE_HUNTER,
            actor=seat, target=target,
        ))
        self._kill_player(target_p, "hunter", PHASE_HUNTER)

        winner = check_win(self.state)
        if winner:
            apply_win(self.state, winner, "hunter")
            self._finished = True

    # ==================== 投票 ====================
    def _vote_rules(self):
        return get_vote_rules(self.state.rules)

    def _begin_vote(self, candidates=None, round_no=1):
        self._phase = "vote"
        self.state.phase = PHASE_VOTE
        self.state.reset_vote_state()
        self._vote_round = round_no
        self._vote_candidates = (
            list(candidates) if candidates is not None else None)

        # 只有存活且仍有投票权的玩家参与投票（白痴翻牌后失去投票权）
        self._vote_order = sorted(
            p.seat for p in self.state.alive_players() if p.can_vote)
        self._vote_index = 0

        self.state.push_event(make_event(
            EVENT_PHASE_CHANGE,
            self.state.day,
            PHASE_VOTE,
            payload={"detail": "vote_start", "round": round_no},
        ))

    def _next_vote_action(self):
        rules = self._vote_rules()
        allow_self = bool(rules.get("allow_self_vote", False))
        allow_abstain = bool(rules.get("allow_abstain", True))
        while self._vote_index < len(self._vote_order):
            seat = self._vote_order[self._vote_index]
            voter = self.state.by_seat(seat)
            if voter is None or not voter.alive:
                self._vote_index += 1
                continue
            targets = [
                p.seat for p in self.state.alive_players()
                if allow_self or p.seat != seat
            ]
            if self._vote_candidates is not None:
                # 平票重投：只能在平票者里投
                pool = set(self._vote_candidates)
                targets = [s for s in targets if s in pool]
            return {
                "type": "vote",
                "ability": None,
                "team": False,
                "seats": [seat],
                "targets": targets,
                # 禁止弃票时必须选一个目标；若无人可选仍放行跳过，避免卡死
                "allow_skip": allow_abstain or not targets,
                "role_name": "",
                "day": self.state.day,
                "phase": "vote",
            }
        return None

    def _settle_vote(self):
        votes = self.state.vote_state.get("votes", {})
        rules = self._vote_rules()
        tie_mode = rules.get("tie_mode", "no_exile")

        counts = {}
        sheriff = self.state.sheriff_seat
        sheriff_weight = 1.0
        try:
            sheriff_weight = float(
                get_sheriff_rules(self.state.rules).get("vote_weight", 1.5))
        except (TypeError, ValueError):
            sheriff_weight = 1.5
        for voter, target in votes.items():
            if target is None:
                continue
            weight = sheriff_weight if (
                sheriff is not None and voter == sheriff) else 1.0
            counts[target] = counts.get(target, 0) + weight

        top = []
        if counts:
            max_v = max(counts.values())
            top = [seat for seat, cnt in counts.items() if cnt == max_v]

        candidate = top[0] if len(top) == 1 else None
        tie = len(top) > 1
        tie_break = None

        if tie:
            if tie_mode == TIE_MODE_RANDOM:
                # 平票者中随机出局一人（用引擎自带的 rng，测试可注入种子）
                candidate = self._rng.choice(sorted(top))
                tie_break = "random"
            elif tie_mode == TIE_MODE_REVOTE and self._vote_round <= 1:
                # 第一轮平票：只在平票者之间再投一轮；重投仍平票则无人出局
                self._begin_vote(candidates=top, round_no=2)
                return
            else:
                tie_break = "no_exile"

        exiled = candidate
        flipped = None
        immune = None

        if candidate is not None:
            player = self.state.by_seat(candidate)
            if (player and player.alive
                    and player.has(ABILITY_IDIOT_FLIP)):
                remaining = player.remaining(ABILITY_IDIOT_FLIP)
                if remaining is None or remaining > 0:
                    # 白痴首次被投出：翻牌免死，并可能失去投票权
                    player.consume(ABILITY_IDIOT_FLIP)
                    if player.params(ABILITY_IDIOT_FLIP, "lose_vote", True):
                        player.can_vote = False
                    flipped = candidate
                    exiled = None
                    self.state.push_event(make_event(
                        EVENT_IDIOT_FLIP,
                        self.state.day, PHASE_VOTE,
                        target=candidate,
                        payload={"lose_vote": not player.can_vote},
                    ))
                elif player.params(ABILITY_IDIOT_FLIP,
                                   "immune_after_reveal", True):
                    # 已翻牌的白痴再次被投出：免疫放逐
                    immune = candidate
                    exiled = None

        self.state.push_event(make_event(
            EVENT_VOTE_RESULT,
            self.state.day,
            PHASE_VOTE,
            payload={
                "exiled": exiled,
                "flipped": flipped,
                "immune": immune,
                "counts": {str(k): v for k, v in counts.items()},
                "votes": {str(k): v for k, v in votes.items()},
                "tie": tie,
                "tie_break": tie_break,
                "round": self._vote_round,
            },
        ))

        if exiled is not None:
            player = self.state.by_seat(exiled)
            self._kill_player(player, "vote", PHASE_VOTE)

        winner = check_win(self.state)
        if winner:
            apply_win(self.state, winner, "vote")
            self._finished = True
            return

        self._phase = "next_day_or_hunter"