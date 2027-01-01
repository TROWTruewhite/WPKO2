# -*- coding: utf-8 -*-
"""Kits 页面：Tab 栏 + CHA / CON / LOG / RUN / VIEW"""

from PySide6.QtCore import Qt, Signal, QRect
from PySide6.QtWidgets import (
    QWidget, QPushButton, QVBoxLayout, QHBoxLayout,
    QStackedWidget,
)
from PySide6.QtGui import QColor, QPainter

from common.logger import get_logger, safe_slot
from common.i18n import tr
from ..constants import PANEL_HEADER_HEIGHT
from .. import theme
from ..storage import save_data
from ..widgets import TabBar
from .character_manager import CharacterManagerPage
from .config_manager import ConfigManagerPage
from .log_manager import LogManagerPage
from .game_viewer import GameViewerPage
from .runner_page import RunnerPage

log = get_logger(__name__)


class KitsPage(QWidget):
    back_requested = Signal()

    def __init__(self, font_family, parent=None,
                 characters=None, boards=None, logs=None):
        super().__init__(parent)
        self._font_family = font_family
        self.setStyleSheet("background: transparent;")

        log.info(
            "KitsPage 构造（characters=%s, boards=%s）",
            len(characters) if characters else 0,
            len(boards) if boards else 0,
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._top_spacer = QWidget(self)
        self._top_spacer.setStyleSheet("background: transparent;")
        root.addWidget(self._top_spacer)

        content_wrap = QWidget(self)
        content_wrap.setStyleSheet("background: transparent;")
        wrap_lay = QVBoxLayout(content_wrap)
        wrap_lay.setContentsMargins(20, 14, 20, 20)
        wrap_lay.setSpacing(8)

        top_row = QHBoxLayout()
        top_row.setSpacing(12)

        self._back_btn = QPushButton("←", content_wrap)
        self._back_btn.setFixedSize(44, 44)
        self._back_btn.setCursor(Qt.PointingHandCursor)
        self._back_btn.setStyleSheet("""
            QPushButton {
                color: #1a1d24;
                background: rgba(0, 0, 0, 10);
                border: none;
                border-radius: 10px;
                font-size: 18px;
                font-weight: bold;
            }
            QPushButton:hover { background: rgba(0, 0, 0, 22); }
            QPushButton:pressed { background: rgba(0, 0, 0, 32); }
        """)
        self._back_btn.clicked.connect(self.back_requested.emit)
        top_row.addWidget(self._back_btn)

        tabs = [
            {"short": tr("tab_character_short"),
             "full": tr("tab_character_full"), "disabled": False},
            {"short": tr("tab_config_short"),
             "full": tr("tab_config_full"), "disabled": False},
            {"short": tr("tab_logger_short"),
             "full": tr("tab_logger_full"), "disabled": False},
            {"short": tr("tab_runner_short"),
             "full": tr("tab_runner_full"), "disabled": False},
            {"short": tr("tab_viewer_short"),
             "full": tr("tab_viewer_full"), "disabled": False},
            {"short": tr("tab_more_short"), "full": "", "disabled": True},
        ]
        self.tabbar = TabBar(tabs, font_family, content_wrap)
        top_row.addWidget(self.tabbar, 1)
        wrap_lay.addLayout(top_row)

        divider = QWidget(content_wrap)
        divider.setFixedHeight(1)
        divider.setStyleSheet("background: rgba(0, 0, 0, 30);")
        wrap_lay.addWidget(divider)

        spacer = QWidget(content_wrap)
        spacer.setFixedHeight(10)
        wrap_lay.addWidget(spacer)

        self.content = QStackedWidget(content_wrap)
        self.content.setStyleSheet("background: transparent;")
        wrap_lay.addWidget(self.content, 1)

        self.char_manager = CharacterManagerPage(
            font_family, self.content, characters=characters
        )
        self.content.addWidget(self.char_manager)

        self.config_manager = ConfigManagerPage(
            font_family, self.content,
            characters_provider=self.char_manager.get_characters,
            boards=boards,
        )
        self.content.addWidget(self.config_manager)

        # 双向联动：CHA → CON
        self.char_manager.set_boards_provider(
            self.config_manager.get_boards
        )
        self.char_manager.set_boards_updater(self._on_boards_updated)
        self.config_manager.set_characters_adder(
            self.char_manager.add_characters_from_import
        )

        self.log_manager = LogManagerPage(
            font_family, self.content, logs=logs,
            boards_provider=self.config_manager.get_boards,
        )
        self.content.addWidget(self.log_manager)

        self.runner = RunnerPage(
            font_family, self.content,
            boards_provider=self.config_manager.get_boards,
            log_adder=self.log_manager.add_log,
            log_renamer=self.log_manager.rename_log,
        )
        self.content.addWidget(self.runner)

        self.game_viewer = GameViewerPage(
            font_family, self.content, logs=logs,
        )
        self.content.addWidget(self.game_viewer)

        self.log_manager.record_requested.connect(self._enter_record_mode)
        self.log_manager.review_requested.connect(self._enter_review_mode)
        self.runner.back_to_log_requested.connect(self._back_to_log)

        self.tabbar.tabChanged.connect(self._on_tab_changed)

        self.char_manager.data_changed.connect(self._save_data)
        self.log_manager.data_changed.connect(self._save_data)
        # data_changed 不带参数，不能直接连到 set_logs(logs)：需要取最新记录列表
        self.log_manager.data_changed.connect(self._sync_viewer_logs)
        self.config_manager.data_changed.connect(self._save_data)

        root.addWidget(content_wrap, 1)

    @safe_slot
    def _on_boards_updated(self, boards):
        """CHA 删除 / 编辑角色后，把更新过的板子列表推给 CON"""
        self.config_manager.set_boards(boards)
        self._save_data()

    @safe_slot
    def _sync_viewer_logs(self):
        """LOG 增删改 / 导入后，实时把最新记录列表同步给 VIEW"""
        self.game_viewer.set_logs(self.log_manager.get_logs())

    @safe_slot
    def _on_tab_changed(self, idx):
        log.debug("Tab 切换到 %d", idx)
        if idx == 3:
            # CON 里可能刚改过板子，切回 RUN 时同步最新板子列表
            self.runner.refresh_boards()
        self.content.setCurrentIndex(idx)

    @safe_slot
    def _enter_record_mode(self):
        """LOG 添加：切到 RUN，用记录模式开局"""
        self.runner.enter_record_mode()
        self.tabbar.set_current(3)
        self.content.setCurrentIndex(3)

    @safe_slot
    def _enter_review_mode(self, entry):
        """LOG 复盘：切到 VIEW 浏览该局"""
        self.game_viewer.select_entry(entry)
        self.tabbar.set_current(4)
        self.content.setCurrentIndex(4)

    @safe_slot
    def _back_to_log(self):
        self.runner.leave_review()
        self.tabbar.set_current(2)
        self.content.setCurrentIndex(2)

    @safe_slot
    def _save_data(self):
        data = {
            "characters": self.char_manager.get_characters(),
            "boards": self.config_manager.get_boards(),
            "logs": self.log_manager.get_logs(),
        }
        log.debug("触发数据保存")
        save_data(data)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = self.height()
        white_top = min(PANEL_HEADER_HEIGHT, h)
        p.fillRect(
            QRect(0, white_top, self.width(), h - white_top),
            QColor(theme.CANVAS),
        )
        p.end()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._top_spacer.setFixedHeight(
            min(PANEL_HEADER_HEIGHT, self.height()))
