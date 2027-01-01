# -*- coding: utf-8 -*-
"""
角色 / 板子规范化与比对

两种规范化：
    normalize_character  只留比对用的基础字段 name / camp / desc / tags
    snapshot_character   基础字段 + id / abilities / params / meta
                         （持久化、板子引用、mod 导出都用它，字段不丢）

比对：
    same_character       基础字段一致
    same_character_full  全字段一致（mod 导入去重）
"""

import copy


# ==================== 角色 ====================
def normalize_character(c):
    """提取可比较的基础字段"""
    if not isinstance(c, dict):
        return {}
    return {
        "name": (c.get("name") or "").strip(),
        "camp": (c.get("camp") or "").strip(),
        "desc": (c.get("desc") or "").strip(),
        "tags": list(c.get("tags") or []),
    }


def snapshot_character(c):
    """
    完整规范化快照：基础字段 + id / abilities / params / meta

    和 normalize_character 的区别：
        · abilities 为空表示「未显式声明」，由 core.roles.infer_abilities 按
          camp + tags 动态推断，不在这里冻结推断结果
        · id 缺省时按 name 派生，保证每个角色都有稳定标识
    """
    base = normalize_character(c)
    if not base:
        return {}

    abilities = c.get("abilities")
    if not isinstance(abilities, (list, tuple)):
        abilities = []
    abilities = [a for a in abilities if isinstance(a, str) and a.strip()]

    params = c.get("params")
    if not isinstance(params, dict):
        params = {}

    meta = c.get("meta")
    if not isinstance(meta, dict):
        meta = {}

    base["id"] = ((c.get("id") or "").strip()
                  or base["name"].lower() or "unnamed")
    base["abilities"] = abilities
    base["params"] = copy.deepcopy(params)
    base["meta"] = copy.deepcopy(meta)
    return base


def full_normalize(c):
    """完整规范化，含 abilities / params / id / meta"""
    return snapshot_character(c)


def _sorted_tags(d):
    out = dict(d)
    out["tags"] = sorted(out.get("tags") or [])
    return out


def same_character(a, b):
    """基础字段一致 → 视为同一角色（标签顺序不影响判断）"""
    return (_sorted_tags(normalize_character(a))
            == _sorted_tags(normalize_character(b)))


def same_character_full(a, b):
    """全部字段一致 → 用于 mod 导入去重（标签顺序不影响判断）"""
    return (_sorted_tags(full_normalize(a))
            == _sorted_tags(full_normalize(b)))


# ==================== 板子 ====================
def normalize_board(b):
    """提取板子的可比较字段"""
    if not isinstance(b, dict):
        return {}

    roles = []
    for r in b.get("roles") or []:
        if not isinstance(r, dict):
            continue
        role = r.get("role")
        role = snapshot_character(role) if isinstance(role, dict) else {}
        try:
            cnt = int(r.get("count", 0))
        except (TypeError, ValueError):
            cnt = 0
        if role.get("name") and cnt > 0:
            roles.append({"role": role, "count": cnt})

    try:
        stars = int(b.get("stars", 0) or 0)
    except (TypeError, ValueError):
        stars = 0

    result = {
        "id": (b.get("id") or "").strip(),
        "name": (b.get("name") or "").strip(),
        "desc": (b.get("desc") or "").strip(),
        "stars": max(0, min(5, stars)),
        "tags": list(b.get("tags") or []),
        "roles": roles,
        "meta": copy.deepcopy(b.get("meta") or {}),
    }
    rules = b.get("rules")
    if isinstance(rules, dict) and rules:
        result["rules"] = copy.deepcopy(rules)
    overrides = b.get("role_overrides")
    if isinstance(overrides, dict) and overrides:
        result["role_overrides"] = copy.deepcopy(overrides)
    return result


def same_board(a, b):
    """板子名相同 + 角色构成相同 → 视为同一板子"""
    na = normalize_board(a)
    nb = normalize_board(b)
    if na.get("name") != nb.get("name"):
        return False
    sig_a = sorted(
        (r["role"].get("name", ""), r["count"]) for r in na["roles"]
    )
    sig_b = sorted(
        (r["role"].get("name", ""), r["count"]) for r in nb["roles"]
    )
    return sig_a == sig_b


# ==================== 迁移 ====================
def migrate_characters(characters):
    """老角色补全 abilities / params / id（不覆盖已有值）"""
    from core.roles import infer_abilities
    from core.schema import ABILITY_PARAM_DEFAULTS

    for c in characters:
        if not isinstance(c, dict):
            continue
        if not c.get("id"):
            c["id"] = (c.get("name") or "").strip().lower() or "unnamed"
        if not c.get("abilities"):
            c["abilities"] = sorted(infer_abilities(c))

        params = dict(c.get("params") or {})
        for ability in c.get("abilities") or []:
            defaults = ABILITY_PARAM_DEFAULTS.get(ability)
            if not defaults:
                continue
            merged = dict(defaults)
            merged.update(params.get(ability) or {})
            params[ability] = merged
        c["params"] = params

        meta = dict(c.get("meta") or {})
        meta.setdefault("version", 1)
        meta.setdefault("author", "")
        c["meta"] = meta
    return characters


def migrate_boards_to_full_roles(boards, characters):
    """旧板子 roles 从 name-only 迁移到完整角色 dict"""
    by_name = {}
    for c in characters:
        snap = snapshot_character(c)
        n = snap.get("name")
        if n:
            by_name[n] = snap

    new_boards = []
    for b in boards:
        if not isinstance(b, dict):
            continue
        old_roles = b.get("roles", []) or []
        new_roles = []
        for r in old_roles:
            if not isinstance(r, dict):
                continue

            try:
                cnt = int(r.get("count", 0))
            except (TypeError, ValueError):
                cnt = 0

            if isinstance(r.get("role"), dict) and r["role"]:
                role = snapshot_character(r["role"])
                # 板子里的引用以 CHA 的最新快照为准（补回 abilities / params）
                role = by_name.get(role.get("name"), role)
                if cnt > 0 and role:
                    new_roles.append({"role": role, "count": cnt})
                continue

            name = (r.get("name") or "").strip()
            role = by_name.get(name)
            if role and cnt > 0:
                new_roles.append({"role": role, "count": cnt})

        b["roles"] = new_roles
        b.pop("fingerprint", None)
        new_boards.append(b)
    return new_boards