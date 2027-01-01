# -*- coding: utf-8 -*-
"""
角色 / 板子 / mod 的字段定义与默认值

新增字段时只改这里，下游通过 get_params 等函数统一读。
"""

# ==================== 角色默认值 ====================
CHARACTER_DEFAULTS = {
    "id": "",
    "name": "",
    "camp": "",
    "desc": "",
    "tags": [],
    "abilities": [],
    "params": {},
    "meta": {"version": 1, "author": ""},
}


# ==================== 技能参数默认值 ====================
ABILITY_PARAM_DEFAULTS = {
    "wolf_kill": {
        # 狼人每晚固定一刀（不再提供每晚刀数参数）
        "chat": True,
        "self_kill": True,
    },
    "seer_check": {
        "frequency": "nightly",
    },
    "witch_heal": {
        "uses": 1,
        # 仅首夜允许自救；其余夜晚一律不能自救
        "first_night_self_heal": True,
    },
    "witch_poison": {
        "uses": 1,
        "can_self_poison": True,
        "first_night": True,
        "same_night_as_heal": True,
    },
    "guard_protect": {
        "can_guard_self": True,
        "cannot_repeat_target": True,
        "block_poison": False,
    },
    "hunter_shoot": {
        "on_night_death": True,
        "on_vote_death": True,
        "on_duel_death": True,
        "on_hunter_death": True,
        "poison_blocks": False,
        "must_shoot": False,
    },
    "idiot_flip": {
        "uses": 1,
        "lose_vote": True,
        "immune_after_reveal": True,
    },
    "knight_duel": {
        "uses": 1,
        "on_miss_dies": True,
    },
}

# 参数取值类型（界面渲染参数编辑器用）：bool / int / choice
ABILITY_PARAM_CHOICES = {
    ("seer_check", "frequency"): ("nightly", "odd_night", "even_night"),
}


# ==================== 板子默认值 ====================
BOARD_DEFAULTS = {
    "id": "",
    "name": "",
    "desc": "",
    "stars": 0,
    "tags": [],
    "roles": [],
    "rules": {},
    "role_overrides": {},
    "meta": {"version": 1, "author": ""},
}


# ==================== mod 文件格式 ====================
MOD_MAGIC = "WPKM"
MOD_VERSION = "1.0"

MOD_TEMPLATE = {
    "magic": MOD_MAGIC,
    "version": MOD_VERSION,
    "meta": {
        "id": "",
        "name": "",
        "author": "",
        "description": "",
        "created": "",
        "requires": {"engine": ">=0.1"},
    },
    "characters": [],
    "boards": [],
    "rules": {},
}