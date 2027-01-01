# -*- coding: utf-8 -*-
"""WPKO2 启动入口"""

import sys

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFont

from common.logger import (
    setup_logging, install_excepthook, install_qt_handler, get_logger,
)
from common.i18n import set_language
from ui.constants import FONT_CANDIDATES, pick_font
from ui.storage import load_config
from ui import theme


def main():
    setup_logging()
    install_excepthook()
    install_qt_handler()
    log = get_logger("main")

    app = QApplication(sys.argv)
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

    win = MainWindow()
    win.show()   # 首次显示时由窗口自身完成位置恢复 / 居中 / 启动最大化

    log.info("主窗口已显示，进入事件循环")
    code = app.exec()
    log.info("事件循环退出，返回码 %s", code)
    sys.exit(code)


if __name__ == "__main__":
    main()