# -*- coding: utf-8 -*-
"""
全局常量、默认数据、样式、字体选择

不包含语言表（语言表在 common/lang/*.json，i18n 在 common/i18n.py）
"""

import os

from PySide6.QtGui import QFontDatabase

from common.paths import data_home


# ==================== 窗口尺寸 ====================
TOPBAR_HEIGHT = 88
PANEL_HEADER_HEIGHT = 84  # 展开页面顶部标题条（Kits / Kill 横幅）固定高度
FOOTER_HEIGHT = 40
BUTTON_MARGIN = 92
PANEL_SIDE_MARGIN = 48     # 左右两个大面板到窗口左右边缘的边距
PANEL_BOTTOM_MARGIN = 48   # 面板底部到窗口底部的留白
AMP_SIZE = 40
GAP_AROUND_AMP = (BUTTON_MARGIN - AMP_SIZE) // 2


# ==================== 路径 ====================
_BASE_DIR = data_home()

CONFIG_PATH = os.path.join(_BASE_DIR, "config.json")
CHARACTERS_PATH = os.path.join(_BASE_DIR, "characters.json")
BOARDS_PATH = os.path.join(_BASE_DIR, "boards.json")
LOGS_PATH = os.path.join(_BASE_DIR, "logs.json")
DATA_PATH = os.path.join(_BASE_DIR, "data.json")   # 旧版合并数据，仅用于一次性迁移
ACCOUNT_PATH = os.path.join(_BASE_DIR, "accounts.json")


# ==================== 字体 ====================
FONT_CANDIDATES = [
    "Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC",
    "Noto Sans CJK SC", "WenQuanYi Micro Hei",
]


def pick_font(candidates, fallback="sans-serif"):
    """从候选列表里挑第一个系统可用的字体族，都没有就返回 fallback"""
    families = set(QFontDatabase.families())
    for name in candidates:
        if name in families:
            return name
    return fallback


# ==================== 默认角色 ====================
DEFAULT_CHARACTERS = [
    {"name": "狼人", "camp": "狼人阵营",
     "desc": "每晚与同伴共同袭击一名玩家。狼人阵营的核心角色，"
             "需要在白天伪装成好人。",
     "tags": ["attack", "night", "open_eye"]},
    {"name": "村民", "camp": "好人阵营",
     "desc": "没有特殊能力的普通村民。依靠推理、发言和投票"
             "帮助好人阵营找出狼人。",
     "tags": ["close_eye", "day"]},
    {"name": "预言家", "camp": "好人阵营",
     "desc": "每晚可以查验一名玩家的阵营。是好人阵营最重要的"
             "信息来源之一。",
     "tags": ["info", "night", "open_eye"]},
    {"name": "女巫", "camp": "好人阵营",
     "desc": "拥有一瓶解药和一瓶毒药。解药可以救活夜晚被袭击的"
             "玩家，毒药可以毒杀一名玩家。",
     "tags": ["heal", "attack", "night", "open_eye"]},
    {"name": "猎人", "camp": "好人阵营",
     "desc": "死亡时可以开枪带走一名玩家。即使被狼人袭击或被"
             "投票出局也能反击。",
     "tags": ["attack", "day"]},
    {"name": "守卫", "camp": "好人阵营",
     "desc": "每晚可以守护一名玩家，使其当晚不会被狼人袭击。"
             "不能连续两晚守护同一名玩家。",
     "tags": ["protect", "night", "open_eye"]},
    {"name": "白痴", "camp": "好人阵营",
     "desc": "被投票出局时可以翻牌，翻牌后不会被投死，但失去投票权。",
     "tags": ["day"]},
    {"name": "骑士", "camp": "好人阵营",
     "desc": "白天可以决斗一名玩家，若对方是狼人则对方出局，"
             "否则骑士自己出局。",
     "tags": ["attack", "day"]},
]


# ==================== 默认板子 ====================
DEFAULT_BOARDS = [
    {"name": "12 人标准局",
     "desc": "经典 12 人板子：4 狼人、4 村民、预言家、女巫、猎人、守卫。",
     "stars": 3,
     "tags": ["good_priority"],
     "rules": {"sheriff": {"enabled": True}},
     "roles": [
         {"name": "狼人", "count": 4},
         {"name": "村民", "count": 4},
         {"name": "预言家", "count": 1},
         {"name": "女巫", "count": 1},
         {"name": "猎人", "count": 1},
         {"name": "守卫", "count": 1},
     ]},
    {"name": "9 人简化局",
     "desc": "简化版 9 人局：3 狼人、3 村民、预言家、女巫、猎人。",
     "stars": 2,
     "tags": ["casual"],
     "roles": [
         {"name": "狼人", "count": 3},
         {"name": "村民", "count": 3},
         {"name": "预言家", "count": 1},
         {"name": "女巫", "count": 1},
         {"name": "猎人", "count": 1},
     ]},
]


# ==================== 角色标签 ====================
TAG_DEFS = [
    {"id": "attack"},
    {"id": "heal"},
    {"id": "open_eye"},
    {"id": "close_eye"},
    {"id": "day"},
    {"id": "night"},
    {"id": "info"},
    {"id": "protect"},
    {"id": "function"},
    {"id": "awaken"},
]

TAG_COLORS = {
    "attack":    "#d13b3f",
    "heal":      "#3a9e5c",
    "open_eye":  "#5b8def",
    "close_eye": "#7a7f8a",
    "day":       "#e0a030",
    "night":     "#4a4e69",
    "info":      "#8e6bbf",
    "protect":   "#2d9c8f",
    "function":  "#e06e3c",
    "awaken":    "#b45bd1",
}


# ==================== 板子标签 ====================
BOARD_TAG_DEFS = [
    {"id": "all_gods"},
    {"id": "casual"},
    {"id": "wolf_priority"},
    {"id": "good_priority"},
    {"id": "three_party"},
]

