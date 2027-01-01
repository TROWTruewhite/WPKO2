# -*- coding: utf-8 -*-
"""
Kill 联机房间页面：主持视角 / 玩家视角

- 铺满整个 Kill 区域：顶部标题带（Kill 大字、房间名、菜单 / 返回等）
- 左右各 6 个座位（1-6 / 7-12），中间聊天框、麦克风占位、举报、Log 控制与输入栏
- 聊天、表情直接发送、Log It 记录到默认录制文件夹（无另存为弹窗，仅提示“已保存”）

依赖：..theme、..constants、common.i18n、ui.storage
"""

import copy
import json
import math
import os
import re
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    Qt, Signal, QTimer, QPoint, QPointF, QRectF, QSize, QEvent,
)
from PySide6.QtGui import (
    QColor, QPainter, QPen, QFont, QPainterPath, QLinearGradient,
    QPixmap, QIcon,
)
from PySide6.QtWidgets import (
    QWidget, QLabel, QFrame, QPushButton, QLineEdit, QScrollArea,
    QVBoxLayout, QHBoxLayout, QGridLayout, QSizePolicy, QDialog,
)
from PySide6.QtCore import QStandardPaths

from common.i18n import tr
from .. import theme
from ..constants import PANEL_HEADER_HEIGHT, LINE_EDIT_QSS
from ..widgets.check_box import CheckBox


def _qcolor(value):
    """把主题色（含 rgba(...) 字符串）转成 QColor"""
    s = str(value or "").strip()
    if s.lower().startswith("rgba(") and s.endswith(")"):
        parts = [p.strip() for p in s[5:-1].split(",")]
        if len(parts) == 4:
            try:
                r, g, b = int(parts[0]), int(parts[1]), int(parts[2])
                a = parts[3]
                alpha = (int(float(a[:-1]) * 2.55) if a.endswith("%")
                         else int(float(a)))
                return QColor(r, g, b, max(0, min(255, alpha)))
            except ValueError:
                pass
    return QColor(s)


# ==================== 表情包（大图） ====================
_STICKER_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif")
_STICKER_MAX_PX = 120


def _sticker_dir():
    """自定义表情包图片目录：assets/stickers（把图片丢进去即可自动出现在表情面板）"""
    from common.paths import project_root
    return os.path.join(project_root(), "assets", "stickers")


def _list_sticker_images():
    try:
        names = [
            n for n in os.listdir(_sticker_dir())
            if os.path.splitext(n)[1].lower() in _STICKER_EXTS
            and os.path.isfile(os.path.join(_sticker_dir(), n))
        ]
    except OSError:
        return []
    return sorted(names)


def _sticker_image_path(token):
    """由 sticker 消息内容（img:文件名）解析安全的本机图片路径"""
    text = str(token or "")
    if not text.startswith("img:"):
        return ""
    name = os.path.basename(text[4:].strip())
    if not name or os.path.splitext(name)[1].lower() not in _STICKER_EXTS:
        return ""
    path = os.path.join(_sticker_dir(), name)
    return path if os.path.isfile(path) else ""


_ABILITY_I18N = {
    "wolf_kill": "runner_ability_wolf_kill",
    "seer_check": "runner_ability_seer_check",
    "witch_heal": "runner_ability_witch_heal",
    "witch_poison": "runner_ability_witch_poison",
    "guard_protect": "runner_ability_guard_protect",
    "hunter_shoot": "runner_ability_hunter_shoot",
    "idiot_flip": "runner_ability_idiot_flip",
    "knight_duel": "runner_ability_knight_duel",
}


# ==================== 菜单 ====================
ROOM_MENU_ITEMS = (
    ("start", "key_menu_start"),
    ("manage", "key_menu_manage"),
    ("vote", "key_menu_vote"),
    ("board", "key_menu_board"),
    ("dissolve", "key_menu_dissolve"),
)


class RoomMenuButton(QPushButton):
    """三个点按钮：点击弹出小型选择窗（QMenu）"""

    actionRequested = Signal(str)

    def __init__(self, parent=None, light_on_dark=True, tooltip_key="key_menu_manage"):
        super().__init__(parent)
        self._light_on_dark = light_on_dark
        self.setFixedSize(38, 38)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setToolTip(tr("key_menu_manage"))
        self.setStyleSheet("background: transparent; border: none;")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        hovered = self.underMouse()
        pressed = self.isDown()
        if pressed:
            bg = QColor(255, 255, 255, 46) if self._light_on_dark else QColor(0, 0, 0, 34)
        elif hovered:
            bg = QColor(255, 255, 255, 30) if self._light_on_dark else QColor(0, 0, 0, 18)
        else:
            bg = None
        if bg is not None:
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(QRectF(self.rect()), 10, 10)
        color = QColor("#ffffff") if self._light_on_dark else QColor(theme.INK)
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        cy = self.height() / 2.0
        cx = self.width() / 2.0
        for dx in (-7.0, 0.0, 7.0):
            p.drawEllipse(QPointF(cx + dx, cy), 2.2, 2.2)
        p.end()

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if event.button() == Qt.LeftButton and self.rect().contains(
                event.position().toPoint()):
            self.show_menu()

    def show_menu(self):
        if getattr(self, "_popup", None) is not None:
            try:
                self._popup.close()
            except RuntimeError:
                pass
        popup = _RoomMenuPopup(
            self, lambda key: self.actionRequested.emit(key))
        self._popup = popup
        popup.adjustSize()
        pos = self.mapToGlobal(QPoint(0, self.height() + 6))
        popup.move(pos)
        popup.show()


def _draw_menu_icon(p, rect, key, color):
    """下拉菜单的线性小图标（sliders / vote / board / dissolve）"""
    p.save()
    pen = QPen(color, 1.7)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    cx, cy = x + w / 2.0, y + h / 2.0

    if key == "start":
        # 播放三角形（开始对局）
        path = QPainterPath()
        path.moveTo(x + w * 0.32, y + h * 0.20)
        path.lineTo(x + w * 0.80, y + h * 0.50)
        path.lineTo(x + w * 0.32, y + h * 0.80)
        path.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawPath(path)
    elif key == "manage":
        # 三条滑杆（参数设置）
        for fy, fx in ((0.24, 0.34), (0.50, 0.66), (0.76, 0.42)):
            ly = y + h * fy
            p.drawLine(QPointF(x + w * 0.12, ly), QPointF(x + w * 0.88, ly))
            p.setBrush(QColor(theme.CARD_BG))
            p.drawEllipse(QPointF(x + w * fx, ly), 2.3, 2.3)
            p.setBrush(Qt.NoBrush)
    elif key == "vote":
        # 投票：三个上升柱状条
        p.drawLine(QPointF(x + w * 0.16, y + h * 0.84),
                   QPointF(x + w * 0.86, y + h * 0.84))
        for fx, top in ((0.32, 0.48), (0.52, 0.26), (0.72, 0.38)):
            p.setBrush(color)
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(
                QRectF(x + w * fx, y + h * top, w * 0.12,
                       y + h * 0.84 - (y + h * top)),
                1.6, 1.6)
    elif key == "board":
        # 板子：圆角矩形 + 内部分隔
        box = QRectF(x + w * 0.16, y + h * 0.16, w * 0.68, h * 0.68)
        p.drawRoundedRect(box, 3.0, 3.0)
        p.drawLine(QPointF(box.center().x(), box.top() + 2),
                   QPointF(box.center().x(), box.bottom() - 2))
        p.drawLine(QPointF(box.left() + 2, box.center().y()),
                   QPointF(box.right() - 2, box.center().y()))
    else:
        # 解散：叉号
        m = 0.26
        p.drawLine(QPointF(x + w * m, y + h * m),
                   QPointF(x + w * (1 - m), y + h * (1 - m)))
        p.drawLine(QPointF(x + w * (1 - m), y + h * m),
                   QPointF(x + w * m, y + h * (1 - m)))
    p.restore()


class _RoomMenuActionButton(QPushButton):
    """现代化下拉菜单项：图标 + 文字 + 圆角悬停高亮"""

    def __init__(self, key, label, danger=False, parent=None):
        super().__init__(parent)
        self._key = key
        self._label = label
        self._danger = bool(danger)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedHeight(40)
        self.setStyleSheet("background: transparent; border: none;")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        hovered = self.underMouse() or self.isDown()
        if hovered:
            if self._danger:
                bg = QColor(theme.DANGER)
                bg.setAlpha(30 if self.isDown() else 20)
            else:
                bg = QColor(theme.ACCENT_SOFT)
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5),
                              9, 9)
        color = QColor(theme.DANGER if self._danger else theme.INK)
        icon_color = QColor(theme.DANGER if self._danger else theme.ACCENT)
        icon_rect = QRectF(12, (self.height() - 18) / 2, 18, 18)
        _draw_menu_icon(p, icon_rect, self._key, icon_color)
        f = self.font()
        f.setPixelSize(13)
        f.setWeight(QFont.Medium)
        p.setFont(f)
        p.setPen(color)
        p.drawText(QRectF(40, 0, self.width() - 48, self.height()),
                   Qt.AlignVCenter | Qt.AlignLeft, self._label)
        p.end()


class _RoomMenuPopup(QFrame):
    """房间菜单弹窗：圆角卡片 + 柔和阴影，替代原生 QMenu"""

    def __init__(self, parent, on_action):
        super().__init__(
            parent,
            Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint,
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self._on_action = on_action
        self.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(3)
        for key, label_key in ROOM_MENU_ITEMS:
            btn = _RoomMenuActionButton(
                key, tr(label_key), danger=(key == "dissolve"), parent=self)
            btn.clicked.connect(
                lambda _=False, k=key: self._choose(k))
            lay.addWidget(btn)
        self.setFixedWidth(236)

    def _choose(self, key):
        self.close()
        if callable(self._on_action):
            self._on_action(key)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        card = QRectF(self.rect()).adjusted(10, 10, -10, -10)
        p.setPen(Qt.NoPen)
        for grow, alpha in ((6, 12), (4, 22), (2, 32)):
            p.setBrush(QColor(0, 0, 0, alpha))
            p.drawRoundedRect(card.adjusted(-grow, -grow + 2, grow, grow + 2),
                              14 + grow, 14 + grow)
        p.setBrush(_qcolor(theme.CARD_BG))
        p.setPen(QPen(_qcolor(theme.CARD_BORDER), 1))
        p.drawRoundedRect(card.adjusted(0.5, 0.5, -0.5, -0.5), 14, 14)
        p.end()


def build_room_menu(parent, pos, on_action):
    """通用的小选择窗：在指定全局坐标弹出并回调 action key"""
    popup = _RoomMenuPopup(parent, on_action)
    popup.adjustSize()
    popup.move(pos)
    popup.show()
    return popup


# ==================== 自绘图标 ====================
class BookIconButton(QPushButton):
    """书本图标按钮"""

    def __init__(self, tooltip="", parent=None):
        super().__init__(parent)
        self.setFixedSize(38, 38)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setToolTip(tooltip)
        self.setStyleSheet("background: transparent; border: none;")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.underMouse():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 30))
            p.drawRoundedRect(QRectF(self.rect()), 10, 10)
        pen = QPen(QColor("#ffffff"), 1.7)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        w, h = 20.0, 15.0
        left = QRectF(cx - w / 2, cy - h / 2, w / 2 - 0.8, h)
        right = QRectF(cx + 0.8, cy - h / 2, w / 2 - 0.8, h)
        p.drawRoundedRect(left, 2.0, 2.0)
        p.drawRoundedRect(right, 2.0, 2.0)
        p.drawLine(QPointF(cx, cy - h / 2 + 1), QPointF(cx, cy + h / 2 - 1))
        # 书页横线
        for dy in (-2.5, 2.0):
            p.drawLine(QPointF(cx - w / 2 + 3.2, cy + dy),
                       QPointF(cx - 3.2, cy + dy))
            p.drawLine(QPointF(cx + 3.2, cy + dy),
                       QPointF(cx + w / 2 - 3.2, cy + dy))
        p.end()

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)


