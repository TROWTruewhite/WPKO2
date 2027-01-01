# -*- coding: utf-8 -*-
"""核心引擎与当前板子配置（boards.json / 内置模组）的兼容性测试"""

import copy
import json
import random
import unittest
from pathlib import Path

from core.game_state import create_game


ROOT = Path(__file__).resolve().parent.parent


def _boards():
    boards = []
    path = ROOT / "boards.json"
    if path.is_file():
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            boards.extend(b for b in data if isinstance(b, dict))
    mod_path = ROOT / "mods" / "builtin_standard.wpkm"
    if mod_path.is_file():
        mod = json.loads(mod_path.read_text(encoding="utf-8"))
        boards.extend(b for b in (mod.get("boards") or [])
                      if isinstance(b, dict))
    return boards


def _autoplay(board, seed):
    state, engine = create_game(board, seed=seed)
    engine.start()
    rng = random.Random(seed * 97 + 13)
    steps = 0
    seen_types = set()
    while steps < 1200:
        req = engine.next_action()
        if req is None:
            break
        seen_types.add(req.get("type"))
        targets = list(req.get("targets") or [])
        allow_skip = bool(req.get("allow_skip"))
        if allow_skip and (not targets or rng.random() < 0.2):
            target = None
        else:
            target = rng.choice(targets) if targets else None
        seat = req["seats"][0] if req.get("seats") else 0
        if not engine.submit(seat, target):
            raise AssertionError(
                f"submit rejected: type={req.get('type')} "
                f"seat={seat} target={target} req={req}")
        steps += 1
    return state, engine, steps, seen_types


class BoardCompatibilityTests(unittest.TestCase):
    def test_current_boards_autoplay_finish(self):
        boards = _boards()
        self.assertTrue(boards, "未找到可测试的板子配置")
        for board in boards:
            name = board.get("name") or "unnamed"
            for seed in (1, 5, 9):
                with self.subTest(board=name, seed=seed):
                    state, engine, steps, _types = _autoplay(board, seed)
                    self.assertTrue(
                        engine.is_finished(),
                        f"{name} seed={seed} 在 {steps} 步内未结束")
                    self.assertIn(state.winner, ("wolf", "good"))
                    self.assertLess(steps, 1200)

    def test_non_contiguous_seats_supported(self):
        """联机房间座位号可能不连续（如 1 号 + 3 号），核心需按实际座位发牌"""
        boards = _boards()
        if not boards:
            self.skipTest("没有板子配置")
        std = next((b for b in boards if b.get("name") == "12 人标准局"),
                   boards[0])
        pick = {}
        for entry in std.get("roles") or []:
            role = entry.get("role")
            if isinstance(role, dict):
                pick.setdefault(role.get("name"), role)
        if "狼人" not in pick or "村民" not in pick:
            self.skipTest("标准局缺少狼人/村民")
        board = {
            "name": "不连续座位测试",
            "roles": [
                {"role": copy.deepcopy(pick["狼人"]), "count": 1},
                {"role": copy.deepcopy(pick["村民"]), "count": 1},
            ],
            "rules": {},
        }
        assignments = {
            1: copy.deepcopy(pick["狼人"]),
            3: copy.deepcopy(pick["村民"]),
        }
        state, engine = create_game(
            board, names=["甲", "", "丙"], assignments=assignments)
        engine.start()
        steps = 0
        while steps < 50:
            req = engine.next_action()
            if req is None:
                break
            seat = req["seats"][0]
            target = (req.get("targets") or [None])[0]
            self.assertTrue(engine.submit(seat, target), req)
            steps += 1
        self.assertTrue(engine.is_finished())
        self.assertEqual(sorted(p.seat for p in state.players), [1, 3])
        self.assertIn(state.winner, ("wolf", "good"))


if __name__ == "__main__":
    unittest.main()
