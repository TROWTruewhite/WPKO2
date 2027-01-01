# -*- coding: utf-8 -*-
"""
顶栏：关于 / 账户 + WPKO2 标题 + 设置 / 退出

同时承担无边框窗口的拖动职责。

依赖：
    ..constants → TOPBAR_HEIGHT
    .buttons    → IconButton
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QLabel, QPushButton, QHBoxLayout, QGridLayout,
    QGraphicsOpacityEffect,
)
from PySide6.QtGui import QFont

from ..constants import TOPBAR_HEIGHT
from common.i18n import tr
from .buttons import IconButton


class TopBar(QWidget):
    """两侧按钮 + 中间 WPKO2，可拖动无边框窗口"""

    def __init__(self, font_family: str, parent=None):
        super().__init__(parent)
        self.setFixedHeight(TOPBAR_HEIGHT)
        self._drag_offset = None

        grid = QGridLayout(self)
        grid.setContentsMargins(32, 0, 32, 0)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 0)
        grid.setColumnStretch(2, 1)

        # ---- 左：关于 / 账户 ----
        left_box = QWidget(self)
        left_box.setStyleSheet("background: transparent;")
        left_lay = QHBoxLayout(left_box)
        left_lay.setContentsMargins(0, 0, 0, 0)
        left_lay.setSpacing(10)
        self.btn_about = IconButton("about", tr("topbar_about"))
        self.btn_account = IconButton("account", tr("topbar_account"))
        left_lay.addWidget(self.btn_about)
        left_lay.addWidget(self.btn_account)

        self.avatar = QPushButton(left_box)
        self.avatar.setFixedSize(36, 36)
        self.avatar.setCursor(Qt.PointingHandCursor)
        self.avatar.setFocusPolicy(Qt.NoFocus)
        self.avatar.setAutoDefault(False)
        self.avatar.setStyleSheet("""
            QPushButton {
                background: #d13b3f;
                border: 2px solid rgba(255, 255, 255, 100);
                border-radius: 18px;
                color: #ffffff;
                font-size: 15px;
                font-weight: bold;
            }
            QPushButton:hover { background: #e04a4f; }
            QPushButton:pressed { background: #a81f28; }
        """)
        self.avatar.hide()
        left_lay.addWidget(self.avatar)

        # ---- 中：WPKO2 ----
        self.logo = QLabel("WPKO2", self)
        self.logo.setAlignment(Qt.AlignCenter)
        f = QFont(font_family)
        f.setPixelSize(30)
        f.setWeight(QFont.Bold)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 6)
        self.logo.setFont(f)
        # 字间距会在最后一个字母后也追加 6px，用等量左内边距抵消，保证视觉居中
        self.logo.setStyleSheet(
            "color: #e6ecf4; background: transparent; padding-left: 9px;"
        )

        # ---- 右：设置 / 最小化 / 最大化·还原 / 退出 ----
        right_box = QWidget(self)
        right_box.setStyleSheet("background: transparent;")
        right_lay = QHBoxLayout(right_box)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(10)
        # 隐藏的开发者入口：只有 --dev 启动时才显示
        self.btn_dev = QPushButton("DEV", right_box)
        self.btn_dev.setFixedHeight(26)
        self.btn_dev.setMinimumWidth(46)
        self.btn_dev.setCursor(Qt.PointingHandCursor)
        self.btn_dev.setFocusPolicy(Qt.NoFocus)
        self.btn_dev.setAutoDefault(False)
        self.btn_dev.setToolTip(tr("dev_tools_tip"))
        self.btn_dev.setStyleSheet("""
            QPushButton {
                background: rgba(224, 160, 48, 30);
                border: 1px solid rgba(224, 160, 48, 115);
                border-radius: 13px;
                color: #ffd27a;
                font-size: 11px;
                font-weight: bold;
                padding: 0 10px;
            }
            QPushButton:hover { background: rgba(224, 160, 48, 58); }
            QPushButton:pressed { background: rgba(224, 160, 48, 90); }
        """)
        self.btn_dev.hide()
        self.btn_settings = IconButton("settings", tr("topbar_settings"))
        self.btn_minimize = IconButton("minimize", tr("topbar_minimize"))
        self.btn_maximize = IconButton("maximize", tr("topbar_maximize"))
        self.btn_exit = IconButton("exit", tr("topbar_exit"), danger=True)
        right_lay.addWidget(self.btn_dev)
        right_lay.addWidget(self.btn_settings)
        right_lay.addWidget(self.btn_minimize)
        right_lay.addWidget(self.btn_maximize)
        right_lay.addWidget(self.btn_exit)

        grid.addWidget(left_box, 0, 0, Qt.AlignLeft | Qt.AlignVCenter)
        grid.addWidget(self.logo, 0, 1, Qt.AlignCenter)
        grid.addWidget(right_box, 0, 2, Qt.AlignRight | Qt.AlignVCenter)

    def set_account_avatar(self, nickname: str | None):
        nickname = (nickname or "").strip()
        if not nickname:
            self.avatar.setText("")
            self.avatar.hide()
            return
        self.avatar.setText(nickname[0].upper())
        self.avatar.setToolTip(nickname)
        self.avatar.show()

    def set_maximized(self, maximized: bool):
        """切换最大化/还原图标"""
        self.btn_maximize.set_icon_type(
            "restore" if maximized else "maximize"
        )

    # ---------- 无边框窗口拖动 ----------
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_offset = (
                event.globalPosition().toPoint() - self.window().pos()
            )
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and (event.buttons() & Qt.LeftButton):
            # 最大化状态下不允许拖动（窗口已铺满可用区域）
            if not getattr(self.window(), "_is_maximized", False):
                self.window().move(
                    event.globalPosition().toPoint() - self._drag_offset
                )
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_offset = None
        event.accept()

    def mouseDoubleClickEvent(self, event):
        # 双击顶栏空白处：最大化 / 还原
        if event.button() == Qt.LeftButton:
            toggle = getattr(self.window(), "_toggle_maximize", None)
            if callable(toggle):
                toggle()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)