# -*- coding: utf-8 -*-
"""
叠层弹窗基类 + 通用确认窗口

- _ModalOverlay    深色半透明遮罩 + 居中白色圆角卡片 + 柔和阴影
- ConfirmDialog    标题 / 消息 / 取消 / 确认（可选危险色）

所有需要"卡片式浮窗"的组件（角色编辑器、板子编辑器、角色选择器、
关于窗口）都继承 _ModalOverlay，只需实现自己的 _build_card_content()。

依赖：
    ..i18n → tr
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QWidget, QFrame, QLabel, QPushButton,
    QVBoxLayout, QHBoxLayout, QGraphicsDropShadowEffect,
)
from PySide6.QtGui import QPainter, QColor

from common.i18n import tr
from ..constants import BTN_PRIMARY_QSS, BTN_SECONDARY_QSS, BTN_DANGER_QSS


def _soft_bg(hex_color, alpha=26):
    """把 #rrggbb 转成带透明度的 rgba() 字符串。"""
    c = QColor(hex_color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha})"


# ==================== 叠层基类 ====================
class _ModalOverlay(QDialog):
    """
    叠层弹窗基类。

    子类用法：
        def __init__(self, parent, ...):
            self._my_field = ...
            super().__init__(parent, card_width=540)
            self._build_card_content()      # ← 子类自己实现

        def _build_card_content(self):
            lay = QVBoxLayout(self._card)
            ...                              # 往 self._card 里塞内容
    """

    CARD_WIDTH = 540
    OVERLAY_ALPHA = 120

    def __init__(self, parent=None, card_width=None):
        super().__init__(parent)

        # 无边框 + 半透明背景 + 模态
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)

        # 覆盖父窗口区域
        if parent is not None:
            top = parent.window()
            self.setGeometry(top.geometry())

        if card_width is not None:
            self.CARD_WIDTH = card_width

        self._build_overlay()

    # ---------- 卡片骨架 ----------
    def _build_overlay(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        wrap = QWidget()
        wrap.setStyleSheet("background: transparent;")
        wrap_lay = QVBoxLayout(wrap)
        wrap_lay.setContentsMargins(28, 28, 28, 28)
        wrap_lay.addStretch(1)

        self._card = QFrame()
        self._card.setObjectName("overlayCard")
        self._card.setFixedWidth(self.CARD_WIDTH)
        self._card.setStyleSheet("""
            QFrame#overlayCard {
                background: #ffffff;
                border-radius: 18px;
                border: 1px solid rgba(255, 255, 255, 160);
            }
        """)
        shadow = QGraphicsDropShadowEffect(self._card)
        shadow.setBlurRadius(44)
        shadow.setOffset(0, 12)
        shadow.setColor(QColor(0, 0, 0, 110))
        self._card.setGraphicsEffect(shadow)

        wrap_lay.addWidget(self._card, 0, Qt.AlignCenter)
        wrap_lay.addStretch(1)
        outer.addWidget(wrap)

    # ---------- 遮罩 ----------
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(15, 18, 25, self.OVERLAY_ALPHA))
        p.end()

    # ---------- 通用小组件 ----------
    @staticmethod
    def _make_badge(symbol, color, size=40):
        """圆形浅色徽章，用于确认/提示类弹窗的语义图标。"""
        badge = QLabel(symbol)
        badge.setFixedSize(size, size)
        badge.setAlignment(Qt.AlignCenter)
        badge.setStyleSheet(f"""
            QLabel {{
                background: {_soft_bg(color, 30)};
                color: {color};
                border-radius: {size // 2}px;
                font-size: {size // 2 + 2}px;
                font-weight: bold;
            }}
        """)
        return badge

    # ---------- 点击卡片外关闭 ----------
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            pos_in_card = self._card.mapFrom(self, event.position().toPoint())
            if not self._card.rect().contains(pos_in_card):
                self.reject()
                return
        super().mousePressEvent(event)

    # ---------- 子类必须实现 ----------
    def _build_card_content(self):
        raise NotImplementedError(
            f"{self.__class__.__name__} 必须实现 _build_card_content()"
        )


