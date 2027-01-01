# -*- coding: utf-8 -*-
"""
统一日志系统（基础设施层，ui / core / net 都可 import）

对外接口：
    setup_logging()        初始化（控制台 INFO、文件 DEBUG）
    install_excepthook()   捕获 Python 未捕获异常
    install_qt_handler()   捕获 Qt 内部消息（自动去重）
    get_logger(name)       拿 logger，自动加 wkpo2. 前缀
    safe_slot              装饰器：槽函数异常记日志
"""

import functools
import logging
import os
import sys
import time
from datetime import datetime

from PySide6.QtCore import qInstallMessageHandler, QtMsgType


_LOG_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "logs",
)
_LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
_LOG_DATEFMT = "%H:%M:%S"

_CONFIGURED = False


def setup_logging(level=logging.DEBUG):
    global _CONFIGURED
    root = logging.getLogger()
    if _CONFIGURED:
        return get_logger("main")

    os.makedirs(_LOG_DIR, exist_ok=True)
    log_file = os.path.join(
        _LOG_DIR,
        f"wkpo2_{datetime.now().strftime('%Y-%m-%d')}.log",
    )

    root.setLevel(level)
    for h in list(root.handlers):
        root.removeHandler(h)

    fmt = logging.Formatter(_LOG_FORMAT, datefmt=_LOG_DATEFMT)

    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)
    root.addHandler(fh)

    ch = logging.StreamHandler(sys.stderr)
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)
    root.addHandler(ch)

    _CONFIGURED = True
    log = get_logger("main")
    log.info("=" * 60)
    log.info("WPKO2 启动")
    log.info("日志文件: %s", log_file)
    log.info("=" * 60)
    return log


def install_excepthook():
    def _hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        get_logger("crash").critical(
            "未捕获异常", exc_info=(exc_type, exc_value, exc_tb)
        )
    sys.excepthook = _hook


def install_qt_handler(cooldown_sec=3.0):
    last_seen = {}

    def _handler(mode, context, message):
        try:
            now = time.monotonic()
            if now - last_seen.get(message, 0.0) < cooldown_sec:
                return
            last_seen[message] = now

            log = get_logger("qt")
            if mode == QtMsgType.QtDebugMsg:
                log.debug(message)
            elif mode == QtMsgType.QtInfoMsg:
                log.info(message)
            elif mode == QtMsgType.QtWarningMsg:
                log.warning(message)
            elif mode == QtMsgType.QtCriticalMsg:
                log.error(message)
            else:
                log.critical(message)
        except BaseException:
            pass

    qInstallMessageHandler(_handler)


def get_logger(name=""):
    """get_logger(__name__) → wkpo2.ui.xxx.yyy"""
    if not name:
        return logging.getLogger("wkpo2")
    if name.startswith("wkpo2.") or name == "wkpo2":
        return logging.getLogger(name)
    return logging.getLogger(f"wkpo2.{name}")


def safe_slot(func):
    logger = get_logger("slot")

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except KeyboardInterrupt:
            raise
        except BaseException:
            logger.exception("槽函数 %s 异常", func.__qualname__)
            return None

    return wrapper