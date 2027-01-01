# -*- coding: utf-8 -*-
"""
关于浮窗：应用信息 + 仓库链接

改类顶部的 APP_* 属性即可更新内容。

依赖：
    ..constants    → BTN_PRIMARY_QSS
    .modal_overlay → _ModalOverlay
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QGridLayout, QFrame,
)
from PySide6.QtGui import QFont

from common.i18n import tr
from ..constants import BTN_PRIMARY_QSS
from .modal_overlay import _ModalOverlay


class AboutDialog(_ModalOverlay):
    """关于窗口：顶部品牌区 + 信息卡 + 关闭按钮"""

    APP_NAME = "WPKO2"
    APP_SUBTITLE = ("Werewolves · Personal · Kits · Only  &  "
                    "Wolf · People · Kill · Online")
    APP_VERSION = "b0.6.2.1"
    APP_REPO = "https://github.com/TROWTruewhite/WPKO2"
    APP_LICENSE = "MIT License"
    AUTHOR_NAME = "True_white_"

    def __init__(self, parent, font_family):
        self._font_family = font_family
        super().__init__(parent, card_width=540)
        self._build_card_content()

    def _build_card_content(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(32, 28, 32, 24)
        lay.setSpacing(18)

        # ---- 品牌区：logo 徽标 + 名称 / 副标题 ----
        head = QHBoxLayout()
        head.setSpacing(16)

        logo = QLabel("W")
        logo.setFixedSize(56, 56)
        logo.setAlignment(Qt.AlignCenter)
        logo.setStyleSheet("""
            QLabel {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                                            stop:0 #d13b3f, stop:1 #7d1219);
                color: #ffffff;
                border-radius: 16px;
                font-size: 26px;
                font-weight: bold;
            }
        """)
        head.addWidget(logo, 0, Qt.AlignVCenter)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)

        title = QLabel(self.APP_NAME)
        f = QFont(self._font_family)
        f.setPixelSize(22)
        f.setWeight(QFont.Bold)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 3)
        title.setFont(f)
        title.setStyleSheet("color: #1a1d24; background: transparent;")

        subtitle = QLabel(self.APP_SUBTITLE)
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet(
            "color: #909098; font-size: 12px; background: transparent;"
        )

        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        head.addLayout(title_col, 1)
        lay.addLayout(head)

        # ---- 简介 ----
        desc = QLabel(tr("about_desc"))
        desc.setWordWrap(True)
        desc.setStyleSheet(
            "color: #3a3d44; font-size: 13px; background: transparent;"
        )
        lay.addWidget(desc)

        # ---- 信息卡 ----
        info_card = QFrame()
        info_card.setObjectName("aboutInfo")
        info_card.setStyleSheet("""
            QFrame#aboutInfo {
                background: #f8f9fb;
                border: 1px solid rgba(0, 0, 0, 8);
                border-radius: 12px;
            }
        """)
        grid = QGridLayout(info_card)
        grid.setContentsMargins(16, 12, 16, 12)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(10)

        rows = [
            (tr("about_version"), self.APP_VERSION),
            (tr("about_author"), self.AUTHOR_NAME),
            (tr("about_license"), self.APP_LICENSE),
        ]
        for r, (key_text, value_text) in enumerate(rows):
            key = QLabel(key_text)
            key.setStyleSheet(
                "color: #909098; font-size: 12px; background: transparent;"
            )
            val = QLabel(value_text)
            val.setStyleSheet(
                "color: #1a1d24; font-size: 13px; background: transparent;"
            )
            grid.addWidget(key, r, 0)
            grid.addWidget(val, r, 1)

        repo_key = QLabel(tr("about_repo"))
        repo_key.setStyleSheet(
            "color: #909098; font-size: 12px; background: transparent;"
        )
        repo_val = QLabel(
            f'<a href="{self.APP_REPO}" style="color:#2f6fe0;'
            f' text-decoration:none;">{self.APP_REPO}</a>'
        )
        repo_val.setOpenExternalLinks(True)
        repo_val.setTextFormat(Qt.RichText)
        repo_val.setTextInteractionFlags(Qt.TextBrowserInteraction)
        repo_val.setStyleSheet(
            "font-size: 13px; background: transparent;"
        )
        grid.addWidget(repo_key, len(rows), 0)
        grid.addWidget(repo_val, len(rows), 1)
        grid.setColumnStretch(1, 1)
        lay.addWidget(info_card)

        # ---- 底部按钮 ----
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        close_btn = QPushButton(tr("about_close"))
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setFixedHeight(40)
        close_btn.setMinimumWidth(96)
        close_btn.setAutoDefault(False)
        close_btn.setDefault(True)
        close_btn.setStyleSheet(BTN_PRIMARY_QSS)
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        lay.addLayout(btn_row)
