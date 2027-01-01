# -*- coding: utf-8 -*-
"""WPKO2 启动入口

可选启动参数（多开 / 自动模拟测试用）：
    --home <目录>        指定本实例的数据目录（config / accounts / 数据 / 日志）
    --auto-join <ip:port> 启动后自动进入联机并加入该房间（断线/未开房时自动重试）
    --auto-host <端口>   启动后自动进入联机并按默认设置创建房间
"""

import argparse
import os
import sys


def _parse_args(argv):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--home", default="")
    parser.add_argument("--auto-join", default="")
    parser.add_argument("--auto-host", default="")
    known, rest = parser.parse_known_args(argv)
    return known, rest


_ARGS, _REST_ARGV = _parse_args(sys.argv[1:])

# 必须在导入 ui / account / common.logger 之前设置，路径在模块导入时解析
if _ARGS.home:
    _home = os.path.abspath(_ARGS.home)
    os.makedirs(_home, exist_ok=True)
    os.environ["WPKO2_HOME"] = _home

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFont

from common.logger import (
    setup_logging, install_excepthook, install_qt_handler, get_logger,
)
from common.i18n import set_language
from ui.constants import FONT_CANDIDATES, pick_font
from ui.storage import load_config
from ui import theme


def _parse_join_target(text):
    """把 "ip:port" 解析成 (ip, port)；格式不对返回 None"""
    raw = str(text or "").strip()
    if not raw or ":" not in raw:
        return None
    ip, _sep, port_text = raw.rpartition(":")
    try:
        port = int(port_text)
    except ValueError:
        return None
    ip = ip.strip()
    if not ip or not (1 <= port <= 65535):
        return None
    return ip, port


def _parse_port(text):
    try:
        port = int(str(text or "").strip())
    except ValueError:
        return None
    return port if 1 <= port <= 65535 else None


def main():
    setup_logging()
    install_excepthook()
    install_qt_handler()
    log = get_logger("main")

    app = QApplication([sys.argv[0], *_REST_ARGV])
    app.setApplicationName("WPKO2")
    app.setOrganizationName("WPKO2")

    cfg = load_config()
    lang = cfg.get("language", "zh")
    set_language(lang)
    log.info("语言设置为 %s", lang)

    # 颜色主题：默认跟随系统，实际模式在界面构建前确定
    theme_setting = cfg.get("theme", "system")
    theme.set_mode(theme_setting)
    theme.install_qss_patch()
    theme.apply_app_palette(app)
    log.info("主题设置为 %s（实际 %s）", theme_setting, theme.current_mode())

    from ui.main_window import MainWindow

    f = QFont(pick_font(FONT_CANDIDATES, "sans-serif"))
    f.setPixelSize(14)
    app.setFont(f)
    log.debug("全局字体: %s", f.family())

    auto_join = _parse_join_target(_ARGS.auto_join)
    auto_host_port = _parse_port(_ARGS.auto_host)
    if _ARGS.auto_join and auto_join is None:
        log.warning("--auto-join 参数格式应为 ip:port：%s", _ARGS.auto_join)
    if _ARGS.auto_host and auto_host_port is None:
        log.warning("--auto-host 端口无效：%s", _ARGS.auto_host)

    win = MainWindow(auto_join=auto_join, auto_host_port=auto_host_port)
    win.show()   # 首次显示时由窗口自身完成位置恢复 / 居中 / 启动最大化

    log.info("主窗口已显示，进入事件循环")
    code = app.exec()
    log.info("事件循环退出，返回码 %s", code)
    sys.exit(code)


if __name__ == "__main__":
    main()