class ExitIconButton(QPushButton):
    """访客退出按钮：无边框，融入房间顶栏的轻量图标按钮"""

    def __init__(self, tooltip="", parent=None):
        super().__init__(parent)
        self.setFixedSize(38, 38)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setToolTip(tooltip)
        self.setStyleSheet("background: transparent; border: none;")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.isDown():
            bg = QColor(255, 255, 255, 44)
        elif self.underMouse():
            bg = QColor(255, 255, 255, 28)
        else:
            bg = None
        if bg is not None:
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(QRectF(self.rect()), 10, 10)
        pen = QPen(
            QColor("#ffffff") if self.underMouse() else QColor("#e3e9f1"),
            1.8,
        )
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        x, y, w, h = 8.0, 9.0, 21.0, 20.0
        door_left = x + 2.0
        door_top = y + 2.0
        door_bottom = y + h - 2.0
        door_right = x + w * 0.42
        p.drawLine(QPointF(door_left, door_top),
                   QPointF(door_left, door_bottom))
        p.drawLine(QPointF(door_left, door_top),
                   QPointF(door_right, door_top))
        p.drawLine(QPointF(door_right, door_top),
                   QPointF(door_right, door_top + h * 0.28))
        arrow_y = y + h * 0.60
        arrow_start = x + w * 0.34
        arrow_end = x + w - 2.0
        p.drawLine(QPointF(arrow_start, arrow_y),
                   QPointF(arrow_end, arrow_y))
        head = w * 0.21
        p.drawLine(QPointF(arrow_end, arrow_y),
                   QPointF(arrow_end - head, arrow_y - head * 0.78))
        p.drawLine(QPointF(arrow_end, arrow_y),
                   QPointF(arrow_end - head, arrow_y + head * 0.78))
        p.end()

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)


class ReportIconButton(QPushButton):
    """举报按钮：三角形感叹号图标，无边框轻量样式"""

    def __init__(self, tooltip="", parent=None):
        super().__init__(parent)
        self.setFixedSize(32, 32)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setToolTip(tooltip)
        self.setStyleSheet("background: transparent; border: none;")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        hovered = self.underMouse() or self.isDown()
        if hovered:
            bg = QColor(theme.DANGER)
            bg.setAlpha(26 if hovered else 16)
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawEllipse(QRectF(self.rect()).adjusted(2, 2, -2, -2))
        color = QColor(theme.DANGER if hovered else theme.MUTED)
        pen = QPen(color, 1.8)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        cx = self.width() / 2.0
        top = 6.5
        bottom = self.height() - 7.5
        half = (bottom - top) * 0.62
        tri = QPainterPath()
        tri.moveTo(cx, top)
        tri.lineTo(cx + half, bottom)
        tri.lineTo(cx - half, bottom)
        tri.closeSubpath()
        p.drawPath(tri)
        p.drawLine(QPointF(cx, 13.0), QPointF(cx, 18.6))
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(cx, 22.2), 1.15, 1.15)
        p.end()

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)


class CheckStepButton(QPushButton):
    """确认当前步骤：对勾图标；未选择操作时禁用并呈灰色"""

    def __init__(self, tooltip="", parent=None):
        super().__init__(parent)
        self.setFixedSize(34, 34)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setToolTip(tooltip)
        self.setStyleSheet("background: transparent; border: none;")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if not self.isEnabled():
            p.setPen(QPen(_qcolor(theme.CARD_BORDER), 1))
            p.setBrush(QColor(0, 0, 0, 8) if not theme.is_dark()
                       else QColor(255, 255, 255, 10))
            p.drawRoundedRect(rect, 10, 10)
            check_color = _qcolor(theme.FAINT)
        else:
            if self.isDown():
                bg = QColor("#3a6fd0")
            elif self.underMouse():
                bg = QColor("#4a7fe0")
            else:
                bg = QColor(theme.ACCENT)
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(rect, 10, 10)
            check_color = QColor("#ffffff")
        pen = QPen(check_color, 2.2)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        path = QPainterPath()
        path.moveTo(10.0, 17.8)
        path.lineTo(15.0, 22.8)
        path.lineTo(24.5, 12.2)
        p.drawPath(path)
        p.end()

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)


class _VoteOptionButton(QPushButton):
    """投票面板里的选项按钮：左侧单选圆点 + 文字，悬停/选中高亮"""

    def __init__(self, text, index, parent=None):
        super().__init__(parent)
        self._text = str(text or "")
        self._index = int(index)
        self._selected = False
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedHeight(40)
        self.setStyleSheet("background: transparent; border: none;")

    def set_selected(self, selected):
        selected = bool(selected)
        if selected != self._selected:
            self._selected = selected
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        enabled = self.isEnabled()
        hovered = enabled and (self.underMouse() or self.isDown())
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self._selected:
            bg = _qcolor(theme.ACCENT_SOFT)
            border = _qcolor(theme.ACCENT)
        elif hovered:
            bg = _qcolor(theme.ACCENT_SOFT)
            bg.setAlpha(150)
            border = _qcolor(theme.ACCENT)
        else:
            bg = _qcolor(theme.TILE_BG)
            border = _qcolor(theme.CARD_BORDER_SOFT)
        p.setPen(QPen(border, 1.4 if self._selected else 1))
        p.setBrush(bg)
        p.drawRoundedRect(rect, 10, 10)

        # 左侧单选圆圈
        cx = 18.0
        cy = self.height() / 2.0
        ring = (_qcolor(theme.ACCENT) if self._selected
                else _qcolor(theme.MUTED if enabled else theme.FAINT))
        p.setPen(QPen(ring, 1.6))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(cx, cy), 6.0, 6.0)
        if self._selected:
            p.setPen(Qt.NoPen)
            p.setBrush(_qcolor(theme.ACCENT))
            p.drawEllipse(QPointF(cx, cy), 3.2, 3.2)

        f = self.font()
        f.setPixelSize(13)
        if self._selected:
            f.setWeight(QFont.DemiBold)
        p.setFont(f)
        text_color = QColor(theme.INK) if enabled else QColor(theme.FAINT)
        p.setPen(text_color)
        p.drawText(
            QRectF(34, 0, self.width() - 44, self.height()),
            Qt.AlignVCenter | Qt.AlignLeft, self._text)
        p.end()

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)


class _VotePanel(QFrame):
    """聊天区域上半部分的投票浮窗：标题 + 选项 + 弃票"""

    voteCasted = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        self._vote = None
        self._you_seat = 0
        self._buttons = []
        self._voted = False
        self._you_choice = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(8)

        header = QHBoxLayout()
        header.setSpacing(8)
        badge = QLabel(tr("kill_vote_badge"), self)
        badge.setStyleSheet(f"""
            QLabel {{
                color: {theme.ACCENT_DARK};
                background: {theme.ACCENT_SOFT};
                border-radius: 8px;
                padding: 2px 9px;
                font-size: 11px;
                font-weight: 600;
            }}
        """)
        header.addWidget(badge, 0, Qt.AlignVCenter)
        header.addStretch(1)
        self._progress = QLabel("", self)
        self._progress.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 11px; background: transparent;"
        )
        header.addWidget(self._progress, 0, Qt.AlignVCenter)
        lay.addLayout(header)

        self._title = QLabel("", self)
        self._title.setWordWrap(True)
        self._title.setStyleSheet(
            f"color: {theme.INK}; font-size: 15px; font-weight: bold;"
            " background: transparent;"
        )
        lay.addWidget(self._title)

        self._options_lay = QVBoxLayout()
        self._options_lay.setContentsMargins(0, 2, 0, 0)
        self._options_lay.setSpacing(7)
        lay.addLayout(self._options_lay)

        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 2, 0, 0)
        bottom.addStretch(1)
        self._abstain_btn = QPushButton(tr("kill_vote_option_abstain"), self)
        self._abstain_btn.setCursor(Qt.PointingHandCursor)
        self._abstain_btn.setFocusPolicy(Qt.NoFocus)
        self._abstain_btn.setFixedHeight(32)
        self._abstain_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent;
                border: 1px solid {theme.CARD_BORDER};
                border-radius: 16px;
                color: {theme.MUTED};
                font-size: 12px;
                padding: 0 16px;
            }}
            QPushButton:hover {{
                background: {theme.ACCENT_SOFT};
                border-color: {theme.ACCENT};
                color: {theme.ACCENT_DARK};
            }}
            QPushButton:disabled {{
                color: {theme.FAINT};
                border-color: {theme.CARD_BORDER_SOFT};
            }}
        """)
        self._abstain_btn.clicked.connect(
            lambda: self._choose(-1))
        bottom.addWidget(self._abstain_btn)
        lay.addLayout(bottom)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        card = QRectF(self.rect()).adjusted(8, 8, -8, -8)
        p.setPen(Qt.NoPen)
        for grow, alpha in ((6, 12), (4, 22), (2, 32)):
            p.setBrush(QColor(0, 0, 0, alpha))
            p.drawRoundedRect(
                card.adjusted(-grow, -grow + 2, grow, grow + 2),
                16 + grow, 16 + grow)
        p.setBrush(_qcolor(theme.CARD_BG))
        p.setPen(QPen(_qcolor(theme.CARD_BORDER), 1))
        p.drawRoundedRect(card.adjusted(0.5, 0.5, -0.5, -0.5), 16, 16)
        p.end()

    def _clear_options(self):
        for btn in self._buttons:
            btn.setParent(None)
            btn.deleteLater()
        self._buttons = []

    def set_vote(self, vote, you_seat):
        self._vote = vote if isinstance(vote, dict) else None
        self._you_seat = int(you_seat or 0)
        self._voted = False
        self._you_choice = None
        self._clear_options()
        if self._vote is None:
            return
        self._title.setText(str(self._vote.get("desc") or ""))
        options = list(self._vote.get("options") or [])
        for i, option in enumerate(options):
            btn = _VoteOptionButton(str(option), i, self)
            btn.clicked.connect(
                lambda _=False, idx=i: self._choose(idx))
            self._options_lay.addWidget(btn)
            self._buttons.append(btn)

        votes = self._vote.get("votes") or []
        done = 0
        for entry in votes:
            if not isinstance(entry, dict):
                continue
            done += 1
            try:
                seat = int(entry.get("seat") or 0)
                choice = int(entry.get("choice"))
            except (TypeError, ValueError):
                continue
            if seat == self._you_seat:
                self._voted = True
                self._you_choice = choice
        total = 0
        try:
            total = int(self._vote.get("total") or 0)
        except (TypeError, ValueError):
            total = 0
        total = max(total, done, 1)
        if self._voted:
            self._apply_voted_state()
        else:
            self._progress.setText(
                tr("kill_vote_progress", done=done, total=total))
            for btn in self._buttons:
                btn.set_selected(False)
                btn.setEnabled(True)
            self._abstain_btn.setEnabled(True)
        self.adjustSize()

    def _apply_voted_state(self):
        self._progress.setText(tr("kill_vote_voted_wait"))
        for i, btn in enumerate(self._buttons):
            btn.set_selected(self._you_choice == i)
            btn.setEnabled(False)
        self._abstain_btn.setEnabled(False)

    def _choose(self, choice):
        if self._vote is None or self._voted:
            return
        self._voted = True
        self._you_choice = int(choice)
        self._apply_voted_state()
        self.voteCasted.emit(int(choice))


class HourglassIcon(QWidget):
    """沙漏图标"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(16, 22)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor(255, 255, 255, 235), 1.6)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        w, h = float(self.width()), float(self.height())
        p.drawLine(QPointF(2.0, 2.0), QPointF(w - 2.0, 2.0))
        p.drawLine(QPointF(2.0, h - 2.0), QPointF(w - 2.0, h - 2.0))
        path = QPainterPath()
        path.moveTo(3.5, 2.0)
        path.lineTo(3.5, 6.5)
        path.lineTo(w / 2.0, h / 2.0)
        path.lineTo(3.5, h - 6.5)
        path.lineTo(3.5, h - 2.0)
        p.drawPath(path)
        path2 = QPainterPath()
        path2.moveTo(w - 3.5, 2.0)
        path2.lineTo(w - 3.5, 6.5)
        path2.lineTo(w / 2.0, h / 2.0)
        path2.lineTo(w - 3.5, h - 6.5)
        path2.lineTo(w - 3.5, h - 2.0)
        p.drawPath(path2)
        p.end()


