# -*- coding: utf-8 -*-
"""
语言状态与翻译函数

语言表从 common/lang/*.json 动态加载，文件名即语言代码。
新增语言只需在 common/lang/ 下放一个 <code>.json。

对外：
    LANGUAGES           所有已加载的语言表
    AVAILABLE_LANGUAGES 可用语言代码列表
    set_language(code)
    get_language()
    tr(key, **kwargs)
    tag_name(tag_id)
    board_tag_name(tag_id)
"""

import json
import logging
from pathlib import Path

_LANG_DIR = Path(__file__).parent / "lang"


# ==================== 加载 ====================
def _load_languages():
    langs = {}
    if not _LANG_DIR.exists():
        logging.getLogger("wkpo2.i18n").warning(
            "语言目录不存在: %s", _LANG_DIR
        )
        return langs

    for f in sorted(_LANG_DIR.glob("*.json")):
        code = f.stem
        try:
            with open(f, "r", encoding="utf-8") as fp:
                data = json.load(fp)
            if isinstance(data, dict):
                langs[code] = data
            else:
                logging.getLogger("wkpo2.i18n").warning(
                    "语言文件不是对象: %s", f
                )
        except (OSError, json.JSONDecodeError) as e:
            logging.getLogger("wkpo2.i18n").error(
                "读取语言文件失败 %s: %s", f, e
            )
    return langs


LANGUAGES = _load_languages()
AVAILABLE_LANGUAGES = sorted(LANGUAGES.keys())

if not LANGUAGES:
    logging.getLogger("wkpo2.i18n").warning(
        "没有任何语言表被加载，界面将直接显示 key"
    )


# ==================== 当前语言 ====================
_current_lang = "zh"
if _current_lang not in LANGUAGES and LANGUAGES:
    _current_lang = AVAILABLE_LANGUAGES[0]


def set_language(code):
    global _current_lang
    if code in LANGUAGES:
        _current_lang = code
        return True
    return False


def get_language():
    return _current_lang


# ==================== 翻译 ====================
def tr(key, **kwargs):
    table = LANGUAGES.get(_current_lang)
    if table is None:
        table = LANGUAGES.get("zh") or {}

    text = table.get(key)
    if text is None:
        fallback = LANGUAGES.get("zh") or {}
        text = fallback.get(key, key)

    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, IndexError):
            return text
    return text


def tag_name(tag_id):
    return tr("tag_" + tag_id)


def board_tag_name(tag_id):
    return tr("board_tag_" + tag_id)