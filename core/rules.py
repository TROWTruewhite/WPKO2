# -*- coding: utf-8 -*-
"""
对局规则（可由模组 / 板子 rules 字段覆盖）

默认值保持旧引擎行为不变；模组可以在 .wpkm 的 "rules" 里覆盖：

    "rules": {
        "win": {"mode": "parity"},        // parity | side（屠边）| all（屠城）
        "guard_heal_conflict": false,     // true = 同守同救死亡
        "vote": {
            "allow_self_vote": false,     // true = 允许投自己
            "allow_abstain": true,        // false = 必须投给别人，不能弃票
            "tie_mode": "no_exile"        // no_exile | random | revote
        }
    }

角色自身的行为（女巫开毒、猎人开枪、守卫挡毒……）放在角色 params 里，
板子可以用 board["role_overrides"] 单独覆盖某个角色的参数（见 core/roles.py）。

规则合并到每个板子的 board["rules"]（merge_mod_to_data 负责），
GameState 初始化时通过 normalize_rules() 统一读成完整 dict。
"""

import copy

WIN_MODE_PARITY = "parity"   # 狼人数 >= 好人数（旧版默认）
WIN_MODE_SIDE = "side"       # 屠边：神职全灭 或 村民全灭
WIN_MODE_ALL = "all"         # 屠城：好人全灭

WIN_MODES = (WIN_MODE_PARITY, WIN_MODE_SIDE, WIN_MODE_ALL)

# 平票处理
TIE_MODE_NO_EXILE = "no_exile"   # 平票无人出局（旧版默认）
TIE_MODE_RANDOM = "random"       # 平票者中随机出局一人
TIE_MODE_REVOTE = "revote"       # 平票者之间再投一轮，仍平票则无人出局

TIE_MODES = (TIE_MODE_NO_EXILE, TIE_MODE_RANDOM, TIE_MODE_REVOTE)

SHERIFF_VOTE_WEIGHT = 1.5

RULE_DEFAULTS = {
    "win": {"mode": WIN_MODE_PARITY},
    "guard_heal_conflict": False,
    "vote": {
        "allow_self_vote": False,
        "allow_abstain": True,
        "tie_mode": TIE_MODE_NO_EXILE,
    },
    # 警长：是否启用警长竞选 / 警长投票权重
    "sheriff": {
        "enabled": False,
        "vote_weight": SHERIFF_VOTE_WEIGHT,
    },
}


def _normalize_sheriff(raw):
    sheriff = copy.deepcopy(RULE_DEFAULTS["sheriff"])
    if isinstance(raw, bool):
        sheriff["enabled"] = raw
    elif isinstance(raw, dict):
        if "enabled" in raw:
            sheriff["enabled"] = bool(raw.get("enabled"))
        try:
            w = float(raw.get("vote_weight", SHERIFF_VOTE_WEIGHT))
            if 0.5 <= w <= 5:
                sheriff["vote_weight"] = w
        except (TypeError, ValueError):
            pass
    return sheriff


def _normalize_vote(raw):
    vote = copy.deepcopy(RULE_DEFAULTS["vote"])
    if isinstance(raw, dict):
        if "allow_self_vote" in raw:
            vote["allow_self_vote"] = bool(raw.get("allow_self_vote"))
        if "allow_abstain" in raw:
            vote["allow_abstain"] = bool(raw.get("allow_abstain"))
        mode = raw.get("tie_mode")
        if isinstance(mode, str) and mode in TIE_MODES:
            vote["tie_mode"] = mode
    elif isinstance(raw, str) and raw in TIE_MODES:
        vote["tie_mode"] = raw
    return vote


def normalize_rules(raw):
    """把板子/模组里的 rules 合并成完整的规则 dict"""
    rules = copy.deepcopy(RULE_DEFAULTS)
    if isinstance(raw, dict):
        win = raw.get("win")
        if isinstance(win, dict):
            mode = win.get("mode")
            if isinstance(mode, str) and mode in WIN_MODES:
                rules["win"]["mode"] = mode
        elif isinstance(win, str) and win in WIN_MODES:
            rules["win"]["mode"] = win

        if "guard_heal_conflict" in raw:
            rules["guard_heal_conflict"] = bool(
                raw.get("guard_heal_conflict"))

        if "vote" in raw:
            rules["vote"] = _normalize_vote(raw.get("vote"))

        if "sheriff" in raw:
            rules["sheriff"] = _normalize_sheriff(raw.get("sheriff"))

        # 保留模组自定义的其他规则字段，方便后续扩展
        for k, v in raw.items():
            if k not in rules:
                rules[k] = copy.deepcopy(v)
    return rules


def get_win_mode(rules):
    if isinstance(rules, dict):
        win = rules.get("win")
        if isinstance(win, dict):
            mode = win.get("mode")
            if mode in WIN_MODES:
                return mode
        elif isinstance(win, str) and win in WIN_MODES:
            return win
    return WIN_MODE_PARITY


def get_sheriff_rules(rules):
    """读警长规则（缺省时回落为未启用）"""
    sheriff = copy.deepcopy(RULE_DEFAULTS["sheriff"])
    if isinstance(rules, dict) and "sheriff" in rules:
        sheriff = _normalize_sheriff(rules.get("sheriff"))
    return sheriff


def get_vote_rules(rules):
    """读投票规则（缺省时回落到默认值）"""
    vote = copy.deepcopy(RULE_DEFAULTS["vote"])
    if isinstance(rules, dict) and "vote" in rules:
        vote.update(_normalize_vote(rules.get("vote")))
    return vote
