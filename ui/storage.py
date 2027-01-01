# -*- coding: utf-8 -*-
"""配置与数据读写

角色 / 板子 / 对局记录分别存放在三个独立 JSON 文件中：
    characters.json   角色列表
    boards.json       板子列表
    logs.json         对局记录列表
旧版的合并文件 data.json 会在首次读取时自动拆分迁移，随后被移除。
"""

import json
import os

from common.logger import get_logger
from .constants import (
    CONFIG_PATH, DATA_PATH,
    CHARACTERS_PATH, BOARDS_PATH, LOGS_PATH,
)

log = get_logger(__name__)


def _write_json_atomic(path, data) -> None:
    """先写临时文件再原子替换，避免写到一半崩溃导致文件损坏。"""
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _backup_broken(path) -> None:
    """JSON 解析失败时保留原文件，避免随后写入默认数据造成不可恢复的丢失。"""
    backup = path + ".corrupt"
    try:
        os.replace(path, backup)
        log.warning("已把损坏的 %s 备份为 %s",
                    os.path.basename(path), os.path.basename(backup))
    except OSError as e:
        log.warning("备份损坏的 %s 失败: %s", os.path.basename(path), e)


def load_config() -> dict:
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                log.debug("config.json 读取成功")
                return data
            log.warning("config.json 顶层不是对象，忽略")
            return {}
    except FileNotFoundError:
        log.debug("config.json 不存在，使用默认配置")
        return {}
    except (json.JSONDecodeError, OSError) as e:
        log.error("读取 config.json 失败: %s", e)
        return {}


def save_config(cfg: dict) -> None:
    try:
        _write_json_atomic(CONFIG_PATH, cfg)
        log.debug("config.json 已保存")
    except OSError as e:
        log.error("写入 config.json 失败: %s", e)


# ==================== 角色 / 板子 / 记录：分文件存储 ====================
def _migrate_legacy_data() -> None:
    """旧版 data.json（characters / boards / logs 合并）拆分为三个独立文件"""
    if not os.path.exists(DATA_PATH):
        return
    try:
        with open(DATA_PATH, "r", encoding="utf-8") as f:
            legacy = json.load(f)
    except json.JSONDecodeError as e:
        log.error("旧版 data.json 解析失败，无法迁移: %s", e)
        _backup_broken(DATA_PATH)
        return
    except OSError as e:
        log.error("读取旧版 data.json 失败: %s", e)
        return
    if not isinstance(legacy, dict):
        log.warning("旧版 data.json 顶层不是对象，无法迁移")
        _backup_broken(DATA_PATH)
        return

    targets = (
        (CHARACTERS_PATH, "characters"),
        (BOARDS_PATH, "boards"),
        (LOGS_PATH, "logs"),
    )
    try:
        for path, key in targets:
            if os.path.exists(path):
                continue  # 已有新文件时以新文件为准，不覆盖
            value = legacy.get(key)
            _write_json_atomic(path, value if isinstance(value, list) else [])
    except OSError as e:
        log.error("迁移旧版 data.json 失败: %s", e)
        return

    try:
        os.remove(DATA_PATH)
        log.info("旧版 data.json 已拆分迁移为 characters.json / boards.json / logs.json")
    except OSError as e:
        log.warning("移除旧版 data.json 失败: %s", e)


def _load_list(path, label):
    """读取数组型 JSON：文件不存在返回 None；损坏时备份后返回 None"""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return None
    except json.JSONDecodeError as e:
        log.error("读取 %s 失败: %s", label, e)
        _backup_broken(path)
        return None
    except OSError as e:
        log.error("读取 %s 失败: %s", label, e)
        return None
    if not isinstance(data, list):
        log.warning("%s 顶层不是数组，按缺失处理", label)
        _backup_broken(path)
        return None
    return data


def load_characters():
    return _load_list(CHARACTERS_PATH, "characters.json")


def load_boards():
    return _load_list(BOARDS_PATH, "boards.json")


def load_logs():
    return _load_list(LOGS_PATH, "logs.json")


def save_characters(characters) -> None:
    try:
        _write_json_atomic(CHARACTERS_PATH, list(characters or []))
        log.debug("characters.json 已保存（%d 个角色）", len(characters or []))
    except OSError as e:
        log.error("写入 characters.json 失败: %s", e)


def save_boards(boards) -> None:
    try:
        _write_json_atomic(BOARDS_PATH, list(boards or []))
        log.debug("boards.json 已保存（%d 个板子）", len(boards or []))
    except OSError as e:
        log.error("写入 boards.json 失败: %s", e)


def save_logs(logs) -> None:
    try:
        _write_json_atomic(LOGS_PATH, list(logs or []))
        log.debug("logs.json 已保存（%d 条记录）", len(logs or []))
    except OSError as e:
        log.error("写入 logs.json 失败: %s", e)


# ==================== 兼容入口：按整体读写（内部落到三个文件） ====================
def load_data():
    """返回 {"characters": [...], "boards": [...], "logs": [...]}；首次运行返回 None"""
    _migrate_legacy_data()
    characters = load_characters()
    boards = load_boards()
    logs = load_logs()
    if characters is None and boards is None and logs is None:
        log.info("数据文件不存在，将写入默认数据")
        return None
    if characters is None or boards is None or logs is None:
        log.warning(
            "部分数据文件缺失：characters=%s boards=%s logs=%s",
            characters is not None, boards is not None, logs is not None,
        )
    data = {
        "characters": characters if characters is not None else [],
        "boards": boards if boards is not None else [],
        "logs": logs if logs is not None else [],
    }
    log.info(
        "数据读取成功（%d 个角色，%d 个板子，%d 条记录）",
        len(data["characters"]), len(data["boards"]), len(data["logs"]),
    )
    return data


def save_data(data: dict) -> None:
    """兼容旧调用：把整体数据分别写入 characters.json / boards.json / logs.json"""
    data = data if isinstance(data, dict) else {}
    save_characters(data.get("characters", []))
    save_boards(data.get("boards", []))
    save_logs(data.get("logs", []))
    log.debug(
        "数据已保存（%d 个角色，%d 个板子，%d 条记录）",
        len(data.get("characters", [])),
        len(data.get("boards", [])),
        len(data.get("logs", [])),
    )
