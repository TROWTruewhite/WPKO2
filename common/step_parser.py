# -*- coding: utf-8 -*-
"""对局步骤解析：简写 → 中文描述"""

import re

_PHASE_NIGHT = re.compile(r"^(?:N|n|夜|夜晚|night)\s*(\d+)$", re.I)
_PHASE_DAY = re.compile(r"^(?:D|d|天|白天|day)\s*(\d+)$", re.I)
# 模拟器句式（"1 夜 · 预言家查验：3 号 → 5 号" / "Night 1 · Seer check: …"）
_RUNNER_NIGHT_RE = re.compile(
    r"^(?:(\d+)\s*夜|night\s*(\d+))\s*[·：:]\s*(.+)$", re.I)
_RUNNER_DAY_RE = re.compile(
    r"^(?:(\d+)\s*天|day\s*(\d+))\s*[·：:]\s*(.+)$", re.I)
# 死亡/出局相关事件（供前端标红）
_DEATH_RE = re.compile(
    r"死亡|毒杀|放逐|带走|出局|袭击|开枪"
    r"|is out|died|poisoned|exiled|attack|shoot|killed",
    re.I,
)

_ACTIONS = [
    (re.compile(r"^(?:狼刀|刀|kill)\s*(\d+)$", re.I),
     "狼人袭击 {0} 号玩家"),
    (re.compile(r"^(?:验|查|check)\s*(\d+)$", re.I),
     "预言家查验 {0} 号玩家"),
    (re.compile(r"^(?:救|解|heal)\s*(\d+)$", re.I),
     "女巫使用解药救活 {0} 号玩家"),
    (re.compile(r"^(?:毒|poison)\s*(\d+)$", re.I),
     "女巫使用毒药毒杀 {0} 号玩家"),
    (re.compile(r"^(?:守|guard)\s*(\d+)$", re.I),
     "守卫守护 {0} 号玩家"),
    (re.compile(r"^(?:放逐|投|vote)\s*(\d+)$", re.I),
     "{0} 号玩家被投票放逐"),
    (re.compile(r"^(?:开|shoot)\s*(\d+)$", re.I),
     "猎人开枪带走 {0} 号玩家"),
    (re.compile(r"^(?:死|die)\s*(\d+)$", re.I),
     "{0} 号玩家死亡"),
]


def is_death_event(text):
    """判断一条事件是否涉及玩家死亡或出局。"""
    return bool(_DEATH_RE.search(str(text)))


def _render_action(line):
    """把简写动作渲染成中文描述；不匹配的自由文本原样返回。"""
    for pattern, tpl in _ACTIONS:
        m = pattern.match(line)
        if m:
            return tpl.format(m.group(1))
    return line


def parse_steps(raw_lines, general_phase="对局过程",
                night_fmt="第 {n} 夜", day_fmt="第 {n} 天"):
    """把记录归组为阶段。支持简写（N1/刀5）与模拟器句式（1 夜 · …）。

    general_phase: 没有阶段头时兜底使用的阶段名（便于上层做 i18n）。
    night_fmt / day_fmt: 阶段标题模板，用 {n} 占位天数（便于上层做 i18n）。
    """
    phases = []
    index = {}
    current = None

    def _ensure(name):
        nonlocal current
        if name not in index:
            index[name] = {"phase": name, "lines": []}
            phases.append(index[name])
        current = index[name]
        return current

    for raw in raw_lines or []:
        if not raw:
            continue
        line = str(raw).strip()
        if not line:
            continue

        m = _PHASE_NIGHT.match(line)
        if m:
            _ensure(night_fmt.format(n=m.group(1)))
            continue
        m = _PHASE_DAY.match(line)
        if m:
            _ensure(day_fmt.format(n=m.group(1)))
            continue
        m = _RUNNER_NIGHT_RE.match(line)
        if m:
            day = m.group(1) or m.group(2)
            _ensure(night_fmt.format(n=day))["lines"].append(
                _render_action(m.group(3)))
            continue
        m = _RUNNER_DAY_RE.match(line)
        if m:
            day = m.group(1) or m.group(2)
            _ensure(day_fmt.format(n=day))["lines"].append(
                _render_action(m.group(3)))
            continue
        if current is None:
            _ensure(general_phase)
        current["lines"].append(_render_action(line))

    return phases


def render_description(raw_lines, general_phase="对局过程"):
    phases = parse_steps(raw_lines, general_phase)
    blocks = []
    for ph in phases:
        block = [f"【{ph['phase']}】"] + ph["lines"]
        blocks.append("\n".join(block))
    return "\n\n".join(blocks)