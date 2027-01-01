# -*- coding: utf-8 -*-
"""
事件定义

每个事件是一个 dict：
    {
        "type":   事件类型字符串,
        "day":    第几天,
        "phase":  哪个阶段,
        "actor":  发起者座位号（None 表示系统事件）,
        "target": 目标座位号,
        "payload": 额外数据 dict,
    }

UI 消费 state.events 来渲染时间线、生成 LOG 描述、复盘。
"""

# ==================== 事件类型 ====================
EVENT_GAME_START = "game_start"
EVENT_GAME_OVER = "game_over"
EVENT_PHASE_CHANGE = "phase_change"

EVENT_WOLF_KILL = "wolf_kill"
EVENT_SEER_CHECK = "seer_check"
EVENT_WITCH_HEAL = "witch_heal"
EVENT_WITCH_POISON = "witch_poison"
EVENT_GUARD_PROTECT = "guard_protect"
EVENT_HUNTER_SHOOT = "hunter_shoot"
EVENT_IDIOT_FLIP = "idiot_flip"
EVENT_KNIGHT_DUEL = "knight_duel"

EVENT_PLAYER_DIE = "player_die"
EVENT_VOTE_CAST = "vote_cast"
EVENT_VOTE_RESULT = "vote_result"

# 警长竞选
EVENT_SHERIFF_START = "sheriff_start"
EVENT_SHERIFF_CANDIDATES = "sheriff_candidates"
EVENT_SHERIFF_VOTE_START = "sheriff_vote_start"
EVENT_SHERIFF_VOTE_CAST = "sheriff_vote_cast"
EVENT_SHERIFF_PK = "sheriff_pk"
EVENT_SHERIFF_RESULT = "sheriff_result"
EVENT_SHERIFF_REMOVED = "sheriff_removed"


# ==================== 阶段 ====================
PHASE_NIGHT = "night"
PHASE_DAY = "day"
PHASE_HUNTER = "hunter"
PHASE_SKILL = "skill"
PHASE_VOTE = "vote"
PHASE_SHERIFF = "sheriff"
PHASE_GAME_OVER = "game_over"


# ==================== 构造器 ====================
def make_event(type_, day, phase,
               actor=None, target=None, payload=None):
    return {
        "type": type_,
        "day": int(day),
        "phase": phase,
        "actor": actor,
        "target": target,
        "payload": payload or {},
    }