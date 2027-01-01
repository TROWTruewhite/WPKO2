# -*- coding: utf-8 -*-
"""
技能常量 + 能力推断 + 板子顺序提取

设计原则：
    · 技能清单来自 core.abilities 注册表（新增技能只改注册表与引擎处理器）
    · 能力推断：
        1. role["meta"]["explicit_abilities"] 为真 → abilities 列表权威（可为空）
        2. role["abilities"] 非空 → 直接用（只保留核心认识的技能）
        3. 否则按 camp + tags 兜底推断（兼容旧数据里 abilities 为空的角色）
    · 板子里 roles 列表的顺序 = 夜晚行动顺序
"""

from .abilities import (
    ability_exists, ability_ids, night_abilities, day_abilities,
    team_abilities, is_team_ability,
)

# ==================== 技能常量 ====================
ABILITY_WOLF_CHAT = "wolf_chat"            # 狼人频道（非行动）
ABILITY_WOLF_KILL = "wolf_kill"            # 狼人夜晚击杀
ABILITY_SEER_CHECK = "seer_check"          # 预言家查验
ABILITY_WITCH_HEAL = "witch_heal"          # 女巫解药
ABILITY_WITCH_POISON = "witch_poison"      # 女巫毒药
ABILITY_GUARD_PROTECT = "guard_protect"    # 守卫守护
ABILITY_HUNTER_SHOOT = "hunter_shoot"      # 猎人开枪
ABILITY_IDIOT_FLIP = "idiot_flip"          # 白痴翻牌
ABILITY_KNIGHT_DUEL = "knight_duel"        # 骑士决斗

ALL_ABILITIES = ability_ids()
NIGHT_ACTION_ABILITIES = night_abilities()
DAY_ACTION_ABILITIES = day_abilities()
TEAM_ABILITIES = team_abilities()


# ==================== 阵营判断 ====================
def is_wolf(role):
    camp = (role.get("camp") or "")
    return "狼" in camp


def is_good(role):
    return not is_wolf(role)


def is_god(role):
    """神职：非狼人且拥有至少一个核心技能（村民 / 纯白板不算）"""
    if not isinstance(role, dict) or is_wolf(role):
        return False
    return bool(infer_abilities(role))


# ==================== 能力推断 ====================
def infer_abilities(role):
    """
    从角色 dict 推断技能集合。
    优先级：
        1. meta.explicit_abilities 为真 → abilities 列表（即使为空也权威）
        2. abilities 非空 → 直接用
        3. camp + tags 推断
        4. 兜底：无技能
    """
    if not isinstance(role, dict):
        return set()

    explicit = role.get("abilities")
    meta = role.get("meta") if isinstance(role.get("meta"), dict) else {}
    if meta.get("explicit_abilities"):
        if not isinstance(explicit, (list, tuple)):
            return set()
        return {a for a in explicit if isinstance(a, str)
                and ability_exists(a)}

    if isinstance(explicit, (list, tuple)) and explicit:
        return {a for a in explicit if isinstance(a, str)
                and ability_exists(a)}

    abilities = set()
    tags = set(role.get("tags") or [])

    if is_wolf(role):
        abilities.add(ABILITY_WOLF_CHAT)
        if "attack" in tags or "night" in tags:
            abilities.add(ABILITY_WOLF_KILL)
        return abilities

    if "info" in tags and "night" in tags:
        abilities.add(ABILITY_SEER_CHECK)

    if "heal" in tags:
        abilities.add(ABILITY_WITCH_HEAL)
        abilities.add(ABILITY_WITCH_POISON)

    if "protect" in tags and "night" in tags:
        abilities.add(ABILITY_GUARD_PROTECT)

    if ("attack" in tags
            and "day" in tags
            and "heal" not in tags
            and "info" not in tags):
        abilities.add(ABILITY_HUNTER_SHOOT)

    return abilities