BOARD_TAG_COLORS = {
    "all_gods":       "#c94fc4",
    "casual":         "#5cbb8a",
    "wolf_priority":  "#d13b3f",
    "good_priority":  "#3d7ce0",
    "three_party":    "#d88a29",
}


# ==================== 排序字段 ====================
CHARACTER_SORT_FIELDS = [
    {"id": "name", "label_key": "sort_field_name"},
    {"id": "camp", "label_key": "sort_field_camp"},
    {"id": "tag_count", "label_key": "sort_field_tag_count"},
]

BOARD_SORT_FIELDS = [
    {"id": "name", "label_key": "sort_field_name"},
    {"id": "total", "label_key": "sort_field_total"},
    {"id": "tag_count", "label_key": "sort_field_tag_count"},
    {"id": "stars", "label_key": "sort_field_stars"},
]


# ==================== 滚动条样式 ====================
SCROLL_STYLE = """
QScrollArea {
    background: transparent;
    border: none;
}
QScrollArea > QWidget > QWidget {
    background: transparent;
}
QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 4px 2px 4px 0px;
    border-radius: 4px;
}
QScrollBar::handle:vertical {
    background: rgba(0, 0, 0, 45);
    border-radius: 4px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: rgba(0, 0, 0, 85);
}
QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar::add-page:vertical,
QScrollBar::sub-page:vertical {
    background: transparent;
}
QScrollBar:horizontal {
    background: transparent;
    height: 0px;
    margin: 0;
}
QScrollBar::handle:horizontal {
    background: transparent;
    min-width: 0;
}
QScrollBar::add-line:horizontal,
QScrollBar::sub-line:horizontal {
    width: 0;
}
QScrollBar::add-page:horizontal,
QScrollBar::sub-page:horizontal {
    background: transparent;
}
"""


# ==================== QTextBrowser 细滚动条 ====================
# 供详情弹窗里的 QTextBrowser 复用，保持与全局滚动条一致的视觉
TEXT_BROWSER_SCROLL_QSS = """
QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 4px 2px 4px 0px;
    border-radius: 4px;
}
QScrollBar::handle:vertical {
    background: rgba(0, 0, 0, 45);
    border-radius: 4px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: rgba(0, 0, 0, 85);
}
QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar::add-page:vertical,
QScrollBar::sub-page:vertical {
    background: transparent;
}
"""


# ==================== 日志详情配色 ====================
LOG_CAMP_WOLF = "#a81f28"        # 狼人阵营（结果徽章 / 标红）
LOG_CAMP_GOOD = "#2e7d43"        # 好人阵营（结果徽章）
LOG_PLAYER_ALIVE = "#2e9e5b"    # 存活玩家状态点
LOG_PLAYER_DEAD = "#c0392b"     # 出局玩家 / 死亡事件


# ==================== 弹窗/表单通用样式 ====================
DIALOG_ACCENT = "#5b8def"
DIALOG_INK = "#1a1d24"
DIALOG_MUTED = "#6a6d74"
DIALOG_SUBTLE = "#909098"

BTN_PRIMARY_QSS = """
QPushButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #2c303b, stop:1 #1a1d24);
    border: none;
    border-radius: 10px;
    color: #ffffff;
    font-size: 13px;
    font-weight: bold;
    padding: 0 20px;
}
QPushButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #3b4150, stop:1 #262a34);
}
QPushButton:pressed { background: #0f1116; }
QPushButton:disabled {
    background: rgba(0, 0, 0, 10);
    color: #b0b3ba;
}
"""

BTN_SECONDARY_QSS = """
QPushButton {
    background: rgba(0, 0, 0, 6);
    border: none;
    border-radius: 10px;
    color: #1a1d24;
    font-size: 13px;
    padding: 0 18px;
}
QPushButton:hover { background: rgba(0, 0, 0, 13); }
QPushButton:pressed { background: rgba(0, 0, 0, 22); }
QPushButton:disabled { color: #b0b3ba; }
"""

BTN_DANGER_QSS = """
QPushButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #e0484d, stop:1 #c9343a);
    border: none;
    border-radius: 10px;
    color: #ffffff;
    font-size: 13px;
    font-weight: bold;
    padding: 0 20px;
}
QPushButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #ec5b60, stop:1 #d54046);
}
QPushButton:pressed { background: #a9262c; }
"""

LINE_EDIT_QSS = """
QLineEdit {
    background: #f5f6f8;
    border: 1px solid rgba(0, 0, 0, 15);
    border-radius: 10px;
    padding: 0 12px;
    font-size: 13px;
    color: #1a1d24;
    selection-background-color: #5b8def;
}
QLineEdit:hover { border-color: rgba(0, 0, 0, 45); }
QLineEdit:focus {
    border-color: #5b8def;
    background: #ffffff;
}
QLineEdit[error="true"] {
    border-color: #d13b3f;
    background: #fff7f7;
}
"""

TEXT_EDIT_QSS = """
QTextEdit {
    background: #f5f6f8;
    border: 1px solid rgba(0, 0, 0, 15);
    border-radius: 10px;
    padding: 8px 12px;
    font-size: 13px;
    color: #1a1d24;
    selection-background-color: #5b8def;
}
QTextEdit:hover { border-color: rgba(0, 0, 0, 45); }
QTextEdit:focus {
    border-color: #5b8def;
    background: #ffffff;
}
"""


# ==================== 工具函数 ====================
def stars_text(n, max_stars=5):
    """0 → ☆☆☆☆☆；3 → ★★★☆☆；越界自动钳制"""
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = 0
    n = max(0, min(max_stars, n))
    return "★" * n + "☆" * (max_stars - n)