class MicButton(QPushButton):
    """麦克风占位按钮（正在开发）"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(48, 48)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tr("kill_mic_tip"))
        self.setStyleSheet("background: transparent; border: none;")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        hovered = self.underMouse()
        circle = QRectF(2, 2, self.width() - 4, self.height() - 4)
        p.setPen(QPen(QColor(theme.ACCENT_EDGE if hovered else theme.CARD_BORDER), 1.2))
        p.setBrush(QColor(theme.ACCENT_SOFT if hovered else theme.TILE_BG))
        p.drawEllipse(circle)
        pen = QPen(QColor(theme.ACCENT if hovered else theme.MUTED), 1.8)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        # 麦克风头
        p.drawRoundedRect(QRectF(cx - 4.0, cy - 10.0, 8.0, 13.0), 4.0, 4.0)
        # 支架
        path = QPainterPath()
        path.moveTo(cx - 7.5, cy - 1.0)
        path.quadTo(cx - 7.5, cy + 6.0, cx, cy + 6.0)
        path.quadTo(cx + 7.5, cy + 6.0, cx + 7.5, cy - 1.0)
        p.drawPath(path)
        p.drawLine(QPointF(cx, cy + 6.0), QPointF(cx, cy + 10.5))
        p.drawLine(QPointF(cx - 4.5, cy + 10.5), QPointF(cx + 4.5, cy + 10.5))
        p.end()

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)


class CatEmojiButton(QPushButton):
    """表情猫图标按钮：点击弹出表情小窗，选择后直接发送"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(36, 36)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tr("kill_emoji_tip"))
        self.setStyleSheet("background: transparent; border: none;")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.underMouse():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.ACCENT_SOFT))
            p.drawRoundedRect(QRectF(self.rect()), 9, 9)
        cx, cy = self.width() / 2.0, self.height() / 2.0 + 1.0
        color = QColor("#e6a23c") if not theme.is_dark() else QColor("#f0b95a")
        p.setPen(QPen(color.darker(115), 1.2))
        p.setBrush(color)
        # 猫头（含耳朵）
        path = QPainterPath()
        path.moveTo(cx - 10, cy - 1)
        path.lineTo(cx - 10, cy - 9)
        path.lineTo(cx - 4.5, cy - 5.5)
        path.quadTo(cx, cy - 7.5, cx + 4.5, cy - 5.5)
        path.lineTo(cx + 10, cy - 9)
        path.lineTo(cx + 10, cy - 1)
        path.quadTo(cx + 11, cy + 9, cx, cy + 10)
        path.quadTo(cx - 11, cy + 9, cx - 10, cy - 1)
        p.drawPath(path)
        # 眼睛
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#3a2a18"))
        p.drawEllipse(QPointF(cx - 3.6, cy), 1.3, 1.6)
        p.drawEllipse(QPointF(cx + 3.6, cy), 1.3, 1.6)
        # 鼻子
        p.setBrush(QColor("#d98080"))
        p.drawEllipse(QPointF(cx, cy + 3.2), 1.5, 1.1)
        p.end()

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)


# ==================== 座位 ====================
class SeatWidget(QFrame):
    """一个座位：序号 + 圆形头像 + 名字与信息（点击可选为目标）"""

    clicked = Signal(int)

    AVATAR_COLORS = (
        "#5b8def", "#e07b54", "#2d9c8f", "#8e6fd8",
        "#d95f7a", "#4a9e5c", "#c58a2e", "#4f86b8",
        "#b565a7", "#3f9a95", "#c46b4a", "#6b7fd6",
    )

    def __init__(self, seat, parent=None):
        super().__init__(parent)
        self._seat = seat
        self._occupied = False
        self._selected = False
        self._dead = False
        self._targetable = False
        self._mirrored = seat >= 7  # 右侧座位镜像：名字在头像左、序号在头像右
        self.setObjectName("seatCard")
        self.setFixedHeight(58)
        self._apply_card_style()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(9)

        self._num = QLabel(str(seat), self)
        self._num.setFixedWidth(14)
        self._num.setAlignment(Qt.AlignCenter)
        self._num.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 12px; font-weight: bold;"
            " background: transparent;"
        )

        self._avatar = QLabel(self)
        self._avatar.setFixedSize(34, 34)
        self._avatar.setAlignment(Qt.AlignCenter)

        text_lay = QVBoxLayout()
        text_lay.setContentsMargins(0, 0, 0, 0)
        text_lay.setSpacing(1)
        align = (Qt.AlignRight | Qt.AlignVCenter) if self._mirrored else (
            Qt.AlignLeft | Qt.AlignVCenter)
        self._name = QLabel(self)
        self._name.setAlignment(align)
        self._name.setStyleSheet(
            "background: transparent; font-size: 13px; font-weight: bold;"
        )
        self._info = QLabel(self)
        self._info.setAlignment(align)
        self._info.setStyleSheet(
            "background: transparent; font-size: 11px;"
        )
        text_lay.addWidget(self._name)
        text_lay.addWidget(self._info)

        if self._mirrored:
            # 名字/信息 → 头像 → 序号
            lay.addLayout(text_lay, 1)
            lay.addWidget(self._avatar)
            lay.addWidget(self._num)
        else:
            lay.addWidget(self._num)
            lay.addWidget(self._avatar)
            lay.addLayout(text_lay, 1)

        self.set_waiting()

    def _apply_card_style(self):
        if self._selected:
            bg = theme.ACCENT_SOFT
            border = theme.ACCENT
            width = 2
        elif self._targetable and not self._dead:
            bg = theme.ACCENT_SOFT
            border = theme.ACCENT
            width = 1
        elif self._dead:
            bg = ("rgba(255, 255, 255, 10)" if theme.is_dark()
                  else "rgba(0, 0, 0, 8)")
            border = theme.CARD_BORDER_SOFT
            width = 1
        else:
            bg = theme.TILE_BG
            border = theme.CARD_BORDER_SOFT
            width = 1
        self.setStyleSheet(f"""
            QFrame#seatCard {{
                background: {bg};
                border: {width}px solid {border};
                border-radius: 12px;
            }}
        """)

    def set_selected(self, selected):
        selected = bool(selected and self._occupied and not self._dead)
        if selected == self._selected:
            return
        self._selected = selected
        self._apply_card_style()

    def set_targetable(self, targetable):
        targetable = bool(targetable and self._occupied and not self._dead)
        if targetable == self._targetable:
            return
        self._targetable = targetable
        self.setCursor(
            Qt.PointingHandCursor if (self._occupied and not self._dead)
            else Qt.ArrowCursor)
        self._apply_card_style()

    def reset_game_visual(self):
        changed = self._dead or self._targetable or self._selected
        self._dead = False
        self._targetable = False
        self._selected = False
        if changed:
            if self._occupied:
                self.setCursor(Qt.PointingHandCursor)
            self._apply_card_style()

    def set_game_alive(self, alive, update_text=True):
        alive = bool(alive)
        self._dead = not alive
        if self._occupied:
            if not alive:
                self._selected = False
                self._targetable = False
                self.setCursor(Qt.ArrowCursor)
                if update_text:
                    self._info.setText(tr("kill_game_dead"))
                    self._info.setStyleSheet(
                        f"background: transparent; color: {theme.DANGER};"
                        " font-size: 11px;")
            elif update_text:
                self._info.setText(tr("kill_game_alive"))
                self._info.setStyleSheet(
                    f"background: transparent; color: {theme.MUTED};"
                    " font-size: 11px;")
        self._apply_card_style()

    def mouseReleaseEvent(self, event):
        if (event.button() == Qt.LeftButton and self._occupied
                and self.rect().contains(event.position().toPoint())):
            self.clicked.emit(self._seat)
        super().mouseReleaseEvent(event)

    def set_waiting(self):
        self._occupied = False
        self._selected = False
        self._dead = False
        self._targetable = False
        self.setCursor(Qt.ArrowCursor)
        self._apply_card_style()
        self._name.setText(tr("kill_room_waiting"))
        self._name.setStyleSheet(
            f"background: transparent; color: {theme.FAINT};"
            " font-size: 13px; font-weight: bold;"
        )
        self._info.setText("")
        self._avatar.setText("?")
        self._avatar.setStyleSheet(f"""
            QLabel {{
                background: rgba(0, 0, 0, 10);
                color: {theme.FAINT};
                border: 1px dashed {theme.CARD_BORDER};
                border-radius: 17px;
                font-size: 13px;
                font-weight: bold;
            }}
        """)

    def set_player(self, name, info, color_hex=None):
        self._occupied = True
        self.setCursor(Qt.PointingHandCursor)
        self._apply_card_style()
        self._name.setText(name)
        self._name.setStyleSheet(
            f"background: transparent; color: {theme.INK};"
            " font-size: 13px; font-weight: bold;"
        )
        self._info.setText(info)
        self._info.setStyleSheet(
            f"background: transparent; color: {theme.MUTED}; font-size: 11px;"
        )
        if not color_hex:
            color_hex = self.AVATAR_COLORS[(self._seat - 1) % len(self.AVATAR_COLORS)]
        initial = name.strip()[:1] or "?"
        self._avatar.setText(initial.upper())
        self._avatar.setStyleSheet(f"""
            QLabel {{
                background: {color_hex};
                color: #ffffff;
                border: none;
                border-radius: 17px;
                font-size: 14px;
                font-weight: bold;
            }}
        """)


