# -*- coding: utf-8 -*-
"""
WPK 模组文件（.wpkm）加载 / 保存 / 校验 / 合并到 data

公开接口：
    load_mod(path)                 → mod dict
    save_mod(path, mod)
    validate_mod(mod)              → (ok, errors)
    merge_mod_to_data(mod, data)   → (new_data, summary)
    new_mod_template()             → 空白模组 dict
"""

import copy
import json
import os
from datetime import datetime

from common.character_utils import (
    snapshot_character, same_character_full,
    normalize_board, same_board,
)
from common.logger import get_logger
from .abilities import ability_exists
from .roles import infer_abilities, get_params
from .rules import WIN_MODES, TIE_MODES
from .schema import (
    MOD_MAGIC, MOD_VERSION, MOD_TEMPLATE, ABILITY_PARAM_DEFAULTS,
)

log = get_logger(__name__)


def _semantic_signature(role):
    """用于模组导入去重：按基础字段 + 实际生效技能 + 技能参数比较（忽略 id/meta 差异）"""
    snap = snapshot_character(role)
    if not snap:
        return None
    abilities = sorted(infer_abilities(snap))
    params = {a: get_params(snap, a) for a in abilities}
    return (
        snap.get("name"), snap.get("camp"), snap.get("desc"),
        tuple(snap.get("tags") or []),
        tuple(abilities),
        json.dumps(params, ensure_ascii=False, sort_keys=True, default=str),
    )


def _same_semantic_character(a, b):
    sig_a = _semantic_signature(a)
    return sig_a is not None and sig_a == _semantic_signature(b)


def _mark_roles_explicit(role):
    """模组里的 abilities 是显式声明的（空列表 = 没有技能，不再按 tags 推断）"""
    if not isinstance(role, dict):
        return
    meta = role.get("meta")
    if not isinstance(meta, dict):
        meta = {}
        role["meta"] = meta
    meta["explicit_abilities"] = True


def _merge_rules(top_rules, board_rules):
    """合并模组级与板子级规则；嵌套 dict（如 vote）按字段合并而非整块替换"""
    merged = copy.deepcopy(top_rules) if isinstance(top_rules, dict) else {}
    if isinstance(board_rules, dict):
        for k, v in board_rules.items():
            if isinstance(v, dict) and isinstance(merged.get(k), dict):
                merged[k].update(copy.deepcopy(v))
            else:
                merged[k] = copy.deepcopy(v)
    return merged


def normalize_role_overrides(raw):
    """板子 role_overrides 规整为 {角色key: {ability: {param: value}}}"""
    result = {}
    if not isinstance(raw, dict):
        return result
    for role_key, table in raw.items():
        key = str(role_key or "").strip()
        if not key or not isinstance(table, dict):
            continue
        cleaned = {}
        for ability, params in table.items():
            if not isinstance(params, dict):
                continue
            cleaned[str(ability)] = copy.deepcopy(params)
        if cleaned:
            result[key] = cleaned
    return result


def prepare_mod(mod):
    """规范化模组内存结构：标记显式技能声明（不修改原 dict）"""
    if not isinstance(mod, dict):
        return mod
    mod = copy.deepcopy(mod)
    for c in mod.get("characters") or []:
        _mark_roles_explicit(c)
    top_rules = mod.get("rules") if isinstance(mod.get("rules"), dict) else {}
    for b in mod.get("boards") or []:
        if not isinstance(b, dict):
            continue
        for entry in b.get("roles") or []:
            if isinstance(entry, dict) and isinstance(entry.get("role"), dict):
                _mark_roles_explicit(entry["role"])
        # 把模组级规则落到每张板子上，单张板子也可用自己的 rules 覆盖
        if top_rules or isinstance(b.get("rules"), dict):
            merged = _merge_rules(top_rules, b.get("rules"))
            if merged:
                b["rules"] = merged
        if "role_overrides" in b:
            cleaned = normalize_role_overrides(b.get("role_overrides"))
            if cleaned:
                b["role_overrides"] = cleaned
            else:
                b.pop("role_overrides", None)
    return mod


# ==================== 读写 ====================
def load_mod(path):
    """读取 .wpkm 文件；失败抛 ValueError"""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise ValueError(f"读取模组失败: {e}")

    if not isinstance(data, dict):
        raise ValueError("模组顶层必须是对象")
    if data.get("magic") != MOD_MAGIC:
        raise ValueError(
            f"不是 WPK 模组文件（magic 应为 {MOD_MAGIC}）"
        )

    data = prepare_mod(data)
    log.info(
        "加载模组: %s（%d 角色, %d 板子）",
        data.get("meta", {}).get("name", path),
        len(data.get("characters") or []),
        len(data.get("boards") or []),
    )
    return data


