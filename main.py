# -*- coding: utf-8 -*-
"""WPKO2 启动入口

常用启动参数（python main.py --help 可查看）：
    --home <目录>          指定本实例的数据目录（config / accounts / 数据 / 日志）
    --language <zh|en>     本次启动覆盖界面语言（不写入配置）
    --theme <system|light|dark>  本次启动覆盖主题（不写入配置）
    --width <px> --height <px>   指定窗口大小（覆盖记住的窗口尺寸）
    --pos <x,y>            指定窗口左上角坐标（配合 --width/--height）
    --maximized            启动时最大化
    --auto-host [端口]     启动后自动进入联机并按默认设置创建房间（默认端口 5000）
    --auto-board <板子名>  自动创建房间时选用的板子（名称或序号，默认第一个）
    --auto-start           自动开房后，等房间人数达到板子人数时自动开始对局
    --auto-join <ip:port>  启动后自动进入联机并加入该房间（可只写端口，走 127.0.0.1）
"""

import argparse
import os
import sys

_USAGE = __doc__


def _parse_args(argv):
    if any(a in ("-h", "--help", "/?") for a in argv):
        print(_USAGE)
        raise SystemExit(0)
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--home", default="")
    parser.add_argument("--language", "--lang", dest="language", default="")
    parser.add_argument("--theme", default="")
    parser.add_argument("--width", type=int, default=0)
    parser.add_argument("--height", type=int, default=0)
    parser.add_argument("--pos", default="")
    parser.add_argument("--maximized", action="store_true")
    parser.add_argument("--auto-join", default="")
    parser.add_argument("--auto-host", nargs="?", const="5000", default="")
    parser.add_argument("--auto-board", default="")
    parser.add_argument("--auto-start", action="store_true")
    # 隐藏参数：开发者模式（不在 --help 里列出，界面也不提供普通开关）
    parser.add_argument("--dev", "--developer", dest="dev", action="store_true")
    known, rest = parser.parse_known_args(argv)
    return known, rest


_ARGS, _REST_ARGV = _parse_args(sys.argv[1:])

# 必须在导入 ui / account / common.logger 之前设置，路径在模块导入时解析
if _ARGS.home:
    _home = os.path.abspath(_ARGS.home)
    os.makedirs(_home, exist_ok=True)
    os.environ["WPKO2_HOME"] = _home
if _ARGS.dev:
    os.environ["WPKO2_DEV"] = "1"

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
    """把 "ip:port"（或只写端口，等价 127.0.0.1:port）解析成 (ip, port)"""
    raw = str(text or "").strip()
    if not raw:
        return None
    if raw.isdigit():
        port = int(raw)
        return ("127.0.0.1", port) if 1 <= port <= 65535 else None
    if ":" not in raw:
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


def _parse_pos(text):
    raw = str(text or "").strip()
    if not raw or "," not in raw:
        return None
    x_text, _sep, y_text = raw.partition(",")
    try:
        return int(x_text.strip()), int(y_text.strip())
    except ValueError:
        return None


def _parse_geometry(args):
    """整理命令行传入的窗口几何覆盖；没有传则返回 None"""
    override = {}
    if args.width and args.height:
        override["width"] = max(200, int(args.width))
        override["height"] = max(200, int(args.height))
    if args.pos:
        pos = _parse_pos(args.pos)
        if pos is not None:
            override["x"], override["y"] = pos
    if args.maximized:
        override["maximized"] = True
    return override or None


def main():
    setup_logging()
    install_excepthook()
    install_qt_handler()
    log = get_logger("main")

    app = QApplication([sys.argv[0], *_REST_ARGV])
    app.setApplicationName("WPKO2")
    app.setOrganizationName("WPKO2")

    cfg = load_config()
    lang = (_ARGS.language or cfg.get("language", "zh")).strip().lower()
    if lang not in ("zh", "en"):
        lang = "zh"
    set_language(lang)
    log.info("语言设置为 %s", lang)

    # 颜色主题：默认跟随系统，实际模式在界面构建前确定
    theme_setting = (_ARGS.theme or cfg.get("theme", "system")).strip().lower()
    if theme_setting not in ("system", "light", "dark"):
        theme_setting = "system"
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
    if _ARGS.pos and _parse_pos(_ARGS.pos) is None:
        log.warning("--pos 参数格式应为 x,y：%s", _ARGS.pos)

    win = MainWindow(
        auto_join=auto_join,
        auto_host_port=auto_host_port,
        auto_board=_ARGS.auto_board.strip(),
        auto_start=bool(_ARGS.auto_start),
        geometry_override=_parse_geometry(_ARGS),
        dev_mode=bool(_ARGS.dev),
    )
    win.show()   # 首次显示时由窗口自身完成位置恢复 / 居中 / 启动最大化

    log.info("主窗口已显示，进入事件循环")
    code = app.exec()
    log.info("事件循环退出，返回码 %s", code)
    sys.exit(code)


if __name__ == "__main__":
    main()
