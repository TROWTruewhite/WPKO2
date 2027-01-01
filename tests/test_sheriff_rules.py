# -*- coding: utf-8 -*-
"""警长竞选 / 警长投票权重 / 狼人每晚一刀 规则测试"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.game_state import create_game


def role(name, camp, tags, abilities=None):
    return {
        "id": name, "name": name, "camp": camp, "desc": "",
        "tags": tags, "abilities": abilities or [],
        "params": {}, "meta": {"explicit_abilities": True},
    }


def make_board(rules=None, wolf_count=1):
    return {
        "name": "测试局",
        "roles": [
            {"role": role("狼人", "狼人阵营", ["attack", "night"],
                          ["wolf_kill"]), "count": wolf_count},
            {"role": role("预言家", "好人阵营", ["info", "night"],
                          ["seer_check"]), "count": 1},
            {"role": role("女巫", "好人阵营", ["heal", "night"],
                          ["witch_heal", "witch_poison"]), "count": 1},
            {"role": role("守卫", "好人阵营", ["protect", "night"],
                          ["guard_protect"]), "count": 1},
            {"role": role("村民", "好人阵营", ["day"], []), "count": 2},
        ],
        "rules": rules if rules is not None else {
            "sheriff": {"enabled": True}, "win": {"mode": "parity"}},
    }


def run_election(signup, votes_by_round):
    state, engine = create_game(make_board(), seed=1)
    engine.start()
    steps = []
    for _ in range(400):
        req = engine.next_action()
        if req is None:
            break
        mtype = req["type"]
        seat = req["seats"][0]
        target = None
        if mtype == "sheriff_signup":
            if seat in signup:
                target = seat
        elif mtype == "sheriff_vote":
            target = votes_by_round.get(req.get("round"), {}).get(seat)
            if target is not None and target not in req["targets"]:
                target = None
        steps.append((mtype, seat, req.get("round"), tuple(req["targets"])))
        if not engine.submit(seat, target):
            raise AssertionError(f"submit failed: {mtype} {seat} {target}")
        if state.winner:
            break
    return state, steps


class SheriffElectionTests(unittest.TestCase):
    def test_no_candidates_means_no_sheriff(self):
        state, steps = run_election(set(), {})
        self.assertIsNone(state.sheriff_seat)
        self.assertFalse(any(s[0] == "sheriff_vote" for s in steps))

    def test_single_candidate_elected_directly(self):
        state, steps = run_election({2}, {})
        self.assertEqual(state.sheriff_seat, 2)
        self.assertFalse(any(s[0] == "sheriff_vote" for s in steps))

    def test_first_round_winner(self):
        state, _steps = run_election({1, 2, 3}, {1: {4: 1, 5: 1, 6: 2}})
        self.assertEqual(state.sheriff_seat, 1)

    def test_tie_goes_to_pk_and_only_outsiders_vote(self):
        state, steps = run_election(
            {1, 2, 3, 4},
            {1: {5: 1, 6: 2}, 2: {3: 2, 4: 2, 5: 2, 6: 1}},
        )
        pk_voters = [s[1] for s in steps
                     if s[0] == "sheriff_vote" and s[2] == 2]
        self.assertEqual(pk_voters, [3, 4, 5, 6])
        self.assertEqual(state.sheriff_seat, 2)

    def test_pk_tie_cancels_sheriff(self):
        state, _steps = run_election(
            {1, 2, 3},
            {1: {4: 1, 5: 2, 6: 3}, 2: {4: 1, 5: 2, 6: 3}},
        )
        self.assertIsNone(state.sheriff_seat)


class WolfKillLimitTests(unittest.TestCase):
    def test_wolves_only_one_kill_per_night(self):
        board = make_board(rules={}, wolf_count=4)
        state, engine = create_game(board, seed=2)
        engine.start()
        kills = 0
        for _ in range(50):
            req = engine.next_action()
            if req is None:
                break
            if req["type"] == "night" and req.get("ability") == "wolf_kill":
                kills += 1
                self.assertTrue(engine.submit(
                    req["seats"][0], req["targets"][0]))
                if state.night_state.get("wolf_targets"):
                    break
            else:
                engine.submit(req["seats"][0], None)
        self.assertEqual(kills, 1)
        self.assertEqual(len(state.night_state.get("wolf_targets") or []), 1)


class SheriffVoteWeightTests(unittest.TestCase):
    def test_sheriff_vote_counts_one_and_half(self):
        state, engine = create_game(make_board(), seed=1)
        state.sheriff_seat = 2  # 直接设定警长，验证放逐投票权重
        engine._started = True
        engine._begin_vote()
        for _ in range(100):
            req = engine.next_action()
            if req is None or req["type"] != "vote":
                break
            seat = req["seats"][0]
            target = None
            if seat == 2:
                target = 4
            elif seat == 5:
                target = 1
            self.assertTrue(engine.submit(seat, target))
        results = [e for e in state.events if e["type"] == "vote_result"]
        self.assertTrue(results)
        payload = results[-1]["payload"]
        self.assertAlmostEqual(payload["counts"].get("4", 0), 1.5)
        self.assertEqual(payload["exiled"], 4)


if __name__ == "__main__":
    unittest.main()
