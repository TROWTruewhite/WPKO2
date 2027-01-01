# -*- coding: utf-8 -*-
"""
游戏核心统一入口（门面）

分工：
    state.py    数据 —— Player / GameState / build_players_from_board
    engine.py   流程 —— GameEngine（next_action / submit）
    roles.py    能力 —— 技能常量 / infer_abilities / extract_night_order
    win.py      胜负 —— check_win / apply_win

外部（UI、脚本、测试）只从本模块导入：

    state, engine = create_game(board, names=None, seed=None)
    engine.start()
    req = engine.next_action()
    engine.submit(seat, target)
"""

from .abilities import (
    AbilityDef, register_ability, ability_exists, ability_ids,
)
from .engine import GameEngine
from .roles import (
    infer_abilities, get_params, merge_params, board_role_overrides,
    extract_night_order, is_wolf, is_good, is_god,
)
from .rules import normalize_rules, get_vote_rules, RULE_DEFAULTS, TIE_MODES
from .state import GameState, Player, build_players_from_board
from .win import check_win

__all__ = [
    "GameEngine", "GameState", "Player",
    "create_game", "build_players_from_board",
    "infer_abilities", "get_params", "merge_params",
    "board_role_overrides", "extract_night_order",
    "is_wolf", "is_good", "is_god", "check_win",
    "AbilityDef", "register_ability", "ability_exists", "ability_ids",
    "normalize_rules", "get_vote_rules", "RULE_DEFAULTS", "TIE_MODES",
]


def create_game(board, names=None, seed=None, assignments=None):
    """
    发牌 + 建局，返回 (state, engine)。

    board        CON 导出的板子 dict（roles 里是完整角色快照）
    names        可选，按座位号给玩家名，不足用「玩家N」补
    seed         可选，固定随机种子便于复现
    assignments  可选，{座位号: 角色 dict}；提供时按分发结果建局（不随机）
    """
    players = build_players_from_board(
        board, names=names, seed=seed, assignments=assignments)
    state = GameState(players, board=board)
    return state, GameEngine(state)
