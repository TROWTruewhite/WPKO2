# -*- coding: utf-8 -*-
"""
统一视觉规范与颜色主题：白天 / 黑夜 / 跟随系统

- 所有页面与弹窗共用的风格都集中在这里
- 白天与黑夜各有一套调色板；set_mode() 会同步刷新 token 与通用 QSS
- 项目里历史遗留的硬编码浅色 QSS 通过 translate_qss() 在黑夜模式下统一转换
"""

import os
import re


# ==================== 调色板定义 ====================
_LIGHT = {
    "INK": "#1a1d24",
    "BODY": "#3a3d44",
    "MUTED": "#6a6d74",
    "SUBTLE": "#909098",
    "FAINT": "#b0b3ba",

    "ACCENT": "#5b8def",
    "ACCENT_DARK": "#2f5fc9",
    "ACCENT_SOFT": "#eef3fd",
    "ACCENT_HOVER": "#f4f8ff",
    "ACCENT_EDGE": "rgba(91, 141, 239, 120)",

    "CARD_BG": "#ffffff",
    "TILE_BG": "#f5f6f8",
    "CANVAS": "#ffffff",
    "CARD_BORDER": "rgba(0, 0, 0, 15)",
    "CARD_BORDER_SOFT": "rgba(0, 0, 0, 10)",
    "DIVIDER_BG": "rgba(0, 0, 0, 30)",
    "DIVIDER_SOFT": "rgba(0, 0, 0, 20)",

    "DANGER": "#d13b3f",
    "SUCCESS": "#2e9e5b",
    "WARNING": "#e0a030",
}

_DARK = {
    "INK": "#e9ecf2",
    "BODY": "#c7ccd6",
    "MUTED": "#9aa1ad",
    "SUBTLE": "#8a919d",
    "FAINT": "#6b7280",

    "ACCENT": "#6b9bf2",
    "ACCENT_DARK": "#8fb4ff",
    "ACCENT_SOFT": "#243349",
    "ACCENT_HOVER": "#2a3b52",
    "ACCENT_EDGE": "rgba(107, 155, 242, 150)",

    "CARD_BG": "#23262e",
    "TILE_BG": "#2b2f39",
    "CANVAS": "#1b1e25",
    "CARD_BORDER": "rgba(255, 255, 255, 26)",
    "CARD_BORDER_SOFT": "rgba(255, 255, 255, 18)",
    "DIVIDER_BG": "rgba(255, 255, 255, 38)",
    "DIVIDER_SOFT": "rgba(255, 255, 255, 28)",

    "DANGER": "#f07178",
    "SUCCESS": "#58c27d",
    "WARNING": "#e6b450",
}

_THEME_MODE = "light"        # light / dark（解析后的实际模式）
_THEME_SETTING = "system"    # 用户设置：light / dark / system

# 兼容旧代码：默认先按白天主题初始化 token
globals().update(_LIGHT)


# ==================== 页面骨架尺寸 ====================
PAGE_MARGIN = 0
LIST_BAR_WIDTH = 56
LIST_COL_MARGINS = (4, 12, 8, 12)
LIST_SPACING = 8
DETAIL_MARGINS = (28, 16, 28, 18)
DETAIL_CARD_MARGINS = (20, 16, 20, 16)
ITEM_HEIGHT = 62
ITEM_GAP = 8
ITEM_RADIUS = 12
CARD_RADIUS = 12


# ==================== 主题解析 ====================
def _system_is_dark():
    """读取系统当前是否处于深色模式，读不到时按白天处理"""
    try:
        if os.name == "nt":
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            )
            try:
                value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                return int(value) == 0
            finally:
                winreg.CloseKey(key)
    except Exception:
        pass
    try:
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import Qt
        app = QApplication.instance()
        if app is not None:
            return app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except Exception:
        pass
    return False


def resolve_mode(setting="system"):
    """把设置值解析成实际模式：light / dark"""
    setting = str(setting or "system").lower()
    if setting == "dark":
        return "dark"
    if setting == "light":
        return "light"
    return "dark" if _system_is_dark() else "light"


def current_mode():
    return _THEME_MODE


def current_setting():
    return _THEME_SETTING


def is_dark():
    return _THEME_MODE == "dark"


def set_mode(setting="system"):
    """应用主题设置并刷新所有 token 与通用 QSS"""
    global _THEME_MODE, _THEME_SETTING
    _THEME_SETTING = str(setting or "system").lower()
    if _THEME_SETTING not in ("light", "dark", "system"):
        _THEME_SETTING = "system"
    _THEME_MODE = resolve_mode(_THEME_SETTING)
    globals().update(_DARK if _THEME_MODE == "dark" else _LIGHT)
    _rebuild_qss()