# ==================== 房间页面 ====================
class KillRoomView(QWidget):
    """主持 / 玩家房间界面：铺满整个 Kill 区域"""

    menuActionRequested = Signal(str)
    dissolveRequested = Signal()
    leaveRequested = Signal()
    toastRequested = Signal(str)
    kickedFromRoom = Signal(str)

    EMOJIS = ("😺", "😸", "😹", "😻", "😼", "😽",
              "🙀", "😿", "😾", "🐱", "🐾", "❤️")

    def __init__(self, font_family, room_name, is_host=True, parent=None,
                 port=0, pin="", server=None, client=None):
        super().__init__(parent)
        self._font_family = font_family
        self._room_name = str(room_name or tr("key_search_unnamed"))
        self._is_host = bool(is_host)
        self._port = int(port or 0)
        self._pin = str(pin or "")
        self._server = server
        self._client = client
        self._you_seat = 1 if self._is_host else 0
        self._host_name = tr("kill_room_host")
        if server is not None:
            self._host_name = str(
                getattr(server, "host_name", "") or self._host_name)
        else:
            try:
                from account import session as account_session
                user = account_session.current_user()
                if user is not None and getattr(user, "nickname", ""):
                    self._host_name = str(user.nickname)
            except Exception:
                pass
        self._room_settings = {
            "allow_mic": True,
            "allow_free_join": True,
            "allow_mid_join": True,
            "allow_search": True,
            "allow_chat": True,
        }
        self._room_tags = []
        self._board = None
        try:
            from ..storage import load_boards
            boards = load_boards() or []
            if boards:
                self._board = copy.deepcopy(boards[0])
        except Exception:
            self._board = None
        self._started_at = datetime.now()
        self._messages = []
        self._record_messages = []
        self._seat_widgets = {}
        self._selected_seat = None
        self._skip_selected = False
        self._game_started = False
        self._game_public = {}
        self._core_prompt = None
        self._core_role = None
        self._core_alive = True
        self._core_notices_seen = []
        self._is_wolf = False
        self._was_game_active = False
        self._chat_channel = "public"
        self._channel_buttons = {}
        self._message_widgets = []
        self._last_sent_text = ""
        self._action_pending = False
        self._chat_card = None
        self._game_bar = None
        self._emoji_popup = None
        self._turn_deadline = None   # 当前步骤行动倒计时截止时间（monotonic 秒）
        self._turn_total = 0

        self.setStyleSheet("background: transparent;")
        self._build_ui()
        self._update_action_controls()
        self._setup_seats()
        self._start_countdown()
        self._append_message(
            tr("kill_chat_welcome", name=self._room_name),
            system=True,
        )
        self._bind_network()

    # ---------- 网络同步 ----------
    def _bind_network(self):
        if self._server is not None:
            self._server.state_changed.connect(self._on_server_state)
            self._server.chat_received.connect(self._on_server_chat)
            self._server.join_requested.connect(self._on_join_requested)
            self._server.report_received.connect(self._on_report_received)
            try:
                self._apply_state(self._server.current_state())
            except Exception:
                pass
        if self._client is not None:
            self._client.roomState.connect(self._on_client_state)
            self._client.chatMessage.connect(self._on_client_chat)
            self._client.chatRejected.connect(self._on_chat_rejected)
            self._client.reportAck.connect(self._on_report_ack)
            self._client.kicked.connect(self._on_client_kicked)
            state = self._client.current_state()
            if isinstance(state, dict):
                self._apply_state(state)

    def _on_server_state(self, state):
        self._apply_state(state)

    def _on_server_chat(self, msg):
        self._on_incoming_chat(msg)

    def _on_client_state(self, state):
        self._apply_state(state)

    def _on_client_chat(self, msg):
        self._on_incoming_chat(msg)

    def _on_client_kicked(self, reason=""):
        self.kickedFromRoom.emit(str(reason or ""))

    # ---------- 举报玩家（仅房主与举报方可见） ----------
    @staticmethod
    def _report_reason_text(code):
        key = {
            "cheat": "kill_report_reason_cheat",
            "profanity": "kill_report_reason_profanity",
            "afk": "kill_report_reason_afk",
            "grief": "kill_report_reason_grief",
        }.get(str(code or ""), "kill_report_reason_other")
        return tr(key)

    def open_report_dialog(self):
        from .kill_room_dialogs import ReportDialog
        seats = self.get_seats_info()
        dlg = ReportDialog(self, seats, self_seat=self._you_seat or 1)
        if dlg.exec() != QDialog.Accepted:
            return
        result = dlg.get_result()
        if not result:
            return
        target, reason, detail = result
        if self._server is not None:
            ok, _report = self._server.submit_report(
                1, target, reason, detail)
            if not ok:
                self.toastRequested.emit(tr("kill_report_invalid"))
        elif self._client is not None:
            if not self._client.send_report(target, reason, detail):
                self.toastRequested.emit(tr("kill_report_send_failed"))

    def _on_report_received(self, report):
        """房主视角：在聊天区显示收到的举报（其他玩家收不到）"""
        if not isinstance(report, dict):
            return
        detail = str(report.get("detail") or "").strip()
        key = "kill_report_notice_detail" if detail else "kill_report_notice"
        text = tr(
            key,
            reporter=str(report.get("reporter_name") or
                         tr("kill_room_player_role")),
            target=report.get("target_seat"),
            reason=self._report_reason_text(report.get("reason")),
            detail=detail,
        )
        self._append_message(text, system=True)
        self.toastRequested.emit(tr("kill_report_received_toast"))

    def _on_report_ack(self, data):
        """举报方视角：只给自己显示一条已提交提示"""
        if not isinstance(data, dict) or not data.get("ok"):
            return
        text = tr(
            "kill_report_sent",
            seat=data.get("target"),
            reason=self._report_reason_text(data.get("reason")),
        )
        self._append_message(text, system=True)
        self.toastRequested.emit(text)

    # ---------- 加入申请（关闭自由加入时由房主确认） ----------
    def _on_join_requested(self, req_id):
        # 用排队调用弹出确认窗，避免在服务端处理网络消息的栈里嵌套事件循环
        QTimer.singleShot(0, lambda r=req_id: self._ask_join_request(r))

    def _ask_join_request(self, req_id):
        server = self._server
        if server is None or not self._is_host:
            return
        try:
            name = server.pending_name(req_id)
        except RuntimeError:
            return
        if name is None:
            return
        from ..widgets import ConfirmDialog
        ok = ConfirmDialog.ask(
            self,
            tr("kill_join_request_title"),
            tr("kill_join_request_msg", name=name),
            confirm_text=tr("kill_join_request_allow"),
        )
        if self._server is not server:
            return
        try:
            server.answer_join_request(req_id, bool(ok))
        except RuntimeError:
            pass

    def _on_incoming_chat(self, msg):
        if not isinstance(msg, dict):
            return
        text = str(msg.get("text") or "")
        if not text:
            return
        if msg.get("system"):
            self._append_message(text, system=True)
            return
        name = str(msg.get("name") or tr("kill_room_player_role"))
        channel = "wolf" if msg.get("channel") == "wolf" else "public"
        kind = "sticker" if msg.get("kind") == "sticker" else "text"
        try:
            seat = int(msg.get("seat") or 0)
        except (TypeError, ValueError):
            seat = 0
        self_msg = bool(seat and seat == self._you_seat)
        self._append_message(
            text, sender=name, self_msg=self_msg, channel=channel, kind=kind)

    def _on_chat_rejected(self, code):
        """服务器拒绝了发言（夜晚禁言 / 已出局 / 频道限制等）"""
        self.toastRequested.emit(self._chat_reject_text(code))
        if not self._input.text().strip() and self._last_sent_text:
            self._input.setText(self._last_sent_text)
            self._last_sent_text = ""

    @staticmethod
    def _chat_reject_text(code):
        key = {
            "disabled": "kill_chat_reject_disabled",
            "night": "kill_chat_reject_night",
            "dead": "kill_chat_reject_dead",
            "not_wolf": "kill_chat_reject_not_wolf",
            "wolf_channel": "kill_chat_reject_wolf_channel",
        }.get(str(code or ""), "kill_chat_send_failed")
        return tr(key)

    def _apply_state(self, state):
        if not isinstance(state, dict):
            return
        name = str(state.get("name") or "").strip()
        if name and name != self._room_name:
            self._room_name = name
            self._room_label.setText(name)
            self._room_label.setToolTip(name)
        settings = state.get("settings")
        if isinstance(settings, dict):
            self._room_settings.update(settings)
            self._apply_room_settings()
        tags = state.get("tags")
        if isinstance(tags, list):
            self._apply_room_tags([str(t) for t in tags if t])
        board = state.get("board")
        if isinstance(board, dict) and board:
            self._board = copy.deepcopy(board)
        try:
            self._you_seat = int(state.get("you_seat") or self._you_seat)
        except (TypeError, ValueError):
            pass
        seats = state.get("seats")
        if isinstance(seats, list):
            by_seat = {}
            for entry in seats:
                if isinstance(entry, dict):
                    try:
                        by_seat[int(entry.get("seat") or 0)] = entry
                    except (TypeError, ValueError):
                        pass
            for seat in range(1, 13):
                entry = by_seat.get(seat)
                widget = self._seat_widgets.get(seat)
                if widget is None:
                    continue
                if not isinstance(entry, dict) or not entry.get("occupied"):
                    if seat == 1:
                        widget.set_player(
                            self._host_name, tr("kill_room_host_role"))
                    else:
                        widget.set_waiting()
                    continue
                info = str(entry.get("info") or "")
                if (not self._is_host and seat == self._you_seat
                        and seat != 1):
                    info = f"{tr('kill_room_player_role')} · {tr('kill_room_you')}"
                widget.set_player(str(entry.get("name") or ""), info)
        started = state.get("started")
        if isinstance(started, bool):
            self._game_started = started
        game = state.get("game") if isinstance(state.get("game"), dict) else {}
        private = (state.get("game_private")
                   if isinstance(state.get("game_private"), dict) else {})
        self._game_public = game
        self._action_pending = False
        prompt = private.get("prompt")
        self._core_prompt = prompt if isinstance(prompt, dict) else None
        role = private.get("role")
        self._core_role = role if isinstance(role, dict) else None
        self._core_alive = bool(private.get("alive", True))
        self._is_wolf = bool(private.get("is_wolf", False))
        if not game.get("started"):
            self._core_prompt = None
        now_active = bool(game.get("started") and not game.get("finished"))
        if self._was_game_active and not now_active and game.get("finished"):
            self.toastRequested.emit(tr("kill_game_over_toast"))
        self._was_game_active = now_active

        # 私密提示（预言家查验结果等）只追加到本地聊天
        notices = [str(n) for n in (private.get("notices") or []) if n]
        prev = self._core_notices_seen
        if notices != prev:
            if prev and notices[:len(prev)] == prev:
                new_notices = notices[len(prev):]
            elif prev:
                new_notices = notices[-1:]
            else:
                new_notices = notices
            for msg in new_notices:
                self._append_message(msg, system=True)
            self._core_notices_seen = notices

        targets = set((self._core_prompt or {}).get("targets") or [])
        if self._selected_seat is not None and self._selected_seat not in targets:
            sel = self._seat_widgets.get(self._selected_seat)
            if sel is not None:
                sel.set_selected(False)
            self._selected_seat = None
        if self._skip_selected and not (
                self._core_prompt and self._core_prompt.get("allow_skip")):
            self._skip_selected = False
            self._apply_skip_style()

        self._apply_game_ui(game, private)
        self._sync_turn_deadline(game)
        self._sync_chat_channel()
        self._update_action_controls()
        self._apply_vote_state(state.get("vote"))

    # ---------- 对局状态展示 ----------
    def _prompt_action_text(self, prompt):
        ptype = str(prompt.get("type") or "")
        if ptype in ("night", "skill"):
            ability = str(prompt.get("ability") or "")
            key = _ABILITY_I18N.get(ability)
            if key:
                return tr(key)
            role_name = str(prompt.get("role_name") or ability)
            return role_name or ptype
        if ptype == "hunter":
            return tr("kill_game_action_hunter")
        if ptype == "vote":
            return tr("kill_game_action_vote")
        if ptype == "sheriff_signup":
            return tr("kill_game_action_sheriff_signup")
        if ptype == "sheriff_vote":
            return tr("kill_game_action_sheriff_pk"
                      if prompt.get("pk")
                      else "kill_game_action_sheriff_vote")
        return ptype

    def _apply_game_ui(self, game, private):
        if self._game_bar is None:
            return
        if not game.get("started"):
            self._game_bar.setVisible(False)
            for w in self._seat_widgets.values():
                w.reset_game_visual()
            return
        self._game_bar.setVisible(True)

        role = self._core_role or {}
        role_name = str(role.get("name") or "")
        if role_name:
            key = ("kill_game_role_label_sheriff" if private.get("sheriff")
                   else "kill_game_role_label")
            self._role_label.setText(tr(key, role=role_name))
        else:
            self._role_label.setText("—")
        self._role_label.setVisible(True)

        teammates = [t for t in (private.get("wolf_teammates") or [])
                     if isinstance(t, dict)]
        if teammates:
            seats = "、".join(str(t.get("seat")) for t in teammates)
            self._teammates_label.setText(
                tr("kill_game_teammates", seats=seats))
            self._teammates_label.setVisible(True)
        else:
            self._teammates_label.setVisible(False)

        finished = bool(game.get("finished"))
        day = int(game.get("day") or 1)
        phase = str(game.get("phase") or "day")
        if finished:
            self._phase_label.setText(tr("kill_game_phase_over"))
        elif phase == "night":
            self._phase_label.setText(
                tr("kill_game_phase_night", day=day))
        elif phase == "vote":
            self._phase_label.setText(tr("kill_game_phase_vote", day=day))
        elif phase == "sheriff":
            self._phase_label.setText(
                tr("kill_game_phase_sheriff", day=day))
        elif phase == "hunter":
            self._phase_label.setText(tr("kill_game_phase_hunter"))
        else:
            self._phase_label.setText(tr("kill_game_phase_day", day=day))

        prompt = self._core_prompt if not finished else None
        if finished:
            winner = game.get("winner")
            text = tr("runner_winner_good" if winner == "good"
                      else "runner_winner_wolf")
            color = "#2e7d43" if winner == "good" else "#a81f28"
            self._prompt_label.setText(text)
        elif prompt:
            action = self._prompt_action_text(prompt)
            if prompt.get("targets"):
                text = tr("kill_game_prompt_turn", action=action)
            else:
                text = tr("kill_game_prompt_empty", action=action)
            color = theme.INK
            self._prompt_label.setText(text)
        elif not self._core_alive:
            color = theme.MUTED
            self._prompt_label.setText(tr("kill_game_dead_watch"))
        else:
            color = theme.MUTED
            acting = []
            for s in (game.get("acting") or []):
                try:
                    s = int(s)
                except (TypeError, ValueError):
                    continue
                if s != self._you_seat:
                    acting.append(str(s))
            if acting:
                text = tr("kill_game_waiting_action",
                          seats="、".join(acting))
            else:
                text = tr("kill_game_waiting")
            self._prompt_label.setText(text)
        self._prompt_label.setStyleSheet(
            f"color: {color}; font-size: 13px; background: transparent;")

        alive_set = set(game.get("alive") or [])
        targets = set(prompt.get("targets") or []) if prompt else set()
        for seat, widget in self._seat_widgets.items():
            if not widget._occupied:
                continue
            widget.set_game_alive(seat in alive_set, update_text=True)
            widget.set_targetable(seat in targets)
            if widget._selected and seat not in targets:
                widget.set_selected(False)

    # ---------- 对局开始 ----------
    def start_game(self):
        if not self._is_host:
            return
        if self._server is None:
            self.toastRequested.emit(tr("kill_game_err_not_running"))
            return
        if self._game_started and not (self._game_public or {}).get("finished"):
            self.toastRequested.emit(tr("kill_game_started"))
            return
        self._reset_action_state()
        ok, err = self._server.start_game(self._board)
        if not ok:
            self.toastRequested.emit(str(err or tr("kill_game_err_start",
                                                   detail="")))
            return
        self.toastRequested.emit(tr("kill_game_started"))

    # ---------- 投票浮窗 ----------
    def eventFilter(self, obj, event):
        if obj is self._chat_card and event.type() == QEvent.Resize:
            self._layout_vote_panel()
        return super().eventFilter(obj, event)

    def _layout_vote_panel(self):
        panel = getattr(self, "_vote_panel", None)
        card = self._chat_card
        if panel is None or card is None or not panel.isVisible():
            return
        cw, ch = card.width(), card.height()
        if cw <= 0 or ch <= 0:
            return
        width = max(240, min(cw - 24, 520))
        panel.adjustSize()
        height = min(panel.sizeHint().height(), max(120, ch - 12))
        panel.setGeometry((cw - width) // 2, 6, width, height)
        panel.raise_()

    def _apply_vote_state(self, vote):
        panel = getattr(self, "_vote_panel", None)
        if panel is None:
            return
        if not isinstance(vote, dict):
            panel.hide()
            return
        panel.set_vote(vote, self._you_seat)
        panel.show()
        self._layout_vote_panel()
        panel.raise_()

    def _on_vote_cast(self, choice):
        if self._server is not None:
            self._server.cast_vote(1, choice)
        elif self._client is not None:
            self._client.send_vote(choice)

    # ---------- 背景 ----------
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        header_h = min(PANEL_HEADER_HEIGHT, h)
        grad = QLinearGradient(0, 0, w, 0)
        grad.setColorAt(0.0, QColor("#8fa4b8"))
        grad.setColorAt(0.5, QColor("#64798e"))
        grad.setColorAt(1.0, QColor("#3d4c5c"))
        p.fillRect(QRectF(0, 0, w, header_h), grad)
        p.fillRect(QRectF(0, header_h, w, h - header_h), QColor(theme.CANVAS))
        p.end()

    # ---------- 界面 ----------
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_header())

        body = QVBoxLayout()
        body.setContentsMargins(18, 12, 18, 14)
        body.setSpacing(8)

        main_row = QHBoxLayout()
        main_row.setSpacing(14)

        # 左侧座位 1-6
        left_col = QVBoxLayout()
        left_col.setContentsMargins(0, 0, 0, 0)
        left_col.setSpacing(7)
        for seat in range(1, 7):
            w = SeatWidget(seat, self)
            w.clicked.connect(self._on_seat_clicked)
            self._seat_widgets[seat] = w
            left_col.addWidget(w)
        left_col.addStretch(1)
        main_row.addLayout(left_col)

        # 中间：聊天框 + 控制区 + Log + 输入栏
        main_row.addLayout(self._build_center(), 1)

        # 右侧座位 7-12
        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(7)
        for seat in range(7, 13):
            w = SeatWidget(seat, self)
            w.clicked.connect(self._on_seat_clicked)
            self._seat_widgets[seat] = w
            right_col.addWidget(w)
        right_col.addStretch(1)
        main_row.addLayout(right_col)

        body.addLayout(main_row, 1)
        root.addLayout(body, 1)

    def _build_header(self):
        header = QWidget(self)
        header.setFixedHeight(PANEL_HEADER_HEIGHT)
        header.setStyleSheet("background: transparent;")
        grid = QGridLayout(header)
        grid.setContentsMargins(20, 0, 20, 0)
        grid.setSpacing(8)

        # ---------- 左组 ----------
        left = QWidget(header)
        left.setStyleSheet("background: transparent;")
        ll = QHBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(10)

        self._dots_btn = None
        if self._is_host:
            # 房主：最左三个点，右边书本
            self._dots_btn = RoomMenuButton(left, light_on_dark=True)
            self._dots_btn.actionRequested.connect(self.menuActionRequested.emit)
            ll.addWidget(self._dots_btn)
            self._book_btn = BookIconButton(tr("kill_book_tip"), left)
            self._book_btn.clicked.connect(self.open_book_dialog)
            ll.addWidget(self._book_btn)
        else:
            # 访客：最左书本，右边轻量退出图标（无边框，融入顶栏）
            self._book_btn = BookIconButton(tr("kill_book_tip"), left)
            self._book_btn.clicked.connect(self.open_book_dialog)
            ll.addWidget(self._book_btn)
            self._exit_btn = ExitIconButton(tr("kill_room_exit"), left)
            self._exit_btn.clicked.connect(self.leaveRequested.emit)
            ll.addWidget(self._exit_btn)

        # ---------- 中间：房间名（稍大）+ 房间标签 ----------
        center = QWidget(header)
        center.setStyleSheet("background: transparent;")
        center_lay = QVBoxLayout(center)
        center_lay.setContentsMargins(0, 0, 0, 0)
        center_lay.setSpacing(3)

        self._room_label = QLabel(self._room_name, center)
        self._room_label.setAlignment(Qt.AlignCenter)
        f = QFont(self._font_family)
        f.setPixelSize(24)
        f.setWeight(QFont.Bold)
        self._room_label.setFont(f)
        self._room_label.setStyleSheet(
            "color: #ffffff; background: transparent;"
        )
        self._room_label.setToolTip(self._room_name)
        center_lay.addWidget(self._room_label)

        self._tags_host = QWidget(center)
        self._tags_host.setStyleSheet("background: transparent;")
        self._tags_lay = QHBoxLayout(self._tags_host)
        self._tags_lay.setContentsMargins(0, 0, 0, 0)
        self._tags_lay.setSpacing(5)
        self._tags_lay.addStretch(1)
        self._tags_host.setVisible(False)
        center_lay.addWidget(self._tags_host)

        # ---------- 右组：倒计时 + 沙漏 紧挨着最右侧的 Kill ----------
        right = QWidget(header)
        right.setStyleSheet("background: transparent;")
        rl = QHBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(8)
        rl.addStretch(1)
        rl.addWidget(HourglassIcon(right))

        self._count_label = QLabel("10:00", right)
        f = QFont(self._font_family)
        f.setPixelSize(16)
        f.setWeight(QFont.Bold)
        self._count_label.setFont(f)
        self._count_label.setStyleSheet(
            "color: #ffffff; background: transparent;"
        )
        self._count_label.setToolTip(tr("kill_game_turn_timer_tip"))
        rl.addWidget(self._count_label)

        self._kill_title = QLabel("Kill", right)
        f = QFont(self._font_family)
        f.setPixelSize(40)
        f.setWeight(QFont.Bold)
        self._kill_title.setFont(f)
        self._kill_title.setStyleSheet(
            "color: #ffffff; background: transparent;"
        )
        rl.addWidget(self._kill_title)

        grid.addWidget(left, 0, 0, Qt.AlignLeft | Qt.AlignVCenter)
        grid.addWidget(center, 0, 1, Qt.AlignCenter)
        grid.addWidget(right, 0, 2, Qt.AlignRight | Qt.AlignVCenter)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 0)
        grid.setColumnStretch(2, 1)
        return header

    def _build_center(self):
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(8)

        # ---------- 对局状态栏：身份 / 阶段 / 当前行动提示 ----------
        self._game_bar = QFrame(self)
        self._game_bar.setObjectName("uiCard")
        self._game_bar.setStyleSheet(theme.CARD_QSS)
        gb_lay = QVBoxLayout(self._game_bar)
        gb_lay.setContentsMargins(14, 9, 14, 9)
        gb_lay.setSpacing(4)
        gb_top = QHBoxLayout()
        gb_top.setSpacing(8)
        self._role_label = QLabel("", self._game_bar)
        self._role_label.setStyleSheet(f"""
            QLabel {{
                color: {theme.ACCENT_DARK};
                background: {theme.ACCENT_SOFT};
                border-radius: 8px;
                padding: 2px 9px;
                font-size: 12px;
                font-weight: 600;
            }}
        """)
        gb_top.addWidget(self._role_label, 0, Qt.AlignVCenter)
        self._teammates_label = QLabel("", self._game_bar)
        self._teammates_label.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 11px; background: transparent;"
        )
        gb_top.addWidget(self._teammates_label, 0, Qt.AlignVCenter)
        gb_top.addStretch(1)
        self._phase_label = QLabel("", self._game_bar)
        self._phase_label.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 11px; font-weight: 600;"
            " background: transparent;"
        )
        gb_top.addWidget(self._phase_label, 0, Qt.AlignVCenter)
        gb_lay.addLayout(gb_top)
        self._prompt_label = QLabel("", self._game_bar)
        self._prompt_label.setWordWrap(True)
        self._prompt_label.setStyleSheet(
            f"color: {theme.INK}; font-size: 13px; background: transparent;"
        )
        gb_lay.addWidget(self._prompt_label)
        self._game_bar.setVisible(False)
        col.addWidget(self._game_bar)

        # ---------- 聊天记录框 ----------
        chat_card = QFrame(self)
        self._chat_card = chat_card
        chat_card.setObjectName("uiCard")
        chat_card.setStyleSheet(theme.CARD_QSS)
        chat_card.installEventFilter(self)
        chat_lay = QVBoxLayout(chat_card)
        chat_lay.setContentsMargins(12, 10, 12, 10)
        chat_lay.setSpacing(6)

        chat_head = QHBoxLayout()
        chat_head.setContentsMargins(0, 0, 0, 0)
        chat_head.setSpacing(6)
        chat_title = QLabel(tr("kill_chat_title"), chat_card)
        chat_title.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 11px; font-weight: 600;"
            " background: transparent;"
        )
        chat_head.addWidget(chat_title)
        chat_head.addStretch(1)
        self._channel_buttons = {}
        for ch, key in (("public", "kill_chat_channel_public"),
                        ("wolf", "kill_chat_channel_wolf")):
            btn = QPushButton(tr(key), chat_card)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(22)
            btn.setFocusPolicy(Qt.NoFocus)
            btn.setStyleSheet(theme.CHIP_QSS)
            btn.setChecked(ch == "public")
            btn.clicked.connect(
                lambda _=False, c=ch: self._on_channel_clicked(c))
            btn.setVisible(ch == "public")
            chat_head.addWidget(btn)
            self._channel_buttons[ch] = btn
        chat_lay.addLayout(chat_head)

        self._chat_scroll = QScrollArea(chat_card)
        self._chat_scroll.setWidgetResizable(True)
        self._chat_scroll.setFrameShape(QFrame.NoFrame)
        self._chat_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._chat_scroll.setStyleSheet("""
            QScrollArea { background: transparent; border: none; }
            QScrollArea > QWidget > QWidget { background: transparent; }
            QScrollBar:vertical {
                background: transparent; width: 6px; margin: 2px 0;
            }
            QScrollBar::handle:vertical {
                background: rgba(0, 0, 0, 30); border-radius: 3px;
                min-height: 24px;
            }
            QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
        """)
        self._chat_host = QWidget()
        self._chat_host.setStyleSheet("background: transparent;")
        self._chat_lay = QVBoxLayout(self._chat_host)
        self._chat_lay.setContentsMargins(0, 0, 4, 0)
        self._chat_lay.setSpacing(6)
        self._chat_lay.addStretch(1)
        self._chat_scroll.setWidget(self._chat_host)
        chat_lay.addWidget(self._chat_scroll, 1)
        col.addWidget(chat_card, 1)

        # 聊天区域上半部分的现代化投票浮窗
        self._vote_panel = _VotePanel(chat_card)
        self._vote_panel.voteCasted.connect(self._on_vote_cast)
        self._vote_panel.hide()

        # ---------- 举报 / 麦克风 / 不 Log ----------
        controls = QGridLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setHorizontalSpacing(8)
        controls.setColumnStretch(0, 1)
        controls.setColumnStretch(1, 1)
        controls.setColumnStretch(2, 1)

        self._report_btn = ReportIconButton(tr("kill_report"), self)
        self._report_btn.clicked.connect(self.open_report_dialog)
        controls.addWidget(self._report_btn, 0, 0, Qt.AlignLeft | Qt.AlignVCenter)

        mic_col = QVBoxLayout()
        mic_col.setContentsMargins(0, 0, 0, 0)
        mic_col.setSpacing(2)
        mic_host = QWidget(self)
        mic_host.setStyleSheet("background: transparent;")
        mic_row = QHBoxLayout(mic_host)
        mic_row.setContentsMargins(0, 0, 0, 0)
        mic_row.addStretch(1)
        self._mic_btn = MicButton(mic_host)
        self._mic_btn.clicked.connect(
            lambda: self.toastRequested.emit(tr("kill_mic_tip")))
        mic_row.addWidget(self._mic_btn)
        mic_row.addStretch(1)
        mic_wip = QLabel(tr("kill_mic_wip"), mic_host)
        mic_wip.setAlignment(Qt.AlignCenter)
        mic_wip.setStyleSheet(
            f"color: {theme.SUBTLE}; font-size: 10px; background: transparent;"
        )
        self._mic_wip = mic_wip
        mic_col.addWidget(mic_host)
        mic_col.addWidget(mic_wip)
        controls.addLayout(mic_col, 0, 1, Qt.AlignHCenter | Qt.AlignVCenter)

        # 右侧两排：第一排「跳过 + 对勾确认」，第二排「Log It + 记录复选框」
        right_wrap = QWidget(self)
        right_wrap.setStyleSheet("background: transparent;")
        right_col = QVBoxLayout(right_wrap)
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(6)

        step_row = QHBoxLayout()
        step_row.setContentsMargins(0, 0, 0, 0)
        step_row.setSpacing(8)
        step_row.addStretch(1)
        self._skip_btn = QPushButton(tr("kill_step_skip"), right_wrap)
        self._skip_btn.setCursor(Qt.PointingHandCursor)
        self._skip_btn.setFixedHeight(30)
        self._skip_btn.setMinimumWidth(56)
        self._skip_btn.setFocusPolicy(Qt.NoFocus)
        self._skip_btn.clicked.connect(self._on_skip_clicked)
        step_row.addWidget(self._skip_btn, 0, Qt.AlignVCenter)

        self._step_btn = CheckStepButton(tr("kill_confirm_step"), right_wrap)
        self._step_btn.setEnabled(False)
        self._step_btn.clicked.connect(self._on_confirm_step)
        step_row.addWidget(self._step_btn, 0, Qt.AlignVCenter)
        right_col.addLayout(step_row)

        log_row = QHBoxLayout()
        log_row.setContentsMargins(0, 0, 0, 0)
        log_row.setSpacing(8)
        log_row.addStretch(1)
        self._log_label = QLabel(tr("kill_log_btn"), right_wrap)
        self._log_label.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 13px; background: transparent;"
        )
        log_row.addWidget(self._log_label, 0, Qt.AlignVCenter)

        self._log_check = CheckBox("", right_wrap)
        self._log_check.setFixedSize(22, 24)
        self._log_check.setChecked(True)   # 默认记录本局，不受步骤选择影响
        log_row.addWidget(self._log_check, 0, Qt.AlignVCenter)
        right_col.addLayout(log_row)

        controls.addWidget(
            right_wrap, 0, 2, Qt.AlignRight | Qt.AlignVCenter)
        col.addLayout(controls)
        self._apply_skip_style()

        # ---------- 最下面：表情猫 + 输入框 + 发送 ----------
        input_bar = QFrame(self)
        input_bar.setObjectName("uiCard")
        input_bar.setStyleSheet(theme.CARD_QSS)
        in_lay = QHBoxLayout(input_bar)
        in_lay.setContentsMargins(8, 6, 8, 6)
        in_lay.setSpacing(6)

        self._emoji_btn = CatEmojiButton(input_bar)
        self._emoji_btn.clicked.connect(self._open_emoji_popup)
        in_lay.addWidget(self._emoji_btn)

        self._input = QLineEdit(input_bar)
        self._input.setPlaceholderText(tr("kill_chat_placeholder"))
        self._input.setFixedHeight(36)
        self._input.setMaxLength(200)
        self._input.setStyleSheet(LINE_EDIT_QSS + """
            QLineEdit {
                background: transparent;
                border: none;
                padding: 0 6px;
            }
        """)
        self._input.returnPressed.connect(self._on_send_clicked)
        in_lay.addWidget(self._input, 1)

        self._send_btn = QPushButton(tr("kill_chat_send"), input_bar)
        self._send_btn.setCursor(Qt.PointingHandCursor)
        self._send_btn.setFixedHeight(36)
        self._send_btn.setMinimumWidth(64)
        self._send_btn.setFocusPolicy(Qt.NoFocus)
        self._send_btn.setStyleSheet(f"""
            QPushButton {{
                background: {theme.ACCENT};
                border: none;
                border-radius: 18px;
                color: #ffffff;
                font-size: 13px;
                font-weight: bold;
                padding: 0 16px;
            }}
            QPushButton:hover {{ background: #4a7fe0; }}
            QPushButton:pressed {{ background: #3a6fd0; }}
        """)
        self._send_btn.clicked.connect(self._on_send_clicked)
        in_lay.addWidget(self._send_btn)
        col.addWidget(input_bar)
        return col

    # ---------- 座位数据 ----------
    def _setup_seats(self):
        if self._is_host:
            self._seat_widgets[1].set_player(
                self._host_name, tr("kill_room_host_role"))
        else:
            self._seat_widgets[1].set_player(
                tr("kill_room_host"), tr("kill_room_host_role"))
            self._seat_widgets[2].set_player(
                tr("kill_room_you"), tr("kill_room_player_role"))
        # 其余座位保持等待加入状态

    # ---------- 倒计时（对局开始后显示当前步骤剩余时间） ----------
    def _start_countdown(self):
        self._count_timer = QTimer(self)
        self._count_timer.setInterval(200)
        self._count_timer.timeout.connect(self._tick_countdown)
        self._count_timer.start()
        self._update_countdown()

    def _tick_countdown(self):
        self._update_countdown()

    def _sync_turn_deadline(self, game):
        """按服务端下发的剩余秒数同步本步骤倒计时（未开局/已结束时停表）"""
        deadline = None
        total = 0
        if isinstance(game, dict) and game.get("started") and not game.get(
                "finished"):
            try:
                total = int(game.get("timeout_total") or 0)
                left = float(game.get("timeout_left") or 0)
            except (TypeError, ValueError):
                total, left = 0, 0.0
            if total > 0 and left > 0:
                deadline = time.monotonic() + left
        self._turn_total = total
        self._turn_deadline = deadline
        self._update_countdown()

    def _update_countdown(self):
        if self._count_label is None:
            return
        deadline = self._turn_deadline
        if deadline is None:
            # 对局未开始 / 已结束：倒计时不运行
            self._count_label.setText("10:00")
            self._count_label.setStyleSheet(
                "color: #ffffff; background: transparent;")
            return
        left = max(0.0, deadline - time.monotonic())
        secs = int(math.ceil(left))
        m, s = divmod(secs, 60)
        self._count_label.setText(f"{m:02d}:{s:02d}")
        urgent = secs <= 5
        self._count_label.setStyleSheet(
            ("color: #ff9d95; background: transparent;" if urgent
             else "color: #ffffff; background: transparent;"))

    # ---------- 聊天 ----------
    def _append_message(self, text, sender="", system=False, self_msg=False,
                        channel="public", kind="text"):
        now = datetime.now().strftime("%H:%M")
        channel = "wolf" if (channel == "wolf" and not system) else "public"
        kind = "sticker" if (kind == "sticker" and not system) else "text"
        self._messages.append({
            "time": now, "sender": sender, "text": text,
            "system": system, "self": self_msg, "channel": channel,
            "kind": kind,
        })
        record_sender = ("系统" if system else (
            tr("kill_room_you") if self_msg else sender))
        if channel == "wolf":
            record_sender = f"[{tr('kill_chat_channel_wolf')}] {record_sender}"
        record_text = text
        if kind == "sticker" and str(text).startswith("img:"):
            record_text = f"[{tr('kill_emoji_tip')}]"
        self._record_messages.append({
            "time": datetime.now().strftime("%H:%M:%S"),
            "sender": record_sender,
            "text": record_text,
        })

        row_host = QWidget(self._chat_host)
        row_host.setStyleSheet("background: transparent;")
        row = QHBoxLayout(row_host)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)

        if system:
            lbl = QLabel(text, row_host)
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setWordWrap(True)
            lbl.setStyleSheet(f"""
                QLabel {{
                    color: {theme.MUTED};
                    background: {theme.TILE_BG};
                    border-radius: 9px;
                    padding: 4px 10px;
                    font-size: 11px;
                }}
            """)
            row.addStretch(1)
            row.addWidget(lbl)
            row.addStretch(1)
        else:
            col = QVBoxLayout()
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(2)
            who = tr("kill_room_you") if self_msg else sender
            if channel == "wolf":
                who = f"{tr('kill_chat_channel_wolf_tag')} · {who}"
            title = QLabel(f"{who}  {now}", row_host)
            title.setAlignment(Qt.AlignRight if self_msg else Qt.AlignLeft)
            title.setStyleSheet(
                (f"color: #a81f28; font-size: 10px; font-weight: 600;"
                 " background: transparent;")
                if channel == "wolf" else
                (f"color: {theme.SUBTLE}; font-size: 10px;"
                 " background: transparent;")
            )
            if kind == "sticker":
                # 表情包：不画气泡，直接以 120px 大图 / 56px 大号表情展示
                bubble = QLabel(row_host)
                bubble.setStyleSheet(
                    "background: transparent; border: none; padding: 0;")
                bubble.setAlignment(Qt.AlignRight if self_msg else Qt.AlignLeft)
                img_path = _sticker_image_path(text)
                pix = QPixmap(img_path) if img_path else QPixmap()
                if not pix.isNull():
                    pix = pix.scaled(
                        _STICKER_MAX_PX, _STICKER_MAX_PX,
                        Qt.KeepAspectRatio, Qt.SmoothTransformation)
                    bubble.setPixmap(pix)
                    bubble.setFixedSize(pix.size())
                else:
                    shown = ("🖼" if str(text).startswith("img:")
                             else str(text))
                    bubble.setText(shown)
                    bubble.setStyleSheet(
                        "background: transparent; border: none;"
                        " font-size: 56px; padding: 0 2px;")
            else:
                bubble = QLabel(text, row_host)
                bubble.setWordWrap(True)
                bubble.setMaximumWidth(320)
                bubble.setTextInteractionFlags(Qt.TextSelectableByMouse)
                if channel == "wolf":
                    bub_bg = "#a81f28" if self_msg else "rgba(168, 31, 40, 18)"
                    bub_fg = "#ffffff" if self_msg else "#8a1f28"
                    bub_border = ("none" if self_msg
                                  else "1px solid rgba(168, 31, 40, 60)")
                else:
                    bub_bg = theme.ACCENT if self_msg else theme.TILE_BG
                    bub_fg = "#ffffff" if self_msg else theme.INK
                    bub_border = ("none" if self_msg
                                  else f"1px solid {theme.CARD_BORDER_SOFT}")
                bubble.setStyleSheet(f"""
                    QLabel {{
                        background: {bub_bg};
                        color: {bub_fg};
                        border: {bub_border};
                        border-radius: 10px;
                        padding: 6px 10px;
                        font-size: 13px;
                    }}
                """)
            if self_msg:
                bubble.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                col.addWidget(title)
                col.addWidget(bubble, 0, Qt.AlignRight)
                row.addStretch(1)
                row.addLayout(col)
            else:
                col.addWidget(title)
                col.addWidget(bubble, 0, Qt.AlignLeft)
                row.addLayout(col)
                row.addStretch(1)

        self._chat_lay.insertWidget(self._chat_lay.count() - 1, row_host)
        self._message_widgets.append((channel, row_host))
        row_host.setVisible(channel == self._chat_channel)
        QTimer.singleShot(0, self._scroll_chat_bottom)

    def _scroll_chat_bottom(self):
        try:
            bar = self._chat_scroll.verticalScrollBar()
            bar.setValue(bar.maximum())
        except RuntimeError:
            pass

    def _on_send_clicked(self):
        text = self._input.text().strip()
        if not text:
            return
        if self._send_text(text):
            self._input.clear()

    def _send_text(self, text, kind="text"):
        """发送当前频道消息 / 表情（kind="sticker"）；成功返回 True（回显由服务端统一广播）"""
        text = str(text or "").strip()
        if not text:
            return False
        channel = self._chat_channel
        self._last_sent_text = text if kind == "text" else ""
        if self._server is not None:
            ok, code = self._server.send_chat(
                1, text, channel, name=self._host_name, kind=kind)
            if not ok:
                self.toastRequested.emit(self._chat_reject_text(code))
                return False
            return True
        if self._client is not None:
            if not self._client.send_chat(text, channel, kind):
                self.toastRequested.emit(tr("kill_chat_send_failed"))
                return False
            return True
        return False

    # ---------- 聊天频道 / 夜晚禁言 ----------
    def _on_channel_clicked(self, channel):
        if channel == "wolf":
            active = bool(
                self._game_started
                and not (self._game_public or {}).get("finished"))
            if not (self._is_wolf and active):
                return
        self._set_chat_channel(channel)

    def _set_chat_channel(self, channel):
        channel = "wolf" if channel == "wolf" else "public"
        changed = channel != self._chat_channel
        self._chat_channel = channel
        for ch, btn in self._channel_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(ch == channel)
            btn.blockSignals(False)
        if changed:
            for ch, widget in self._message_widgets:
                try:
                    widget.setVisible(ch == channel)
                except RuntimeError:
                    pass
            self._scroll_chat_bottom()
        self._update_chat_controls()

    def _sync_chat_channel(self):
        """根据对局阶段切换频道：夜晚狼人自动进入狼人频道，天亮自动回到房间频道"""
        active = bool(
            self._game_started and not (self._game_public or {}).get("finished"))
        phase = str((self._game_public or {}).get("phase") or "")
        night = active and phase == "night"
        show_wolf = bool(self._is_wolf and active)
        wolf_btn = self._channel_buttons.get("wolf")
        if wolf_btn is not None:
            wolf_btn.setVisible(show_wolf)
        if night and show_wolf and self._core_alive:
            self._set_chat_channel("wolf")
        elif self._chat_channel == "wolf" and not night:
            self._set_chat_channel("public")
        else:
            self._update_chat_controls()

    def _update_chat_controls(self):
        """按房间设置 / 存活状态 / 阶段 / 频道决定输入框是否可用及提示文案"""
        allow = bool(self._room_settings.get("allow_chat", True))
        active = bool(
            self._game_started and not (self._game_public or {}).get("finished"))
        phase = str((self._game_public or {}).get("phase") or "")
        can_send = allow
        ph_key = "kill_chat_placeholder"
        if not allow:
            can_send = False
            ph_key = "kill_chat_disabled_ph"
        elif active:
            if not self._core_alive:
                can_send = False
                ph_key = "kill_chat_dead_ph"
            elif self._chat_channel == "wolf":
                if not self._is_wolf:
                    can_send = False
                elif phase != "night":
                    can_send = False
                    ph_key = "kill_chat_wolf_day_ph"
                else:
                    ph_key = "kill_chat_wolf_ph"
            elif phase == "night":
                can_send = False
                ph_key = ("kill_chat_night_wolf_ph" if self._is_wolf
                          else "kill_chat_night_ph")
        self._input.setEnabled(can_send)
        self._send_btn.setEnabled(can_send)
        self._emoji_btn.setEnabled(can_send)
        self._input.setPlaceholderText(tr(ph_key))

    # ---------- 表情猫 ----------
    def _open_emoji_popup(self):
        if self._emoji_popup is not None:
            try:
                self._emoji_popup.close()
            except RuntimeError:
                pass
            self._emoji_popup = None
            return
        popup = QFrame(self, Qt.Popup | Qt.FramelessWindowHint)
        popup.setObjectName("emojiPopup")
        popup.setStyleSheet(f"""
            QFrame#emojiPopup {{
                background: {theme.CARD_BG};
                border: 1px solid {theme.CARD_BORDER};
                border-radius: 12px;
            }}
        """)
        grid = QGridLayout(popup)
        grid.setContentsMargins(8, 8, 8, 8)
        grid.setSpacing(4)
        # 自定义表情包图片（assets/stickers/*.png 等）优先，其次是内置大号表情
        items = []
        for name in _list_sticker_images():
            items.append(("img", f"img:{name}",
                          os.path.join(_sticker_dir(), name)))
        for e in self.EMOJIS:
            items.append(("emoji", e, ""))
        cols = 6
        for i, (kind, token, path) in enumerate(items):
            btn = QPushButton(popup)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFocusPolicy(Qt.NoFocus)
            if kind == "img":
                btn.setIcon(QIcon(path))
                btn.setIconSize(QSize(46, 46))
                btn.setFixedSize(56, 56)
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background: transparent;
                        border: none;
                        border-radius: 10px;
                    }}
                    QPushButton:hover {{ background: {theme.ACCENT_SOFT}; }}
                """)
            else:
                btn.setText(token)
                btn.setFixedSize(46, 46)
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background: transparent;
                        border: none;
                        border-radius: 8px;
                        font-size: 28px;
                    }}
                    QPushButton:hover {{ background: {theme.ACCENT_SOFT}; }}
                """)
            btn.clicked.connect(
                lambda _=False, tk=token: self._pick_emoji(tk))
            grid.addWidget(btn, i // cols, i % cols)
        popup.adjustSize()
        self._emoji_popup = popup
        origin = self._emoji_btn.mapToGlobal(QPoint(0, 0))
        x = origin.x() - max(0, popup.width() // 2 - 18)
        y = origin.y() - popup.height() - 8
        popup.move(x, max(0, y))
        popup.show()

    def _pick_emoji(self, emoji):
        try:
            if self._emoji_popup is not None:
                self._emoji_popup.close()
        except RuntimeError:
            pass
        self._emoji_popup = None
        self._send_text(emoji, kind="sticker")

    # ---------- 当前步骤 / Log 记录 ----------
    def _apply_skip_style(self):
        disabled_qss = f"""
            QPushButton:disabled {{
                background: transparent;
                border: 1px solid {theme.CARD_BORDER_SOFT};
                color: {theme.FAINT};
            }}
        """
        if self._skip_selected:
            self._skip_btn.setStyleSheet(f"""
                QPushButton {{
                    background: {theme.ACCENT_SOFT};
                    border: 1px solid {theme.ACCENT};
                    border-radius: 15px;
                    color: {theme.ACCENT_DARK};
                    font-size: 12px;
                    font-weight: 600;
                    padding: 0 12px;
                }}
                QPushButton:hover {{ background: {theme.ACCENT_SOFT}; }}
                {disabled_qss}
            """)
        else:
            self._skip_btn.setStyleSheet(f"""
                QPushButton {{
                    background: transparent;
                    border: 1px solid {theme.CARD_BORDER};
                    border-radius: 15px;
                    color: {theme.MUTED};
                    font-size: 12px;
                    padding: 0 12px;
                }}
                QPushButton:hover {{
                    background: {theme.ACCENT_SOFT};
                    border-color: {theme.ACCENT};
                    color: {theme.ACCENT_DARK};
                }}
                {disabled_qss}
            """)

    def _update_action_controls(self):
        prompt = self._core_prompt if self._game_started else None
        allow_skip = bool(prompt and prompt.get("allow_skip"))
        targets = set(prompt.get("targets") or []) if prompt else set()
        selected_ok = self._selected_seat in targets
        ready = (prompt is not None and not self._action_pending
                 and (selected_ok or (self._skip_selected and allow_skip)))
        self._skip_btn.setEnabled(
            bool(prompt and allow_skip and not self._action_pending))
        self._step_btn.setEnabled(ready)
        if prompt:
            ptype = prompt.get("type")
            if ptype == "sheriff_signup":
                self._skip_btn.setText(tr("runner_sheriff_not_run"))
            elif ptype == "vote":
                self._skip_btn.setText(tr("kill_vote_option_abstain"))
            else:
                self._skip_btn.setText(tr("kill_step_skip"))
        else:
            self._skip_btn.setText(tr("kill_step_skip"))
        if prompt is not None and not ready:
            self._step_btn.setToolTip(tr("kill_game_confirm_tip"))
        else:
            self._step_btn.setToolTip("")
        self._step_btn.update()

    def _on_seat_clicked(self, seat):
        widget = self._seat_widgets.get(seat)
        occupied_alive = bool(
            widget is not None and widget._occupied and not widget._dead)
        prompt = self._core_prompt if self._game_started else None
        if self._action_pending:
            return
        if not prompt:
            active = bool(
                self._game_started
                and not (self._game_public or {}).get("finished"))
            if active and occupied_alive and self._core_alive:
                self.toastRequested.emit(tr("kill_game_not_your_turn"))
            return
        if seat not in (prompt.get("targets") or []):
            if occupied_alive:
                self.toastRequested.emit(tr("kill_game_target_invalid"))
            return
        if widget is None or not widget._occupied or widget._dead:
            return
        if self._selected_seat == seat:
            self._selected_seat = None
            widget.set_selected(False)
        else:
            if self._selected_seat is not None:
                old = self._seat_widgets.get(self._selected_seat)
                if old is not None:
                    old.set_selected(False)
            self._selected_seat = seat
            widget.set_selected(True)
            if self._skip_selected:
                self._skip_selected = False
                self._apply_skip_style()
        self._update_action_controls()

    def _on_skip_clicked(self):
        prompt = self._core_prompt if self._game_started else None
        if not prompt or self._action_pending:
            return
        if not prompt.get("allow_skip"):
            return
        if self._selected_seat is not None:
            old = self._seat_widgets.get(self._selected_seat)
            if old is not None:
                old.set_selected(False)
            self._selected_seat = None
        self._skip_selected = not self._skip_selected
        self._apply_skip_style()
        self._update_action_controls()

    def _reset_action_state(self):
        if self._selected_seat is not None:
            old = self._seat_widgets.get(self._selected_seat)
            if old is not None:
                old.set_selected(False)
        self._selected_seat = None
        self._skip_selected = False
        self._apply_skip_style()
        self._update_action_controls()

    def _on_confirm_step(self):
        prompt = self._core_prompt if self._game_started else None
        if not prompt or self._action_pending:
            return
        targets = set(prompt.get("targets") or [])
        use_skip = self._skip_selected and bool(prompt.get("allow_skip"))
        if use_skip:
            target = None
        elif self._selected_seat in targets:
            target = self._selected_seat
        else:
            return
        self._action_pending = True
        self._reset_action_state()
        if self._server is not None:
            if not self._server.submit_game_action(1, target):
                self._action_pending = False
                self._update_action_controls()
                self.toastRequested.emit(tr("kill_game_err_action"))
            else:
                self.toastRequested.emit(tr("kill_game_action_submitted"))
        elif self._client is not None:
            if not self._client.send_game_action(target):
                self._action_pending = False
                self._update_action_controls()
                self.toastRequested.emit(tr("kill_game_err_action"))
            else:
                self.toastRequested.emit(tr("kill_game_action_submitted"))

    def build_record(self):
        players = []
        for seat in range(1, 13):
            w = self._seat_widgets[seat]
            if w._occupied:
                players.append({
                    "seat": seat,
                    "name": w._name.text(),
                    "info": w._info.text(),
                })
            else:
                players.append({"seat": seat, "name": "", "info": ""})
        return {
            "type": "kill_room_record",
            "room": self._room_name,
            "role": "host" if self._is_host else "player",
            "started_at": self._started_at.isoformat(timespec="seconds"),
            "saved_at": datetime.now().isoformat(timespec="seconds"),
            "players": players,
            "messages": list(self._record_messages),
        }

    def save_record(self):
        """保存到默认录制文件夹；不弹保存对话框。返回 (ok, path)"""
        try:
            from ui.storage import load_config
            cfg = load_config()
            base = str(cfg.get("record_dir") or "").strip()
            if not base or not os.path.isdir(base):
                base = (
                    QStandardPaths.writableLocation(
                        QStandardPaths.MoviesLocation)
                    or str(Path.home())
                )
            os.makedirs(base, exist_ok=True)
            safe = re.sub(r'[<>:"/\\|?*]+', "_", self._room_name).strip()
            safe = safe[:40] or "room"
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            path = Path(base) / f"Kill_{safe}_{stamp}.json"
            record = self.build_record()
            with open(path, "w", encoding="utf-8") as f:
                json.dump(record, f, ensure_ascii=False, indent=2)
            return True, str(path)
        except Exception:
            from common.logger import get_logger
            get_logger(__name__).exception("保存 Kill 房间记录失败")
            return False, ""

    def log_enabled(self):
        """右侧 Log It 复选框勾选时才记录本局（默认勾选）"""
        return self._log_check.isChecked()

    def log_disabled(self):
        return not self.log_enabled()

    def finalize_log(self):
        """对局结束时调用：勾选 Log It 才保存本局记录"""
        if self.log_disabled():
            self.toastRequested.emit(tr("kill_log_skipped"))
            return False
        ok, _path = self.save_record()
        self.toastRequested.emit(
            tr("kill_log_saved") if ok else tr("kill_log_failed"))
        return ok

    # ---------- 房间管理 / 投票 / 板子 / 图鉴 ----------
    def get_seats_info(self):
        result = []
        for seat in range(1, 13):
            w = self._seat_widgets[seat]
            result.append({
                "seat": seat,
                "name": w._name.text(),
                "info": w._info.text(),
                "occupied": bool(w._occupied),
            })
        return result

    def kick_seat(self, seat):
        if seat == 1:
            return
        w = self._seat_widgets.get(seat)
        if w is not None and w._occupied:
            w.set_waiting()

    def _apply_room_tags(self, tags):
        """顶栏房间名下方显示房间标签胶囊"""
        if tags == self._room_tags:
            return
        self._room_tags = list(tags)
        while self._tags_lay.count() > 1:
            item = self._tags_lay.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()
        for tag in self._room_tags:
            lbl = QLabel(tag, self._tags_host)
            lbl.setStyleSheet(
                "color: #ffffff; background: rgba(255, 255, 255, 46);"
                " border-radius: 8px; padding: 1px 8px; font-size: 11px;"
                " font-weight: 600;"
            )
            self._tags_lay.insertWidget(self._tags_lay.count() - 1, lbl)
        self._tags_host.setVisible(bool(self._room_tags))

    def _apply_room_settings(self):
        self._update_chat_controls()
        allow_mic = bool(self._room_settings.get("allow_mic", True))
        self._mic_btn.setEnabled(allow_mic)
        if getattr(self, "_mic_wip", None) is not None:
            self._mic_wip.setText(
                tr("kill_mic_wip") if allow_mic else tr("kill_mic_disabled"))
        self._mic_btn.setToolTip(
            tr("kill_mic_tip") if allow_mic else tr("kill_mic_disabled"))

    def open_manage_dialog(self):
        from .kill_room_dialogs import ManageRoomDialog
        blacklist = []
        if self._server is not None:
            try:
                blacklist = self._server.blacklist
            except RuntimeError:
                blacklist = []
        dlg = ManageRoomDialog(
            self, self._room_name, port=self._port, pin=self._pin,
            seats=self.get_seats_info(), settings=self._room_settings,
            blacklist=blacklist)
        if dlg.exec() != QDialog.Accepted:
            return
        result = dlg.get_result()
        if not result:
            return
        new_name = str(result.get("room_name") or "").strip()
        if new_name and new_name != self._room_name:
            self._room_name = new_name
            self._room_label.setText(new_name)
            self._room_label.setToolTip(new_name)
        new_pin = result.get("pin")
        if new_pin is not None:
            self._pin = str(new_pin)
        self._room_settings.update(result.get("settings") or {})
        new_blacklist = result.get("blacklist")
        for seat in result.get("kicked") or []:
            self.kick_seat(int(seat))
        self._apply_room_settings()
        if self._server is not None:
            self._server.update_room_state(
                name=self._room_name, settings=self._room_settings,
                board=self._board, tags=self._room_tags,
                pin=self._pin, blacklist=new_blacklist)
            for seat in result.get("kicked") or []:
                self._server.kick_seat(int(seat))
        self.toastRequested.emit(tr("kill_manage_saved"))

    def open_vote_dialog(self):
        from .kill_room_dialogs import VoteDialog
        dlg = VoteDialog(self)
        if dlg.exec() != QDialog.Accepted:
            return
        result = dlg.get_result()
        if not result:
            return
        desc, options = result
        if self._server is None or not self._server.start_vote(desc, options):
            self.toastRequested.emit(tr("kill_vote_invalid"))
            return
        self.toastRequested.emit(tr("kill_vote_started"))

    def open_board_dialog(self):
        from .kill_room_dialogs import BoardSelectDialog
        from ..storage import load_boards
        boards = load_boards() or []
        dlg = BoardSelectDialog(
            self, self._font_family, current_board=self._board, boards=boards)
        if dlg.exec() != QDialog.Accepted:
            return
        board = dlg.get_board()
        if board:
            self._board = copy.deepcopy(board)
            if self._server is not None:
                self._server.update_room_state(board=self._board)
            self.toastRequested.emit(tr("kill_board_saved"))

    def open_book_dialog(self):
        from .kill_room_dialogs import BoardInfoDialog
        dlg = BoardInfoDialog(self, self._board)
        dlg.exec()

    # ---------- 清理 ----------
    def stop(self):
        try:
            if self._server is not None:
                self._server.state_changed.disconnect(self._on_server_state)
                self._server.chat_received.disconnect(self._on_server_chat)
                self._server.join_requested.disconnect(self._on_join_requested)
                self._server.report_received.disconnect(
                    self._on_report_received)
        except (RuntimeError, TypeError):
            pass
        try:
            if self._client is not None:
                self._client.roomState.disconnect(self._on_client_state)
                self._client.chatMessage.disconnect(self._on_client_chat)
                self._client.chatRejected.disconnect(self._on_chat_rejected)
                self._client.reportAck.disconnect(self._on_report_ack)
                self._client.kicked.disconnect(self._on_client_kicked)
        except (RuntimeError, TypeError):
            pass
        try:
            self._count_timer.stop()
        except (RuntimeError, AttributeError):
            pass
        if self._emoji_popup is not None:
            try:
                self._emoji_popup.close()
            except RuntimeError:
                pass
            self._emoji_popup = None