# ==================== 通用确认窗口 ====================
class ConfirmDialog(_ModalOverlay):
    """标题 / 消息 / 取消 / 确认（danger=True 时确认按钮变红）"""

    def __init__(self, parent, title, message,
                 confirm_text=None, cancel_text=None, danger=False):
        self._title_text = title
        self._message_text = message
        self._confirm_text = confirm_text or tr("editor_save")
        self._cancel_text = cancel_text or tr("editor_cancel")
        self._danger = danger
        super().__init__(parent, card_width=420)
        self._build_card_content()

    def _build_card_content(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(28, 26, 28, 24)
        lay.setSpacing(12)

        accent = "#d13b3f" if self._danger else "#5b8def"
        head = QHBoxLayout()
        head.setSpacing(14)
        head.addWidget(
            self._make_badge("!" if self._danger else "?", accent),
            0, Qt.AlignTop,
        )
        title = QLabel(self._title_text)
        title.setWordWrap(True)
        title.setStyleSheet(
            "font-size: 18px; font-weight: bold; color: #1a1d24;"
            " background: transparent; padding-top: 4px;"
        )
        head.addWidget(title, 1)
        lay.addLayout(head)

        message = QLabel(self._message_text)
        message.setWordWrap(True)
        message.setStyleSheet(
            "font-size: 14px; color: #5a5d64; background: transparent;"
        )
        lay.addWidget(message)

        lay.addSpacing(8)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)

        cancel_btn = QPushButton(self._cancel_text)
        cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_btn.setFixedHeight(40)
        cancel_btn.setMinimumWidth(92)
        cancel_btn.setAutoDefault(False)
        cancel_btn.setStyleSheet(BTN_SECONDARY_QSS)
        cancel_btn.clicked.connect(self.reject)

        confirm_btn = QPushButton(self._confirm_text)
        confirm_btn.setCursor(Qt.PointingHandCursor)
        confirm_btn.setFixedHeight(40)
        confirm_btn.setMinimumWidth(92)
        confirm_btn.setAutoDefault(False)
        confirm_btn.setStyleSheet(
            BTN_DANGER_QSS if self._danger else BTN_PRIMARY_QSS)
        confirm_btn.clicked.connect(self.accept)

        # 危险操作默认聚焦「取消」，避免误触回车确认
        if self._danger:
            cancel_btn.setDefault(True)
        else:
            confirm_btn.setDefault(True)

        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(confirm_btn)
        lay.addLayout(btn_row)

    # ---------- 静态便捷方法 ----------
    @staticmethod
    def ask(parent, title, message,
            confirm_text=None, cancel_text=None, danger=False) -> bool:
        """一行调用完成确认，返回 True / False"""
        dlg = ConfirmDialog(
            parent, title, message,
            confirm_text=confirm_text,
            cancel_text=cancel_text,
            danger=danger,
        )
        return dlg.exec() == QDialog.Accepted

class MessageDialog(_ModalOverlay):
    """单按钮消息框：标题 + 正文 + 确定（按 kind 显示不同语义徽章）"""

    _KINDS = {
        "info": ("i", "#5b8def"),
        "success": ("✓", "#2e9e5b"),
        "warning": ("!", "#e0a030"),
        "danger": ("!", "#d13b3f"),
    }

    def __init__(self, parent, title, message, button_text=None, kind="info"):
        self._title_text = title
        self._message_text = message
        self._button_text = button_text or tr("dialog_ok")
        self._kind = kind if kind in self._KINDS else "info"
        super().__init__(parent, card_width=420)
        self._build_card_content()

    def _build_card_content(self):
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(28, 26, 28, 24)
        lay.setSpacing(12)

        symbol, accent = self._KINDS[self._kind]
        head = QHBoxLayout()
        head.setSpacing(14)
        head.addWidget(self._make_badge(symbol, accent), 0, Qt.AlignTop)
        title = QLabel(self._title_text)
        title.setWordWrap(True)
        title.setStyleSheet(
            "font-size: 18px; font-weight: bold; color: #1a1d24;"
            " background: transparent; padding-top: 4px;"
        )
        head.addWidget(title, 1)
        lay.addLayout(head)

        message = QLabel(self._message_text)
        message.setWordWrap(True)
        message.setStyleSheet(
            "font-size: 14px; color: #5a5d64; background: transparent;"
        )
        lay.addWidget(message)

        lay.addSpacing(8)
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        ok_btn = QPushButton(self._button_text)
        ok_btn.setCursor(Qt.PointingHandCursor)
        ok_btn.setFixedHeight(40)
        ok_btn.setMinimumWidth(92)
        ok_btn.setAutoDefault(False)
        ok_btn.setStyleSheet(BTN_PRIMARY_QSS)
        ok_btn.setDefault(True)
        ok_btn.clicked.connect(self.accept)
        btn_row.addWidget(ok_btn)
        lay.addLayout(btn_row)

    @staticmethod
    def show_info(parent, title, message):
        MessageDialog(parent, title, message, kind="info").exec()

    @staticmethod
    def show_warning(parent, title, message):
        MessageDialog(parent, title, message, kind="warning").exec()