def _strip_internal_marker(role):
    if not isinstance(role, dict):
        return
    meta = role.get("meta")
    if isinstance(meta, dict):
        meta.pop("explicit_abilities", None)


def save_mod(path, mod):
    """写 .wpkm 文件"""
    mod = copy.deepcopy(mod or {})
    mod.setdefault("magic", MOD_MAGIC)
    mod.setdefault("version", MOD_VERSION)

    # 内部标记不写回模组文件
    for c in mod.get("characters") or []:
        _strip_internal_marker(c)
    for b in mod.get("boards") or []:
        if isinstance(b, dict):
            for entry in b.get("roles") or []:
                if isinstance(entry, dict):
                    _strip_internal_marker(entry.get("role"))

    meta = dict(mod.get("meta") or {})
    meta.setdefault("created", datetime.now().strftime("%Y-%m-%d"))
    mod["meta"] = meta

    d = os.path.dirname(os.path.abspath(path))
    if d:
        os.makedirs(d, exist_ok=True)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(mod, f, ensure_ascii=False, indent=2)
    log.info("保存模组: %s", path)


def new_mod_template():
    return copy.deepcopy(MOD_TEMPLATE)


# ==================== 校验 ====================
def validate_mod(mod):
    """返回 (ok, errors)"""
    errors = []
    if not isinstance(mod, dict):
        return False, ["顶层不是对象"]

    if mod.get("magic") != MOD_MAGIC:
        errors.append(f"magic 必须是 {MOD_MAGIC}")

    if not isinstance(mod.get("characters"), list):
        errors.append("characters 必须是数组")

    if not isinstance(mod.get("boards"), list):
        errors.append("boards 必须是数组")

    meta = mod.get("meta")
    if meta is not None and not isinstance(meta, dict):
        errors.append("meta 必须是对象")

    # ---- 角色 ----
    seen_ids = set()
    for i, c in enumerate(mod.get("characters") or []):
        if not isinstance(c, dict):
            errors.append(f"characters[{i}] 不是对象")
            continue
        if not (c.get("name") or "").strip():
            errors.append(f"characters[{i}] 缺少 name")

        cid = (c.get("id") or "").strip()
        if cid:
            if cid in seen_ids:
                errors.append(f"characters[{i}] 的 id 重复: {cid}")
            seen_ids.add(cid)

        if "abilities" in c and not isinstance(c.get("abilities"), list):
            errors.append(f"characters[{i}] 的 abilities 必须是数组")
            continue
        for ability in c.get("abilities") or []:
            if not isinstance(ability, str) or not ability_exists(ability):
                errors.append(
                    f"characters[{i}] 使用了核心不支持的技能: {ability}")
        if "params" in c and not isinstance(c.get("params"), dict):
            errors.append(f"characters[{i}] 的 params 必须是对象")

    # ---- 板子 ----
    for i, b in enumerate(mod.get("boards") or []):
        if not isinstance(b, dict):
            errors.append(f"boards[{i}] 不是对象")
            continue
        if not (b.get("name") or "").strip():
            errors.append(f"boards[{i}] 缺少 name")
        if not isinstance(b.get("roles"), list):
            errors.append(f"boards[{i}] 缺少 roles 数组")
            continue

        total = 0
        for j, entry in enumerate(b.get("roles") or []):
            if not isinstance(entry, dict):
                errors.append(f"boards[{i}].roles[{j}] 不是对象")
                continue
            role = entry.get("role")
            if not isinstance(role, dict) or not (role.get("name") or "").strip():
                errors.append(f"boards[{i}].roles[{j}] 缺少 role.name")
                continue
            try:
                cnt = int(entry.get("count", 0))
            except (TypeError, ValueError):
                cnt = 0
            if cnt <= 0:
                errors.append(f"boards[{i}].roles[{j}] 的 count 必须大于 0")
            total += max(0, cnt)
            for ability in role.get("abilities") or []:
                if not isinstance(ability, str) or not ability_exists(ability):
                    errors.append(
                        f"boards[{i}].roles[{j}] 使用了核心不支持的技能: "
                        f"{ability}")
        if total <= 0:
            errors.append(f"boards[{i}] 没有配置任何角色")

    # ---- 规则 ----
    def _check_rules(rules, where):
        if rules is None:
            return
        if not isinstance(rules, dict):
            errors.append(f"{where} 必须是对象")
            return
        win = rules.get("win")
        mode = win.get("mode") if isinstance(win, dict) else win
        if (win is not None and mode is not None
                and mode not in WIN_MODES):
            errors.append(
                f"{where}.win 模式无效: {mode}（可选 {'/'.join(WIN_MODES)}）")
        vote = rules.get("vote")
        if vote is not None:
            if not isinstance(vote, (dict, str)):
                errors.append(f"{where}.vote 必须是对象或平票模式字符串")
            elif isinstance(vote, str):
                if vote not in TIE_MODES:
                    errors.append(
                        f"{where}.vote 无效: {vote}"
                        f"（可选 {'/'.join(TIE_MODES)}）")
            else:
                for flag in ("allow_self_vote", "allow_abstain"):
                    if flag in vote and not isinstance(vote.get(flag), bool):
                        errors.append(f"{where}.vote.{flag} 必须是布尔值")
                tie = vote.get("tie_mode")
                if tie is not None and tie not in TIE_MODES:
                    errors.append(
                        f"{where}.vote.tie_mode 无效: {tie}"
                        f"（可选 {'/'.join(TIE_MODES)}）")
        sheriff = rules.get("sheriff")
        if sheriff is not None:
            if isinstance(sheriff, bool):
                pass
            elif not isinstance(sheriff, dict):
                errors.append(f"{where}.sheriff 必须是布尔值或对象")
            else:
                if "enabled" in sheriff and not isinstance(
                        sheriff.get("enabled"), bool):
                    errors.append(f"{where}.sheriff.enabled 必须是布尔值")
                if "vote_weight" in sheriff:
                    try:
                        w = float(sheriff.get("vote_weight"))
                        if not (0.5 <= w <= 5):
                            raise ValueError
                    except (TypeError, ValueError):
                        errors.append(
                            f"{where}.sheriff.vote_weight 必须是 0.5~5 的数字")

    _check_rules(mod.get("rules"), "rules")

    # ---- 板子级规则 / 角色特性覆盖 ----
    for i, b in enumerate(mod.get("boards") or []):
        if not isinstance(b, dict):
            continue
        if "rules" in b:
            _check_rules(b.get("rules"), f"boards[{i}].rules")
        overrides = b.get("role_overrides")
        if overrides is not None:
            if not isinstance(overrides, dict):
                errors.append(f"boards[{i}].role_overrides 必须是对象")
                continue
            for role_key, table in overrides.items():
                if not isinstance(table, dict):
                    errors.append(
                        f"boards[{i}].role_overrides.{role_key} 必须是对象")
                    continue
                for ability, params in table.items():
                    if not ability_exists(ability):
                        errors.append(
                            f"boards[{i}].role_overrides.{role_key} "
                            f"使用了核心不支持的技能: {ability}")
                        continue
                    if not isinstance(params, dict):
                        errors.append(
                            f"boards[{i}].role_overrides.{role_key}.{ability}"
                            " 必须是对象")
                        continue
                    allowed = ABILITY_PARAM_DEFAULTS.get(ability, {})
                    for pkey in params:
                        # 兼容旧模组参数名：女巫解药旧字段、狼刀旧的 per_night
                        legacy = (
                            (ability == "witch_heal"
                             and pkey == "can_self_heal")
                            or (ability == "wolf_kill"
                                and pkey == "per_night")
                        )
                        if pkey not in allowed and not legacy:
                            errors.append(
                                f"boards[{i}].role_overrides.{role_key}."
                                f"{ability} 未知参数: {pkey}")

    return len(errors) == 0, errors