def apply_app_palette(app):
    """给原生控件 / 菜单 / 弹窗补一套调色板"""
    from PySide6.QtGui import QPalette, QColor
    pal = app.palette()
    if is_dark():
        pal.setColor(QPalette.Window, QColor(CARD_BG))
        pal.setColor(QPalette.WindowText, QColor(INK))
        pal.setColor(QPalette.Base, QColor(TILE_BG))
        pal.setColor(QPalette.AlternateBase, QColor(CARD_BG))
        pal.setColor(QPalette.Text, QColor(INK))
        pal.setColor(QPalette.Button, QColor(TILE_BG))
        pal.setColor(QPalette.ButtonText, QColor(INK))
        pal.setColor(QPalette.ToolTipBase, QColor(CARD_BG))
        pal.setColor(QPalette.ToolTipText, QColor(INK))
        pal.setColor(QPalette.PlaceholderText, QColor(SUBTLE))
        pal.setColor(QPalette.Highlight, QColor(ACCENT))
        pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    else:
        pal = app.style().standardPalette()
    app.setPalette(pal)


# ==================== 通用文字样式 ====================
def _rebuild_qss():
    global TITLE_QSS, SECTION_QSS, SECTION_MUTED_QSS, SUBTITLE_QSS
    global HINT_QSS, SUBTLE_QSS, FAINT_QSS, BODY_QSS, VALUE_QSS, VALUE_BOLD_QSS
    global CARD_QSS, EMPTY_CARD_QSS, LIST_ITEM_QSS, LIST_ITEM_SELECTED_QSS
    global LIST_ITEM_HOVER_QSS, LIST_VIEW_QSS, DIVIDER_QSS, SOFT_DIVIDER_QSS
    global SMALL_BTN_QSS, CHIP_QSS, EMPTY_BADGE_QSS

    TITLE_QSS = (
        f"color: {INK}; font-size: 20px; font-weight: bold;"
        " background: transparent;"
    )
    SECTION_QSS = (
        f"color: {INK}; font-size: 14px; font-weight: bold;"
        " background: transparent;"
    )
    SECTION_MUTED_QSS = (
        f"color: {MUTED}; font-size: 12px; font-weight: 600;"
        " background: transparent;"
    )
    SUBTITLE_QSS = (
        f"color: {SUBTLE}; font-size: 13px; background: transparent;"
    )
    HINT_QSS = (
        f"color: {MUTED}; font-size: 12px; background: transparent;"
    )
    SUBTLE_QSS = (
        f"color: {SUBTLE}; font-size: 12px; background: transparent;"
    )
    FAINT_QSS = (
        f"color: {FAINT}; font-size: 11px; background: transparent;"
    )
    BODY_QSS = (
        f"color: {BODY}; font-size: 13px; background: transparent;"
    )
    VALUE_QSS = (
        f"color: {INK}; font-size: 13px; background: transparent;"
    )
    VALUE_BOLD_QSS = (
        f"color: {INK}; font-size: 14px; font-weight: bold;"
        " background: transparent;"
    )

    CARD_QSS = f"""
QFrame#uiCard {{
    background: {CARD_BG};
    border: 1px solid {CARD_BORDER};
    border-radius: {CARD_RADIUS}px;
}}
"""
    EMPTY_CARD_QSS = f"""
QFrame#uiCard {{
    background: {CARD_BG};
    border: 1px solid {CARD_BORDER_SOFT};
    border-radius: 16px;
}}
"""
    LIST_ITEM_QSS = f"""
QFrame#uiListItem {{
    background: {CARD_BG};
    border: 1px solid {CARD_BORDER};
    border-radius: {ITEM_RADIUS}px;
}}
"""
    LIST_ITEM_SELECTED_QSS = f"""
QFrame#uiListItem {{
    background: {ACCENT_SOFT};
    border: 1px solid {ACCENT};
    border-radius: {ITEM_RADIUS}px;
}}
"""
    LIST_ITEM_HOVER_QSS = f"""
QFrame#uiListItem {{
    background: {ACCENT_HOVER};
    border: 1px solid {ACCENT_EDGE};
    border-radius: {ITEM_RADIUS}px;
}}
"""
    LIST_VIEW_QSS = f"""
QListWidget {{
    background: transparent;
    border: none;
    outline: none;
}}
QListWidget::item {{
    background: {CARD_BG};
    border: 1px solid {CARD_BORDER};
    border-radius: {ITEM_RADIUS}px;
    color: {INK};
    padding: 10px;
    margin: 0 4px 6px 0;
}}
QListWidget::item:hover {{
    background: {ACCENT_HOVER};
    border: 1px solid {ACCENT_EDGE};
}}
QListWidget::item:selected {{
    background: {ACCENT_SOFT};
    border: 1px solid {ACCENT};
    color: {INK};
}}
"""
    DIVIDER_QSS = f"background: {DIVIDER_BG}; border: none;"
    SOFT_DIVIDER_QSS = f"background: {DIVIDER_SOFT}; border: none;"
    SMALL_BTN_QSS = f"""
QPushButton {{
    background: rgba(0, 0, 0, 6);
    border: 1px solid rgba(0, 0, 0, 14);
    border-radius: 8px;
    color: {INK};
    font-size: 11px;
    padding: 0 10px;
}}
QPushButton:hover {{
    background: {ACCENT_SOFT};
    border-color: {ACCENT};
    color: {ACCENT_DARK};
}}
QPushButton:pressed {{ background: rgba(0, 0, 0, 16); }}
QPushButton:disabled {{
    color: {FAINT};
    background: rgba(0, 0, 0, 4);
    border-color: rgba(0, 0, 0, 8);
}}
"""
    CHIP_QSS = f"""
QPushButton {{
    background: {CARD_BG};
    border: 1px solid #c9cdd6;
    border-radius: 14px;
    color: {BODY};
    font-size: 12px;
    padding: 0 12px;
}}
QPushButton:hover {{
    background: {ACCENT_SOFT};
    border-color: {ACCENT};
    color: {ACCENT_DARK};
}}
QPushButton:checked {{
    background: {ACCENT};
    border-color: {ACCENT};
    color: #ffffff;
}}
"""
    EMPTY_BADGE_QSS = f"""
QLabel {{
    background: rgba(91, 141, 239, 26);
    color: {ACCENT};
    border-radius: 28px;
    font-size: 24px;
    font-weight: bold;
}}
"""


