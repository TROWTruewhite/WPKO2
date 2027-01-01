# -*- coding: utf-8 -*-
"""开发者工具浮窗（仅 --dev / --developer 启动时可用）"""

import os
import platform
import sys

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QTextEdit, QFrame,
)

from common.i18n import tr
from .. import theme
from ..constants import LINE_EDIT_QSS
from .modal_overlay import _ModalOverlay


def _latest_log_file():
    try:
        from common.paths import data_home
        log_dir = os.path.join(data_home(), "logs")
        if not os.path.isdir(log_dir):
            return "", ""
        files = [
            os.path.join(log_dir, n) for n in os.listdir(log_dir)
            if os.path.isfile(os.path.join(log_dir, n))
        ]
        if not files:
            return log_dir, ""
        return log_dir, max(files, key=os.path.getmtime)
    except OSError:
        return "", ""


def _tail_text(path, max_lines=120):
    if not path or not os.path.isfile(path):
        return ""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
        return "".join(lines[-max(1, int(max_lines)):])
    except OSError as e:
        return f"读取日志失败：{e}"


class DevToolsDialog(_ModalOverlay):
    """隐藏的开发者工具：环境信息 + 最近日志 + 快捷打开数据/日志目录"""

    def __init__(self, parent, info=None):
        self._info = dict(info or {})
        self._log_dir, self._log_file = _latest_log_file()
        self._log_view = None
        super().__init__(parent, card_width=660)
        self._build()

    def _build(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(26, 20, 26, 20)
        lay.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(8)
        title = QLabel(tr("dev_tools_title"))
        title.setStyleSheet(theme.TITLE_QSS)
        head.addWidget(title)
        tag = QLabel(tr("dev_mode_tag"))
        tag.setStyleSheet(
            "color: #a81f28; background: rgba(168, 31, 40, 18);"
            " border: 1px solid rgba(168, 31, 40, 60); border-radius: 9px;"
            " padding: 2px 9px; font-size: 11px; font-weight: bold;"
        )
        head.addWidget(tag)
        head.addStretch(1)
        lay.addLayout(head)

        # 环境信息
        lay.addWidget(self._section_label(tr("dev_info_env")))
        info_box = QFrame(self._card)
        info_box.setObjectName("uiCard")
        info_box.setStyleSheet(theme.CARD_QSS)
        il = QVBoxLayout(info_box)
        il.setContentsMargins(14, 10, 14, 10)
        il.setSpacing(4)
        rows = self._info_rows()
        for label, value in rows:
            row = QHBoxLayout()
            row.setSpacing(8)
            k = QLabel(label, info_box)
            k.setFixedWidth(96)
            k.setStyleSheet(
                f"color: {theme.MUTED}; font-size: 12px;"
                " background: transparent;"
            )
            v = QLabel(value, info_box)
            v.setWordWrap(True)
            v.setTextInteractionFlags(Qt.TextSelectableByMouse)
            v.setStyleSheet(
                f"color: {theme.INK}; font-size: 12px;"
                " background: transparent;"
            )
            row.addWidget(k)
            row.addWidget(v, 1)
            il.addLayout(row)
        lay.addWidget(info_box)

        # 最近日志
        lay.addWidget(self._section_label(tr("dev_log_title")))
        self._log_view = QTextEdit(self._card)
        self._log_view.setReadOnly(True)
        self._log_view.setFixedHeight(230)
        self._log_view.setStyleSheet(LINE_EDIT_QSS + """
            QTextEdit {
                font-family: Consolas, "Cascadia Mono", monospace;
                font-size: 11px;
            }
        """)
        self._log_view.setPlainText(_tail_text(self._log_file))
        lay.addWidget(self._log_view)

        # 快捷按钮
        tools = QHBoxLayout()
        tools.setSpacing(8)
        for text_key, handler in (
                ("dev_btn_open_data", self._open_data_dir),
                ("dev_btn_open_logs", self._open_log_dir),
                ("dev_btn_open_logfile", self._open_log_file),
                ("dev_btn_refresh", self._refresh_log)):
            btn = QPushButton(tr(text_key), self._card)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(32)
            btn.setFocusPolicy(Qt.NoFocus)
            btn.setStyleSheet(theme.SMALL_BTN_QSS)
            btn.clicked.connect(handler)
            tools.addWidget(btn)
        tools.addStretch(1)
        lay.addLayout(tools)

        btns = QHBoxLayout()
        btns.addStretch(1)
        close = QPushButton(tr("dev_btn_close"), self._card)
        close.setCursor(Qt.PointingHandCursor)
        close.setFixedHeight(36)
        close.setMinimumWidth(88)
        close.setStyleSheet(theme.SMALL_BTN_QSS)
        close.clicked.connect(self.accept)
        btns.addWidget(close)
        lay.addLayout(btns)

    def _section_label(self, text):
        lbl = QLabel(text)
        lbl.setStyleSheet(theme.SECTION_MUTED_QSS)
        return lbl

    def _info_rows(self):
        from common.paths import data_home
        try:
            import PySide6
            qt_ver = str(getattr(PySide6, "__version__", "?"))
        except Exception:
            qt_ver = "?"
        args = self._info.get("args") or []
        args_text = " ".join(str(a) for a in args) if args else tr(
            "dev_info_none")
        return [
            (tr("dev_info_runtime"),
             f"{platform.system()} {platform.release()} · Python "
             f"{platform.python_version()} · PySide6 {qt_ver}"),
            (tr("dev_info_data_home"), data_home()),
            (tr("dev_info_account"),
             str(self._info.get("account") or tr("dev_info_none"))),
            (tr("dev_info_args"), args_text),
            (tr("dev_info_log"),
             self._log_file or tr("dev_info_none")),
        ]

    def _open_data_dir(self):
        try:
            from common.paths import data_home
            QDesktopServices.openUrl(QUrl.fromLocalFile(data_home()))
        except Exception:
            pass

    def _open_log_dir(self):
        if self._log_dir:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self._log_dir))

    def _open_log_file(self):
        if self._log_file:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self._log_file))

    def _refresh_log(self):
        self._log_dir, self._log_file = _latest_log_file()
        if self._log_view is not None:
            self._log_view.setPlainText(_tail_text(self._log_file))
            bar = self._log_view.verticalScrollBar()
            bar.setValue(bar.maximum())
