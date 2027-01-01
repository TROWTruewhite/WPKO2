# -*- coding: utf-8 -*-
"""
胜负判定

支持 rules.win.mode：
    parity（默认） 狼人数 ≥ 好人数 → 狼人胜（旧版行为）
    side   屠边     神职全灭 或 村民全灭 → 狼人胜
    all    屠城     好人全灭 → 狼人胜
狼人全死始终 → 好人胜。

check_win(state) 返回 "wolf" / "good" / None，不修改 state。
"""

from .events import PHASE_GAME_OVER
from .roles import is_god, is_wolf
from .rules import get_win_mode, WIN_MODE_SIDE, WIN_MODE_ALL


def _board_has_villagers(state):
    """板子里是否配置了非神职好人（决定屠边规则是否检查村民边）"""
    board = getattr(state, "board", None) or {}
    roles = board.get("roles") if isinstance(board, dict) else None
    if isinstance(roles, list) and roles:
        for entry in roles:
            role = entry.get("role") if isinstance(entry, dict) else None
            if (isinstance(role, dict)
                    and not is_wolf(role) and not is_god(role)):
                return True
        return False
    for p in state.players:
        if not p.is_wolf and not is_god(p.role):
            return True
    return False


def check_win(state):
    wolves = state.alive_wolves()
    goods = state.alive_goods()

    if not wolves:
        return "good"

    mode = get_win_mode(getattr(state, "rules", None))

    if mode == WIN_MODE_ALL:
        return "wolf" if not goods else None

    if mode == WIN_MODE_SIDE:
        gods = [p for p in goods if is_god(p.role)]
        villagers = [p for p in goods if not is_god(p.role)]
        if not gods:
            return "wolf"
        if _board_has_villagers(state) and not villagers:
            return "wolf"
        return None

    # parity：狼人数 ≥ 好人数
    if len(wolves) >= len(goods):
        return "wolf"
    return None


def apply_win(state, winner, reason=""):
    """如果已经分胜负，标记 state 并推送 GAME_OVER 事件"""
    from .events import make_event, EVENT_GAME_OVER

    if winner is None or state.winner is not None:
        return False

    state.winner = winner
    state.phase = PHASE_GAME_OVER

    state.push_event(make_event(
        EVENT_GAME_OVER,
        state.day,
        PHASE_GAME_OVER,
        payload={"winner": winner, "reason": reason},
    ))
    return True