def soft_chip_qss(color_hex):
    """按标签颜色生成浅底胶囊样式"""
    from PySide6.QtGui import QColor
    c = QColor(color_hex)
    return f"""
        QLabel {{
            background: rgba({c.red()}, {c.green()}, {c.blue()}, 40);
            color: {c.name()};
            border-radius: 10px;
            padding: 2px 10px;
            font-size: 12px;
            font-weight: bold;
        }}
    """


# ==================== 旧硬编码浅色 → 深色 转换 ====================
_DARK_TEXT_MAP = {
    "#1a1d24": "#e9ecf2",
    "#3a3d44": "#c7ccd6",
    "#3a4d61": "#b9c6d6",
    "#4a4f59": "#c2c7d1",
    "#5a5d64": "#b3b9c4",
    "#5a6577": "#aeb6c4",
    "#6a6d74": "#9aa1ad",
    "#7a7d85": "#9aa1ad",
    "#7a7f8a": "#9aa1ad",
    "#8a8d94": "#8a919d",
    "#8b919b": "#8a919d",
    "#909098": "#8a919d",
    "#b0b3ba": "#6f7683",
    "#c0c3ca": "#6f7683",
    "#c9cdd6": "#7d8592",
    "#d0d3d8": "#58606e",
    "#2f5fc9": "#8fb4ff",
    "#3d6fd0": "#8fb4ff",
    "#3d7ce0": "#8fb4ff",
    "#2e7d43": "#6fcf8f",
    "#2e9e5b": "#6fcf8f",
    "#a81f28": "#f27a82",
    "#c0392b": "#f27a82",
    "#d13b3f": "#f07178",
    "#ffffff": "#ffffff",
    "#f7e8c9": "#f7e8c9",
    "#4a4f59 ": "#c2c7d1",
}

_DARK_BG_MAP = {
    "#ffffff": "#23262e",
    "#fafbfc": "#22252c",
    "#f8f9fb": "#262a33",
    "#f7f8fa": "#2a2e37",
    "#f7f8fc": "#2a2e37",
    "#f5f8fb": "#2a2e37",
    "#f5f6f8": "#2b2f39",
    "#f4f6f9": "#2a2e37",
    "#f4f8ff": "#2a3b52",
    "#f3f4f6": "#22252c",
    "#f0f5fc": "#2d3a4d",
    "#f0f1f3": "#2b2f39",
    "#eef3fd": "#243349",
    "#eef1f5": "#2b2f39",
    "#e9eff7": "#2e3440",
    "#eef0f3": "#2b2f39",
    "#eaf0f6": "#2e3440",
    "#e9eef8": "#2f3a4d",
    "#e9eef7": "#2f3a4d",
    "#e6f2ee": "#243a37",
    "#fdecec": "#3a2427",
    "#fff7f7": "#3a2427",
    "#fff4e8": "#3a2e20",
    "#e8f5ee": "#22382c",
    "#1a1d24": "#3a4152",
    "#0f1116": "#11131a",
    "#0a0d14": "#11131a",
    "#101319": "#141720",
    "#12151c": "#161a22",
    "#1b202b": "#1f242f",
    "#2c303b": "#3d5f9e",
    "#262a34": "#33518a",
    "#3b4150": "#4a74bd",
    "#e0484d": "#e0484d",
    "#d13b3f": "#d13b3f",
    "#5b8def": "#5b8def",
    "#4a7fe0": "#4a7fe0",
    "#3a7bd5": "#3a7bd5",
    "#2e7d43": "#2e7d43",
    "#e0a030": "#e0a030",
}

