# -*- coding: utf-8 -*-
"""
技能注册表（core 的扩展点）

把技能的静态元信息（阶段 / 是否团队 / 排序 / 默认参数）集中在这里，
engine / roles / schema / mod 校验都从这里读取；新增技能时只要：

    1. 在 abilities.py 用 register_ability() 注册一个 AbilityDef
    2. 在 schema.py 的 ABILITY_PARAM_DEFAULTS 里补默认参数
    3. 在 engine.py 对应的处理表里注册夜晚目标 / 结算逻辑
       （夜晚技能）或白天请求逻辑（白天技能）

阶段：
    night    夜晚需要提交一次动作（狼刀、查验、解药、毒药、守护）
    day      白天可主动发动的技能（骑士决斗）
    passive  非主动技能（狼人频道、猎人开枪、白痴翻牌等由事件触发）
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class AbilityDef:
    id: str
    label_key: str = ""       # i18n key（UI 日志用，可留空）
    phase: str = "passive"    # night / day / passive
    team: bool = False        # 多人共享一个行动槽（狼刀）
    order: int = 100          # 同一角色内多个技能的先后顺序


_ABILITIES = {}


def register_ability(ability_id, *, label_key="", phase="passive",
                     team=False, order=100):
    """注册（或覆盖）一个技能定义"""
    if phase not in ("night", "day", "passive"):
        raise ValueError(f"未知技能阶段: {phase}")
    _ABILITIES[ability_id] = AbilityDef(
        id=ability_id, label_key=label_key or "",
        phase=phase, team=bool(team), order=int(order),
    )
    return _ABILITIES[ability_id]


def get_ability(ability_id):
    return _ABILITIES.get(ability_id)


def ability_exists(ability_id):
    return ability_id in _ABILITIES


def ability_ids():
    """按 order 排好序的全部技能 id"""
    return [a.id for a in sorted(_ABILITIES.values(), key=lambda x: x.order)]


def night_abilities():
    return [a.id for a in sorted(_ABILITIES.values(), key=lambda x: x.order)
            if a.phase == "night"]


def day_abilities():
    return [a.id for a in sorted(_ABILITIES.values(), key=lambda x: x.order)
            if a.phase == "day"]


def team_abilities():
    return {a.id for a in _ABILITIES.values() if a.team}


def is_team_ability(ability_id):
    a = _ABILITIES.get(ability_id)
    return bool(a and a.team)


# ==================== 内置技能 ====================
register_ability("wolf_chat", label_key="runner_ability_wolf_chat",
                 phase="passive", order=10)
register_ability("wolf_kill", label_key="runner_ability_wolf_kill",
                 phase="night", team=True, order=20)
register_ability("seer_check", label_key="runner_ability_seer_check",
                 phase="night", order=30)
register_ability("witch_heal", label_key="runner_ability_witch_heal",
                 phase="night", order=40)
register_ability("witch_poison", label_key="runner_ability_witch_poison",
                 phase="night", order=50)
register_ability("guard_protect", label_key="runner_ability_guard_protect",
                 phase="night", order=60)
register_ability("hunter_shoot", label_key="runner_ability_hunter_shoot",
                 phase="passive", order=70)
register_ability("idiot_flip", label_key="runner_ability_idiot_flip",
                 phase="passive", order=80)
register_ability("knight_duel", label_key="runner_ability_knight_duel",
                 phase="day", order=90)
