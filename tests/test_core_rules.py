# -*- coding: utf-8 -*-
"""
core 规则测试：女巫开毒 / 猎人开枪 / 投票规则 / 板子角色特性覆盖

运行：python -m unittest discover tests
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.game_state import create_game
from core.events import EVENT_VOTE_RESULT
from core.rules import (
    RULE_DEFAULTS, normalize_rules, get_vote_rules,
    TIE_MODE_NO_EXILE, TIE_MODE_RANDOM, TIE_MODE_REVOTE,
)
from core.roles import get_params, board_role_overrides
from core.mod_format import validate_mod, merge_mod_to_data, prepare_mod
from common.character_utils import normalize_board


def role(name, camp, tags, abilities=None, params=None):
    return {
        "id": name, "name": name, "camp": camp, "desc": "",
        "tags": tags, "abilities": abilities or [],
        "params": params or {}, "meta": {},
    }


WOLF = role("狼人", "狼人阵营", ["attack", "night"], abilities=["wolf_kill"])
SEER = role("预言家", "好人阵营", ["info", "night"], abilities=["seer_check"])
WITCH = role("女巫", "好人阵营", ["heal", "night"],
             abilities=["witch_heal", "witch_poison"])
GUARD = role("守卫", "好人阵营", ["protect", "night"],
             abilities=["guard_protect"])
HUNTER = role("猎人", "好人阵营", ["attack", "day"],
              abilities=["hunter_shoot"])
VILLAGER = role("村民", "好人阵营", ["day"])
IDIOT = role("白痴", "好人阵营", ["day"], abilities=["idiot_flip"])
KNIGHT = role("骑士", "好人阵营", ["attack", "day"],
              abilities=["knight_duel"])


def make(roles, rules=None, role_overrides=None, seed=7):
    board = {
        "name": "test",
        "roles": [{"role": r, "count": c} for r, c in roles],
    }
    if rules is not None:
        board["rules"] = rules
    if role_overrides is not None:
        board["role_overrides"] = role_overrides
    return create_game(board, seed=seed)


def seat_of(state, name):
    for p in state.players:
        if p.role_name == name:
            return p.seat
    raise AssertionError(f"no role {name}")


def drive(state, engine, policy, stop=None, max_steps=500):
    """按 policy 驱动引擎，直到 stop(req) 为真或没有请求"""
    req = engine.next_action()
    steps = 0
    while req is not None and steps < max_steps:
        if stop is not None and stop(req):
            return req
        steps += 1
        target = policy(req, state)
        assert engine.submit(req["seats"][0], target), (req, target)
        req = engine.next_action()
    return req


def skip_night(req, state):
    return None


def finish_night(state, engine, policy=None):
    """驱动完整个夜晚，返回下一个请求（可能 None）"""
    return drive(state, engine, policy or skip_night,
                 stop=lambda r: r["phase"] != "night")


def vote_requests(engine, state, choices, max_votes=200):
    """处理连续的投票请求；choices: seat -> target 或可调用对象；
    max_votes 限制最多提交多少票（平票重投时用来只投完一轮）"""
    req = engine.next_action()
    cast = 0
    while (req is not None and req["phase"] == "vote"
           and cast < max_votes):
        cast += 1
        seat = req["seats"][0]
        if callable(choices):
            target = choices(req, state)
        else:
            target = choices.get(seat)
        ok = engine.submit(seat, target)
        assert ok, (seat, target, req["targets"])
        req = engine.next_action()
    return req


def last_vote_result(state):
    for ev in reversed(state.events):
        if ev.get("type") == EVENT_VOTE_RESULT:
            return ev
    return None


def vote_results(state):
    return [ev for ev in state.events if ev.get("type") == EVENT_VOTE_RESULT]


class RulesNormalizeTests(unittest.TestCase):
    def test_defaults_keep_old_behavior(self):
        rules = normalize_rules({})
        self.assertEqual(rules, RULE_DEFAULTS)
        self.assertFalse(rules["vote"]["allow_self_vote"])
        self.assertTrue(rules["vote"]["allow_abstain"])
        self.assertEqual(rules["vote"]["tie_mode"], TIE_MODE_NO_EXILE)

    def test_vote_partial_merge(self):
        rules = normalize_rules({"vote": {"allow_self_vote": True}})
        self.assertTrue(rules["vote"]["allow_self_vote"])
        self.assertTrue(rules["vote"]["allow_abstain"])
        self.assertEqual(rules["vote"]["tie_mode"], TIE_MODE_NO_EXILE)

    def test_invalid_tie_mode_falls_back(self):
        rules = normalize_rules({"vote": {"tie_mode": "bogus"}})
        self.assertEqual(rules["vote"]["tie_mode"], TIE_MODE_NO_EXILE)

    def test_tie_mode_as_string(self):
        rules = normalize_rules({"vote": "random"})
        self.assertEqual(rules["vote"]["tie_mode"], TIE_MODE_RANDOM)
        self.assertEqual(
            get_vote_rules({"vote": "revote"})["tie_mode"], TIE_MODE_REVOTE)


class WitchPoisonTests(unittest.TestCase):
    def test_default_allows_first_night_poison(self):
        st, en = make([(WOLF, 1), (WITCH, 1), (VILLAGER, 2)])
        en.start()
        poison_reqs = []

        def pol(req, state):
            if req["ability"] == "witch_poison":
                poison_reqs.append(req)
                return None
            if req["ability"] == "wolf_kill":
                return seat_of(state, "村民")
            return None

        finish_night(st, en, pol)
        self.assertEqual(len(poison_reqs), 1)
        self.assertTrue(poison_reqs[0]["targets"])

    def test_first_night_false_blocks_poison_on_day1(self):
        st, en = make(
            [(WOLF, 1), (WITCH, 1), (VILLAGER, 2)],
            role_overrides={"女巫": {"witch_poison": {"first_night": False}}},
        )
        en.start()
        poison_reqs = []
        wolf_kill_reqs = []

        def pol(req, state):
            if req["ability"] == "witch_poison":
                poison_reqs.append(req)
                return None
            if req["ability"] == "wolf_kill":
                wolf_kill_reqs.append(req)
                return None
            return None

        req = finish_night(st, en, pol)
        self.assertEqual(poison_reqs, [])
        self.assertEqual(st.day, 1)
        # 跳过投票 → 进入第二夜
        req = drive(st, en, lambda r, s: None,
                    stop=lambda r: r["phase"] == "night" and r["day"] == 2)
        self.assertIsNotNone(req)
        self.assertEqual(req["day"], 2)
        # 第二夜女巫可开毒
        req = drive(st, en, pol,
                    stop=lambda r: r["ability"] == "witch_poison")
        self.assertEqual(req["ability"], "witch_poison")
        self.assertTrue(req["targets"])

    def test_same_night_as_heal_false(self):
        st, en = make(
            [(WOLF, 1), (WITCH, 1), (VILLAGER, 2)],
            role_overrides={
                "女巫": {"witch_poison": {"same_night_as_heal": False}}},
        )
        en.start()
        poison_reqs = []

        def pol(req, state):
            if req["ability"] == "wolf_kill":
                return seat_of(state, "村民")
            if req["ability"] == "witch_heal":
                return req["targets"][0]
            if req["ability"] == "witch_poison":
                poison_reqs.append(req)
                return None
            return None

        finish_night(st, en, pol)
        self.assertEqual(poison_reqs, [])

    def test_same_night_as_heal_true_allows_both(self):
        st, en = make([(WOLF, 1), (WITCH, 1), (VILLAGER, 2)])
        en.start()
        poison_reqs = []

        def pol(req, state):
            if req["ability"] == "wolf_kill":
                return seat_of(state, "村民")
            if req["ability"] == "witch_heal":
                return req["targets"][0]
            if req["ability"] == "witch_poison":
                poison_reqs.append(req)
                return None
            return None

        finish_night(st, en, pol)
        self.assertEqual(len(poison_reqs), 1)


class HunterTests(unittest.TestCase):
    def _night_kill_hunter(self, overrides=None, rules=None, seed=7):
        st, en = make(
            [(WOLF, 1), (HUNTER, 1), (VILLAGER, 2), (SEER, 1)],
            rules=rules, role_overrides=overrides, seed=seed)
        en.start()

        def pol(req, state):
            if req["ability"] == "wolf_kill":
                return seat_of(state, "猎人")
            return None

        req = finish_night(st, en, pol)
        return st, en, req

    def test_hunter_default_can_skip(self):
        st, en, req = self._night_kill_hunter()
        self.assertIsNotNone(req)
        self.assertEqual(req["phase"], "hunter")
        self.assertTrue(req["allow_skip"])
        hunter = seat_of(st, "猎人")
        self.assertFalse(st.by_seat(hunter).alive)
        self.assertTrue(en.submit(hunter, None))

    def test_hunter_must_shoot(self):
        st, en, req = self._night_kill_hunter(
            overrides={"猎人": {"hunter_shoot": {"must_shoot": True}}})
        self.assertEqual(req["phase"], "hunter")
        self.assertFalse(req["allow_skip"])
        hunter = seat_of(st, "猎人")
        # 不能跳过
        self.assertFalse(en.submit(hunter, None))
        # 必须选一个目标
        self.assertTrue(en.submit(hunter, req["targets"][0]))

    def test_poison_blocks_shoot(self):
        st, en = make(
            [(WOLF, 1), (WITCH, 1), (HUNTER, 1), (VILLAGER, 2), (SEER, 1)],
            role_overrides={"猎人": {"hunter_shoot": {"poison_blocks": True}}},
        )
        en.start()
        hunter = seat_of(st, "猎人")

        def pol(req, state):
            if req["ability"] == "wolf_kill":
                return None
            if req["ability"] == "witch_poison":
                return hunter
            return None

        req = finish_night(st, en, pol)
        self.assertFalse(st.by_seat(hunter).alive)
        # 被毒死不能开枪 → 直接进入白天（投票/技能）
        self.assertNotEqual(req["phase"], "hunter")

    def test_poison_allows_shoot_by_default(self):
        st, en = make(
            [(WOLF, 1), (WITCH, 1), (HUNTER, 1), (VILLAGER, 2), (SEER, 1)])
        en.start()
        hunter = seat_of(st, "猎人")

        def pol(req, state):
            if req["ability"] == "wolf_kill":
                return None
            if req["ability"] == "witch_poison":
                return hunter
            return None

        req = finish_night(st, en, pol)
        self.assertEqual(req["phase"], "hunter")
        self.assertEqual(req["seats"], [hunter])

    def test_on_night_death_false(self):
        st, en, req = self._night_kill_hunter(
            overrides={"猎人": {"hunter_shoot": {"on_night_death": False}}})
        self.assertNotEqual(req["phase"], "hunter")

    def test_on_vote_death_false(self):
        st, en = make(
            [(WOLF, 1), (HUNTER, 1), (VILLAGER, 2), (SEER, 1)],
            role_overrides={"猎人": {"hunter_shoot": {"on_vote_death": False}}},
        )
        en.start()
        finish_night(st, en, lambda r, s: None)
        hunter = seat_of(st, "猎人")
        # 全员投猎人（先处理可能的白天技能请求）
        req = drive(st, en, lambda r, s: None,
                    stop=lambda r: r["phase"] == "vote")
        # 猎人不能投自己，弃票；其余玩家都投猎人
        req = vote_requests(
            en, st,
            lambda r, s: None if r["seats"][0] == hunter else hunter)
        self.assertFalse(st.by_seat(hunter).alive)
        self.assertNotEqual((req or {}).get("phase"), "hunter")

    def test_on_vote_death_true_queues_shoot(self):
        st, en = make([(WOLF, 1), (HUNTER, 1), (VILLAGER, 2), (SEER, 1)])
        en.start()
        finish_night(st, en, lambda r, s: None)
        hunter = seat_of(st, "猎人")
        drive(st, en, lambda r, s: None,
              stop=lambda r: r["phase"] == "vote")
        req = vote_requests(
            en, st,
            lambda r, s: None if r["seats"][0] == hunter else hunter)
        self.assertIsNotNone(req)
        self.assertEqual(req["phase"], "hunter")
        self.assertEqual(req["seats"], [hunter])


class VoteRuleTests(unittest.TestCase):
    def _vote_setup(self, rules=None):
        st, en = make([(WOLF, 1), (SEER, 1), (VILLAGER, 2)], rules=rules)
        en.start()
        finish_night(st, en, lambda r, s: None)
        req = drive(st, en, lambda r, s: None,
                    stop=lambda r: r["phase"] == "vote")
        self.assertIsNotNone(req)
        return st, en

    def test_no_self_vote_by_default(self):
        st, en = self._vote_setup()
        req = en.next_action()
        self.assertNotIn(req["seats"][0], req["targets"])
        self.assertTrue(req["allow_skip"])

    def test_allow_self_vote(self):
        st, en = self._vote_setup(rules={"vote": {"allow_self_vote": True}})
        req = en.next_action()
        self.assertIn(req["seats"][0], req["targets"])

    def test_allow_abstain_false(self):
        st, en = self._vote_setup(rules={"vote": {"allow_abstain": False}})
        req = en.next_action()
        self.assertFalse(req["allow_skip"])
        self.assertFalse(en.submit(req["seats"][0], None))

    def test_tie_no_exile(self):
        st, en = self._vote_setup()
        v1 = [p.seat for p in st.players if p.role_name == "村民"][0]
        v2 = [p.seat for p in st.players if p.role_name == "村民"][1]
        wolf = seat_of(st, "狼人")
        seer = seat_of(st, "预言家")
        choices = {wolf: v1, seer: v2, v1: v2, v2: v1}
        vote_requests(en, st, choices)
        res = last_vote_result(st)
        self.assertIsNone(res["payload"]["exiled"])
        self.assertTrue(res["payload"]["tie"])
        self.assertEqual(res["payload"]["tie_break"], "no_exile")
        self.assertTrue(st.by_seat(v1).alive and st.by_seat(v2).alive)

    def test_tie_random(self):
        st, en = self._vote_setup(rules={"vote": {"tie_mode": "random"}})
        en._rng.seed(123)
        v1 = [p.seat for p in st.players if p.role_name == "村民"][0]
        v2 = [p.seat for p in st.players if p.role_name == "村民"][1]
        wolf = seat_of(st, "狼人")
        seer = seat_of(st, "预言家")
        choices = {wolf: v1, seer: v2, v1: v2, v2: v1}
        vote_requests(en, st, choices)
        res = last_vote_result(st)
        self.assertTrue(res["payload"]["tie"])
        self.assertEqual(res["payload"]["tie_break"], "random")
        exiled = res["payload"]["exiled"]
        self.assertIn(exiled, (v1, v2))
        self.assertFalse(st.by_seat(exiled).alive)

    def test_tie_revote_then_exile(self):
        st, en = self._vote_setup(rules={"vote": {"tie_mode": "revote"}})
        v1 = [p.seat for p in st.players if p.role_name == "村民"][0]
        v2 = [p.seat for p in st.players if p.role_name == "村民"][1]
        wolf = seat_of(st, "狼人")
        seer = seat_of(st, "预言家")
        first = {wolf: v1, seer: v2, v1: v2, v2: v1}
        req = vote_requests(en, st, first, max_votes=4)
        # 第一轮平票，没有出局结果
        self.assertEqual(len(vote_results(st)), 0)
        # 重投请求：只能投平票者
        self.assertIsNotNone(req)
        self.assertEqual(req["phase"], "vote")
        self.assertTrue(set(req["targets"]) <= {v1, v2})
        self.assertNotIn(wolf, req["targets"])
        # 第二轮除 v1 外都投 v1 → v1 出局
        vote_requests(en, st, lambda r, s: v2 if r["seats"][0] == v1 else v1)
        res = last_vote_result(st)
        self.assertEqual(res["payload"]["exiled"], v1)
        self.assertEqual(res["payload"]["round"], 2)
        self.assertFalse(st.by_seat(v1).alive)

    def test_tie_revote_second_tie_no_exile(self):
        st, en = self._vote_setup(rules={"vote": {"tie_mode": "revote"}})
        v1 = [p.seat for p in st.players if p.role_name == "村民"][0]
        v2 = [p.seat for p in st.players if p.role_name == "村民"][1]
        wolf = seat_of(st, "狼人")
        seer = seat_of(st, "预言家")
        vote_requests(en, st, {wolf: v1, seer: v2, v1: v2, v2: v1},
                      max_votes=4)
        # 第二轮也平票：v1 投 v2、v2 投 v1、wolf 投 v1、seer 投 v2
        vote_requests(en, st, {wolf: v1, seer: v2, v1: v2, v2: v1},
                      max_votes=4)
        res = last_vote_result(st)
        self.assertIsNone(res["payload"]["exiled"])
        self.assertTrue(st.by_seat(v1).alive and st.by_seat(v2).alive)


class NightParamTests(unittest.TestCase):
    def test_wolf_cannot_self_kill(self):
        st, en = make(
            [(WOLF, 1), (VILLAGER, 2)],
            role_overrides={"狼人": {"wolf_kill": {"self_kill": False}}},
        )
        en.start()
        req = en.next_action()
        self.assertEqual(req["ability"], "wolf_kill")
        wolf = seat_of(st, "狼人")
        self.assertNotIn(wolf, req["targets"])

    def test_wolf_can_self_kill_by_default(self):
        st, en = make([(WOLF, 1), (VILLAGER, 2)])
        en.start()
        req = en.next_action()
        self.assertIn(seat_of(st, "狼人"), req["targets"])

    def test_guard_block_poison(self):
        st, en = make(
            [(WOLF, 1), (WITCH, 1), (GUARD, 1), (VILLAGER, 2), (SEER, 1)],
            role_overrides={"守卫": {"guard_protect": {"block_poison": True}}},
        )
        en.start()
        target = seat_of(st, "预言家")

        def pol(req, state):
            if req["ability"] == "wolf_kill":
                return None
            if req["ability"] == "guard_protect":
                return target
            if req["ability"] == "witch_poison":
                return target
            return None

        finish_night(st, en, pol)
        self.assertTrue(st.by_seat(target).alive)

    def test_guard_block_poison_default_off(self):
        st, en = make(
            [(WOLF, 1), (WITCH, 1), (GUARD, 1), (VILLAGER, 2), (SEER, 1)])
        en.start()
        target = seat_of(st, "预言家")

        def pol(req, state):
            if req["ability"] == "wolf_kill":
                return None
            if req["ability"] == "guard_protect":
                return target
            if req["ability"] == "witch_poison":
                return target
            return None

        finish_night(st, en, pol)
        self.assertFalse(st.by_seat(target).alive)

    def test_knight_miss_survives_when_on_miss_dies_false(self):
        st, en = make(
            [(WOLF, 1), (KNIGHT, 1), (VILLAGER, 2), (SEER, 1)],
            role_overrides={"骑士": {"knight_duel": {"on_miss_dies": False}}},
        )
        en.start()
        finish_night(st, en, lambda r, s: None)
        knight = seat_of(st, "骑士")
        good = seat_of(st, "预言家")
        req = drive(st, en, lambda r, s: good,
                    stop=lambda r: r["phase"] == "skill")
        self.assertEqual(req["seats"], [knight])
        self.assertTrue(en.submit(knight, good))
        self.assertTrue(st.by_seat(knight).alive)

    def test_knight_miss_dies_by_default(self):
        st, en = make([(WOLF, 1), (KNIGHT, 1), (VILLAGER, 2), (SEER, 1)])
        en.start()
        finish_night(st, en, lambda r, s: None)
        knight = seat_of(st, "骑士")
        good = seat_of(st, "预言家")
        drive(st, en, lambda r, s: good,
              stop=lambda r: r["phase"] == "skill")
        self.assertTrue(en.submit(knight, good))
        self.assertFalse(st.by_seat(knight).alive)


class BoardOverrideTests(unittest.TestCase):
    def test_override_by_role_name(self):
        st, en = make(
            [(WOLF, 1), (WITCH, 1), (VILLAGER, 2)],
            role_overrides={"女巫": {"witch_heal": {"uses": 2}}},
        )
        witch = next(p for p in st.players if p.role_name == "女巫")
        self.assertEqual(witch.params("witch_heal", "uses"), 2)
        self.assertEqual(witch.remaining("witch_heal"), 2)
        # 未覆盖的参数仍用 schema 默认值
        self.assertEqual(
            witch.params("witch_heal", "first_night_self_heal"), True)

    def test_witch_self_heal_only_allowed_on_first_night(self):
        st, en = make([(WOLF, 1), (WITCH, 1), (VILLAGER, 2)])
        witch = next(p for p in st.players if p.role_name == "女巫")
        for day, allowed in ((1, True), (2, False), (3, False)):
            st.day = day
            st.night_state = {"wolf_targets": [witch.seat]}
            targets = en._valid_night_targets("witch_heal", witch.seat)
            self.assertEqual(witch.seat in targets, allowed)

    def test_witch_first_night_self_heal_can_be_disabled(self):
        st, en = make(
            [(WOLF, 1), (WITCH, 1), (VILLAGER, 2)],
            role_overrides={"女巫": {
                "witch_heal": {"first_night_self_heal": False}}},
        )
        witch = next(p for p in st.players if p.role_name == "女巫")
        for day in (1, 2):
            st.day = day
            st.night_state = {"wolf_targets": [witch.seat]}
            targets = en._valid_night_targets("witch_heal", witch.seat)
            self.assertNotIn(witch.seat, targets)

    def test_witch_legacy_can_self_heal_alias(self):
        st, en = make(
            [(WOLF, 1), (WITCH, 1), (VILLAGER, 2)],
            role_overrides={"女巫": {
                "witch_heal": {"can_self_heal": True}}},
        )
        witch = next(p for p in st.players if p.role_name == "女巫")
        self.assertEqual(
            witch.params("witch_heal", "first_night_self_heal"), True)
        st.day = 1
        st.night_state = {"wolf_targets": [witch.seat]}
        self.assertIn(
            witch.seat,
            en._valid_night_targets("witch_heal", witch.seat))

    def test_override_by_role_id(self):
        st, en = make(
            [(WOLF, 1), (WITCH, 1), (VILLAGER, 2)],
            role_overrides={WITCH["id"]: {"witch_poison": {"uses": 3}}},
        )
        witch = next(p for p in st.players if p.role_name == "女巫")
        self.assertEqual(witch.params("witch_poison", "uses"), 3)
        self.assertEqual(
            board_role_overrides(st.board, WITCH),
            {"witch_poison": {"uses": 3}})

    def test_override_beats_role_params(self):
        witch = role("女巫", "好人阵营", ["heal", "night"],
                     abilities=["witch_heal"],
                     params={"witch_heal": {"uses": 1}})
        st, en = make(
            [(WOLF, 1), (witch, 1), (VILLAGER, 2)],
            role_overrides={"女巫": {"witch_heal": {"uses": 5}}},
        )
        p = next(x for x in st.players if x.role_name == "女巫")
        self.assertEqual(p.params("witch_heal", "uses"), 5)

    def test_override_affects_engine_behavior(self):
        # 女巫解药被覆盖为 0 次 → 夜里没有解药请求
        st, en = make(
            [(WOLF, 1), (WITCH, 1), (VILLAGER, 2)],
            role_overrides={"女巫": {"witch_heal": {"uses": 0}}},
        )
        en.start()
        heal_reqs = []

        def pol(req, state):
            if req["ability"] == "witch_heal":
                heal_reqs.append(req)
            return None

        finish_night(st, en, pol)
        self.assertEqual(heal_reqs, [])

    def test_get_params_with_overrides(self):
        self.assertEqual(
            get_params(WITCH, "witch_heal", "uses",
                       overrides={"witch_heal": {"uses": 2}}), 2)
        self.assertEqual(get_params(WITCH, "witch_heal", "uses"), 1)

    def test_player_to_dict_includes_overrides(self):
        st, en = make(
            [(WOLF, 1), (WITCH, 1), (VILLAGER, 2)],
            role_overrides={"女巫": {"witch_heal": {"uses": 2}}},
        )
        witch = next(p for p in st.players if p.role_name == "女巫")
        self.assertEqual(
            witch.to_dict()["overrides"], {"witch_heal": {"uses": 2}})


class ModFormatTests(unittest.TestCase):
    def _mod(self, board_extra=None, rules=None):
        b = {
            "name": "测试板子",
            "roles": [{"role": WOLF, "count": 1},
                      {"role": VILLAGER, "count": 2}],
        }
        if board_extra:
            b.update(board_extra)
        mod = {
            "magic": "WPKM", "version": "1.0", "meta": {},
            "characters": [], "boards": [b],
        }
        if rules is not None:
            mod["rules"] = rules
        return mod

    def test_validate_ok_with_role_overrides(self):
        mod = self._mod(board_extra={
            "role_overrides": {"女巫": {"witch_poison": {"first_night": False}}},
            "rules": {"vote": {"tie_mode": "revote", "allow_self_vote": True}},
        })
        ok, errors = validate_mod(mod)
        self.assertTrue(ok, errors)

    def test_validate_bad_tie_mode(self):
        mod = self._mod(rules={"vote": {"tie_mode": "bogus"}})
        ok, errors = validate_mod(mod)
        self.assertFalse(ok)
        self.assertTrue(any("tie_mode" in e for e in errors))

    def test_validate_bad_vote_flag(self):
        mod = self._mod(rules={"vote": {"allow_self_vote": "yes"}})
        ok, errors = validate_mod(mod)
        self.assertFalse(ok)
        self.assertTrue(any("allow_self_vote" in e for e in errors))

    def test_validate_role_overrides_structure(self):
        mod = self._mod(board_extra={
            "role_overrides": {"女巫": {"witch_poison": {"unknown_key": 1}}},
        })
        ok, errors = validate_mod(mod)
        self.assertFalse(ok)
        self.assertTrue(any("unknown_key" in e for e in errors))

        mod = self._mod(board_extra={
            "role_overrides": {"女巫": {"no_such_ability": {"uses": 1}}},
        })
        ok, errors = validate_mod(mod)
        self.assertFalse(ok)
        self.assertTrue(any("no_such_ability" in e for e in errors))

        mod = self._mod(board_extra={"role_overrides": "bad"})
        ok, errors = validate_mod(mod)
        self.assertFalse(ok)

    def test_merge_preserves_role_overrides_and_rules(self):
        mod = self._mod(
            board_extra={
                "role_overrides": {
                    "女巫": {"witch_poison": {"first_night": False}}},
                "rules": {"vote": {"tie_mode": "random"}},
            },
            rules={"vote": {"allow_self_vote": True, "tie_mode": "revote"}},
        )
        data = {"characters": [], "boards": []}
        new_data, summary = merge_mod_to_data(mod, data)
        self.assertEqual(summary["boards_added"], 1)
        board = new_data["boards"][0]
        self.assertEqual(
            board["role_overrides"],
            {"女巫": {"witch_poison": {"first_night": False}}})
        # 模组级 vote 与板子级 vote 合并
        self.assertTrue(board["rules"]["vote"]["allow_self_vote"])
        self.assertEqual(board["rules"]["vote"]["tie_mode"], "random")

    def test_prepare_mod_merges_nested_vote_rules(self):
        mod = self._mod(
            board_extra={"rules": {"vote": {"tie_mode": "revote"}}},
            rules={"vote": {"allow_self_vote": True}},
        )
        prepared = prepare_mod(mod)
        vote = prepared["boards"][0]["rules"]["vote"]
        self.assertTrue(vote["allow_self_vote"])
        self.assertEqual(vote["tie_mode"], "revote")

    def test_normalize_board_keeps_role_overrides(self):
        b = {
            "id": "b1", "name": "x", "desc": "", "stars": 3, "tags": [],
            "roles": [{"role": WOLF, "count": 1}],
            "role_overrides": {"狼人": {"wolf_kill": {"self_kill": False}}},
        }
        out = normalize_board(b)
        self.assertEqual(
            out["role_overrides"],
            {"狼人": {"wolf_kill": {"self_kill": False}}})
        out2 = normalize_board({"name": "y", "roles": []})
        self.assertNotIn("role_overrides", out2)


if __name__ == "__main__":
    unittest.main()