# ==================== 板子顺序提取 ====================
def extract_night_order(board):
    """
    从板子里提取夜晚行动顺序。

    板子结构：
        {"roles": [
            {"role": {"name": "守卫", "abilities": ["guard_protect"], ...}, "count": 1},
            {"role": {"name": "狼人", "abilities": ["wolf_kill"], ...}, "count": 4},
            {"role": {"name": "预言家", "abilities": ["seer_check"], ...}, "count": 1},
            {"role": {"name": "女巫", "abilities": ["witch_heal", "witch_poison"], ...}, "count": 1},
        ]}

    返回：
        [
            {"role_name": "守卫", "ability": "guard_protect", "team": False, "role_id": ...},
            {"role_name": "狼人", "ability": "wolf_kill", "team": True, "role_id": ...},
            ...
        ]

    同一角色内技能按 abilities 注册表的 order 排序（女巫 heal 先于 poison）。
    团队技能只保留一次；同一角色在板子里出现多条时也只保留一个行动槽。
    """
    order = []
    seen_team = set()
    seen_slots = set()

    for entry in board.get("roles", []) or []:
        role = entry.get("role")
        if not isinstance(role, dict):
            continue
        abilities = infer_abilities(role)
        role_id = get_character_id(role)

        for ability in NIGHT_ACTION_ABILITIES:
            if ability not in abilities:
                continue
            is_team = ability in TEAM_ABILITIES
            if is_team:
                if ability in seen_team:
                    continue
                seen_team.add(ability)
                key = (ability, None)
            else:
                key = (ability, role_id)
            if key in seen_slots:
                continue
            seen_slots.add(key)
            order.append({
                "role_name": role.get("name", ""),
                "role_id": role_id,
                "ability": ability,
                "team": is_team,
            })

    return order


# ==================== 参数读取 ====================
def merge_params(role, ability, overrides=None):
    """
    合并技能参数：schema 默认值 ← 角色 params ← 板子覆盖（overrides）

    overrides 是「某个角色」的覆盖表：{ability: {param: value}}，
    来自 board["role_overrides"]，由 Player 持有并传给 get_params。
    """
    from .schema import ABILITY_PARAM_DEFAULTS

    merged = dict(ABILITY_PARAM_DEFAULTS.get(ability) or {})
    role_params = role.get("params") if isinstance(role, dict) else {}
    if isinstance(role_params, dict) and isinstance(role_params.get(ability), dict):
        merged.update(_upgrade_legacy_params(ability, role_params[ability]))
    if isinstance(overrides, dict) and isinstance(overrides.get(ability), dict):
        merged.update(_upgrade_legacy_params(ability, overrides[ability]))
    return merged


def _upgrade_legacy_params(ability, params):
    """兼容旧参数名：女巫解药旧字段 can_self_heal → first_night_self_heal"""
    if not isinstance(params, dict):
        return params
    if ability == "witch_heal" and "can_self_heal" in params:
        upgraded = dict(params)
        legacy = bool(upgraded.pop("can_self_heal"))
        upgraded.setdefault("first_night_self_heal", legacy)
        return upgraded
    if ability == "wolf_kill" and "per_night" in params:
        # 狼人每晚固定一刀，忽略旧模组里的 per_night
        upgraded = dict(params)
        upgraded.pop("per_night", None)
        return upgraded
    return params


def get_params(role, ability, key=None, default=None, overrides=None):
    """
    读技能参数：
        get_params(role, "witch_heal", "uses")  → 1
        get_params(role, "witch_heal")          → {uses: 1, first_night_self_heal: False}
    未在角色里声明该技能时回落到 ABILITY_PARAM_DEFAULTS；
    传了 overrides（板子覆盖）时优先级最高。
    """
    merged = merge_params(role, ability, overrides)

    if key is None:
        return merged
    return merged.get(key, default)


def board_role_overrides(board, role):
    """从板子 role_overrides 里取出该角色的覆盖表（按 id 或名字匹配）"""
    if not isinstance(board, dict) or not isinstance(role, dict):
        return {}
    table = board.get("role_overrides")
    if not isinstance(table, dict):
        return {}
    cid = get_character_id(role)
    name = (role.get("name") or "").strip()
    for key in (cid, name):
        if key and isinstance(table.get(key), dict):
            return table[key]
    return {}


def get_character_id(role):
    """稳定标识：优先 id，否则 name 小写"""
    if not isinstance(role, dict):
        return ""
    cid = (role.get("id") or "").strip()
    if cid:
        return cid
    return (role.get("name") or "").strip().lower() or "unnamed"