# ==================== 合并到 data ====================
def merge_mod_to_data(mod, data):
    """
    把 mod 合并进 data 结构，按内容去重
    返回 (new_data, summary)

    summary = {
        "characters_added": n,
        "characters_skipped": n,
        "boards_added": n,
        "boards_skipped": n,
    }
    """
    mod = prepare_mod(mod or {})
    data = dict(data or {})
    chars = list(data.get("characters") or [])
    boards = list(data.get("boards") or [])
    mod_rules = mod.get("rules") if isinstance(mod.get("rules"), dict) else {}

    summary = {
        "characters_added": 0,
        "characters_skipped": 0,
        "boards_added": 0,
        "boards_skipped": 0,
    }

    for c in mod.get("characters") or []:
        c = snapshot_character(c)
        if not c.get("name"):
            summary["characters_skipped"] += 1
            continue
        if any(same_character_full(c, e)
               or _same_semantic_character(c, e) for e in chars):
            summary["characters_skipped"] += 1
            continue
        chars.append(c)
        summary["characters_added"] += 1

    for b in mod.get("boards") or []:
        raw_rules = b.get("rules") if isinstance(b, dict) else None
        merged_rules = _merge_rules(mod_rules, raw_rules)
        b = normalize_board(b)
        if merged_rules:
            b["rules"] = merged_rules
        if not b.get("name"):
            summary["boards_skipped"] += 1
            continue
        if any(same_board(b, e) for e in boards):
            summary["boards_skipped"] += 1
            continue
        boards.append(b)
        summary["boards_added"] += 1

    data["characters"] = chars
    data["boards"] = boards

    log.info(
        "模组合并完成：角色 +%d / 跳过 %d，板子 +%d / 跳过 %d",
        summary["characters_added"], summary["characters_skipped"],
        summary["boards_added"], summary["boards_skipped"],
    )
    return data, summary