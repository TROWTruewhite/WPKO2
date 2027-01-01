# -*- coding: utf-8 -*-
"""数据目录解析：支持用 --home / WPKO2_HOME 为每个实例指定独立数据目录

默认使用项目根目录；同一台电脑多开时，每个实例通过 --home 指向各自的目录
（config.json / accounts.json / characters.json / boards.json / logs.json / logs/），
互不干扰，也不会改动主目录里的真实数据。
"""

import os

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def project_root():
    return _PROJECT_ROOT


def data_home():
    """当前实例的数据目录（优先环境变量 WPKO2_HOME，否则项目根目录）"""
    override = os.environ.get("WPKO2_HOME", "").strip()
    if override:
        return os.path.abspath(override)
    return _PROJECT_ROOT


def data_path(*parts):
    return os.path.join(data_home(), *parts)