_DARK_BORDER_MAP = {
    "#c9cdd6": "#474d5a",
    "#e0e6ee": "#3b414d",
    "#d3d7df": "#4a5060",
    "#d9dce3": "#4a5060",
    "#c0c3ca": "#414754",
    "#e8eaee": "#3b414d",
    "#5b8def": "#6b9bf2",
}


def _map_rgba(value, kind):
    m = re.match(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*(\d+)\s*)?\)$",
                 value.strip())
    if not m:
        return None
    r, g, b = int(m.group(1)), int(m.group(2)), int(m.group(3))
    a = int(m.group(4)) if m.group(4) is not None else 255
    if r == 0 and g == 0 and b == 0:
        if a == 0:
            return value
        if kind == "border":
            na = max(18, min(110, int(a * 1.4) + 12))
        else:
            na = max(6, min(44, int(a * 1.3) + 2))
        return f"rgba(255, 255, 255, {na})"
    return None


def _replace_colors(value, kind):
    mapping = {
        "text": _DARK_TEXT_MAP,
        "background": _DARK_BG_MAP,
        "border": _DARK_BORDER_MAP,
    }.get(kind, _DARK_TEXT_MAP)

    def repl(m):
        token = m.group(0)
        low = token.lower()
        if low.startswith("rgba") or low.startswith("rgb("):
            mapped = _map_rgba(token, kind)
            return mapped if mapped else token
        if low.startswith("#"):
            if kind == "border" and low in _DARK_BORDER_MAP:
                return _DARK_BORDER_MAP[low]
            return mapping.get(low, token)
        return token

    return re.sub(r"#[0-9a-fA-F]{6}\b|rgba?\([^)]*\)", repl, value)


def _translate_decl_value(prop, value):
    # 主按钮渐变：统一替换为蓝色主按钮渐变，避免深色下与背景融为一体
    if "background" in prop and "qlineargradient" in value:
        if "#2c303b" in value.lower() and "#1a1d24" in value.lower():
            return ("qlineargradient(x1:0, y1:0, x2:0, y2:1,"
                    " stop:0 #4a86f7, stop:1 #3a70e0)")
        if "#3b4150" in value.lower() and "#262a34" in value.lower():
            return ("qlineargradient(x1:0, y1:0, x2:0, y2:1,"
                    " stop:0 #5a94ff, stop:1 #4480ee)")
    if "border" in prop or prop.startswith("outline"):
        return _replace_colors(value, "border")
    if "background" in prop:
        return _replace_colors(value, "background")
    if "color" in prop:
        return _replace_colors(value, "text")
    return _replace_colors(value, "text")


_DECL_RE = re.compile(
    r"(?<![A-Za-z0-9_-])([A-Za-z-]+)(\s*:\s*)([^;{}]+)(?=\s*(?:;|}))"
)


def translate_qss(qss):
    """把浅色 QSS 转换成当前主题（仅深色模式执行）"""
    if not qss or not is_dark():
        return qss

    def repl(m):
        prop = m.group(1).lower()
        return m.group(1) + m.group(2) + _translate_decl_value(
            prop, m.group(3))

    try:
        return _DECL_RE.sub(repl, qss)
    except Exception:
        return qss


def translate_html(html):
    """日志详情等 HTML 片段：深色下做同样的颜色转换"""
    if not html or not is_dark():
        return html
    try:
        return re.sub(
            r"#[0-9a-fA-F]{6}\b",
            lambda m: _DARK_TEXT_MAP.get(
                m.group(0).lower(),
                _DARK_BG_MAP.get(m.group(0).lower(), m.group(0)),
            ),
            html,
        )
    except Exception:
        return html


_PATCHED = False


def install_qss_patch():
    """全局拦截 setStyleSheet / setHtml，深色模式下自动转换旧浅色样式"""
    global _PATCHED
    if _PATCHED:
        return
    from PySide6.QtWidgets import QWidget, QTextBrowser

    orig_set_style = QWidget.setStyleSheet

    def _set_style(self, sheet):
        if sheet and is_dark():
            sheet = translate_qss(sheet)
        return orig_set_style(self, sheet)

    QWidget.setStyleSheet = _set_style

    orig_set_html = QTextBrowser.setHtml

    def _set_html(self, html):
        if html and is_dark():
            html = translate_html(html)
        return orig_set_html(self, html)

    QTextBrowser.setHtml = _set_html
    _PATCHED = True


# 初始化一次通用 QSS
_rebuild_qss()
