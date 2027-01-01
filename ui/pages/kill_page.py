# -*- coding: utf-8 -*-
"""Kill 页面（B0.6）：右侧联机模块

点击主界面右侧 Kill 面板后展开，包含三个功能：
    - 加入房间：填写 IP、端口、PIN（可留空表示无密码）后尝试连接
    - 创建房间：填写房间名、本地端口、PIN 后在本机创建房间
    - 搜索房间：设置 IPv4 范围（0 ~ 指定值）与端口范围（0 ~ 指定值），
               搜索局域网中的房间并在右侧显示

进入对局的功能暂未实现：加入 / 创建成功后保持连接并提示等待。
"""

import copy
import ipaddress

from PySide6.QtCore import QPointF, QRectF, Qt, Signal, QTimer
from PySide6.QtGui import (
    QColor, QIntValidator, QPainter, QPainterPath, QRadialGradient,
)
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from common.i18n import tr
from common.logger import get_logger, safe_slot
from net.client import RoomClient
from net.protocol import (
    DEFAULT_ROOM_PORT, MAX_NAME_LEN, MAX_PIN_LEN, MAX_TAG_LEN, MAX_TAGS,
    clean_tags, default_ipv4_prefix, local_ipv4_addresses,
)
from net.scanner import RoomScanner
from net.server import RoomServer
from ..constants import (
    BTN_PRIMARY_QSS, BTN_SECONDARY_QSS, SCROLL_STYLE, PANEL_HEADER_HEIGHT,
)
from .. import theme
from ..widgets import BoardPickerDialog, ConfirmDialog, FlowLayout
from .kill_room_dialogs import (
    ROOM_SETTING_ITEMS, make_setting_toggle_row,
)
from .kill_room_page import KillRoomView

log = get_logger(__name__)


def _current_account_name(default=""):
    try:
        from account import session as account_session
        user = account_session.current_user()
        if user is not None and getattr(user, "nickname", ""):
            return str(user.nickname)
    except Exception:
        pass
    return default


# Kill 模块统一配色
ACCENT_JOIN = "#50667b"
ACCENT_CREATE = "#3d7ce0"
ACCENT_SEARCH = "#2d9c8f"

_STATUS_STYLES = {
    "muted": ("#6a6d74", "transparent", "transparent"),
    "error": ("#b33136", "rgba(209, 59, 63, 18)", "rgba(209, 59, 63, 42)"),
    "success": ("#237a45", "rgba(46, 158, 91, 20)", "rgba(46, 158, 91, 46)"),
    "warning": ("#9a6510", "rgba(224, 160, 48, 22)", "rgba(224, 160, 48, 52)"),
}

_JOIN_ERROR_KEYS = {
    "refused": "key_err_refused",
    "timeout": "key_err_timeout",
    "wrong_pin": "key_err_wrong_pin",
    "closed": "key_err_closed",
    "not_found": "key_err_not_found",
    "protocol": "key_err_protocol",
    "full": "kill_room_full",
    "rejected": "key_err_rejected",
    "approval_timeout": "key_err_approval_timeout",
    "blacklisted": "key_err_blacklisted",
}

# 创建房间时可一键勾选的预设标签
ROOM_PRESET_TAGS = (
    "key_room_tag_casual", "key_room_tag_competitive", "key_room_tag_newbie",
    "key_room_tag_fun", "key_room_tag_fast", "key_room_tag_voice",
    "key_room_tag_serious", "key_room_tag_chill",
)

PAGE_BACK_QSS = """
QPushButton {
    background: transparent;
    border: none;
    color: #5a6577;
    font-size: 12px;
    font-weight: 600;
    padding: 5px 10px;
    border-radius: 8px;
}
QPushButton:hover {
    color: #1a1d24;
    background: rgba(0, 0, 0, 10);
}
"""

SOFT_DANGER_QSS = """
QPushButton {
    background: rgba(209, 59, 63, 14);
    border: 1px solid rgba(209, 59, 63, 70);
    border-radius: 10px;
    color: #b33136;
    font-size: 13px;
    font-weight: 600;
    padding: 0 20px;
}
QPushButton:hover {
    background: rgba(209, 59, 63, 30);
    border-color: rgba(209, 59, 63, 130);
}
QPushButton:pressed { background: rgba(209, 59, 63, 44); }
"""

KILL_INPUT_QSS = """
QLineEdit {
    background: #ffffff;
    border: 1px solid #d5dbe4;
    border-radius: 10px;
    padding: 0 12px;
    font-size: 13px;
    color: #1a1d24;
    selection-background-color: #5b8def;
}
QLineEdit:hover { border-color: #aeb9c8; }
QLineEdit:focus { border-color: #5b8def; }
QLineEdit:disabled { background: #eef1f5; color: #8b919b; }
QLineEdit[error="true"] {
    border: 1px solid #d13b3f;
    background: #fff7f7;
}
"""


# ==================== 通用小工具 ====================
def _set_status(label, text, kind="muted"):
    """状态提示：空文本隐藏；非普通状态显示为带底色的小横幅"""
    if not text:
        label.setText("")
        label.setVisible(False)
        return
    fg, bg, border = _STATUS_STYLES.get(kind, _STATUS_STYLES["muted"])
    label.setText(text)
    label.setVisible(True)
    if kind == "muted":
        label.setStyleSheet(
            f"color: {fg}; font-size: 12px; background: transparent;"
            " padding: 1px 1px;"
        )
    else:
        label.setStyleSheet(
            f"color: {fg}; font-size: 13px; font-weight: 600;"
            f" background: {bg}; border: 1px solid {border};"
            " border-radius: 9px; padding: 7px 11px;"
        )


def _set_edit_error(edit, has_error):
    value = bool(has_error)
    if bool(edit.property("error")) == value:
        return
    edit.setProperty("error", value)
    edit.style().unpolish(edit)
    edit.style().polish(edit)
    edit.update()


def _make_edit(placeholder="", text="", validator=None, max_len=None):
    edit = QLineEdit(text)
    edit.setFixedHeight(40)
    edit.setStyleSheet(KILL_INPUT_QSS)
    if placeholder:
        edit.setPlaceholderText(placeholder)
    if validator is not None:
        edit.setValidator(validator)
    if max_len is not None:
        edit.setMaxLength(max_len)
    edit.textChanged.connect(
        lambda _text, e=edit: _set_edit_error(e, False))
    return edit


def _make_accent_dot(color, size=8, parent=None):
    dot = QLabel(parent)
    dot.setFixedSize(size, size)
    dot.setStyleSheet(
        f"background: {color}; border-radius: {size // 2}px;"
        " border: none;"
    )
    return dot


def _field_box(label_text, widget, parent=None):
    box = QWidget(parent)
    box.setStyleSheet("background: transparent;")
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    lbl = QLabel(label_text, box)
    lbl.setStyleSheet(
        "color: #4a4f59; font-size: 12px; font-weight: 600;"
        " background: transparent;"
    )
    lay.addWidget(lbl)
    lay.addWidget(widget)
    return box


def _make_card(parent=None):
    card = QFrame(parent)
    card.setObjectName("keyCard")
    card.setStyleSheet("""
        QFrame#keyCard {
            background: #f7f8fa;
            border: 1px solid #e4e9f0;
            border-radius: 18px;
        }
    """)
    return card


def _make_back_link(parent=None):
    btn = QPushButton(tr("key_back_home"), parent)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setStyleSheet(PAGE_BACK_QSS)
    btn.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    return btn


def _range_start_box(text):
    """范围起点（固定为 0）的展示框，与输入框等宽、视觉一致"""
    box = QLabel(text)
    box.setFixedHeight(40)
    box.setAlignment(Qt.AlignCenter)
    box.setStyleSheet("""
        QLabel {
            background: #eef1f5;
            border: 1px solid #e0e5ec;
            border-radius: 10px;
            color: #5a6577;
            font-size: 13px;
        }
    """)
    box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    return box


def _make_tilde(parent=None):
    lbl = QLabel("~", parent)
    lbl.setAlignment(Qt.AlignCenter)
    lbl.setFixedWidth(14)
    lbl.setStyleSheet(
        "color: #6a6d74; font-size: 14px; background: transparent;"
    )
    return lbl


def _wrap_scroll(inner):
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QFrame.NoFrame)
    sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    sa.setStyleSheet(SCROLL_STYLE + """
        QScrollArea { background: transparent; border: none; }
        QScrollArea > QWidget > QWidget { background: transparent; }
    """)
    sa.viewport().setStyleSheet("background: transparent;")
    inner.setStyleSheet("background: transparent;")
    sa.setWidget(inner)
    return sa


def _centered(widget, width):
    """水平居中一个固定宽度的卡片（两侧弹性留白）"""
    holder = QWidget()
    holder.setStyleSheet("background: transparent;")
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    widget.setFixedWidth(width)
    row.addStretch(1)
    row.addWidget(widget)
    row.addStretch(1)
    return holder


# ==================== 首页大按钮 ====================
class BigActionButton(QFrame):
    """可点击的大卡片按钮（标题 + 说明）"""

    clicked = Signal()

    def __init__(self, title, desc, primary=False,
                 accent=ACCENT_JOIN, parent=None):
        super().__init__(parent)
        self._primary = bool(primary)
        self._accent = QColor(accent)
        self._hover = False
        self.setObjectName(
            "keyActionPrimary" if self._primary else "keyActionSecondary")
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_Hover, True)

        lay = QVBoxLayout(self)
        pad_x = 34 if self._primary else 26
        pad_y = 26 if self._primary else 22
        lay.setContentsMargins(pad_x, pad_y, pad_x, pad_y)
        lay.setSpacing(10)
        lay.addStretch(1)

        self._title = QLabel(title, self)
        self._title.setWordWrap(True)
        self._desc = QLabel(desc, self)
        self._desc.setWordWrap(True)
        for lbl in (self._title, self._desc):
            lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            lbl.setStyleSheet("background: transparent;")

        if self._primary:
            self._title.setAlignment(Qt.AlignCenter)
            self._desc.setAlignment(Qt.AlignCenter)
            self._title.setStyleSheet(
                "color: #ffffff; font-size: 31px; font-weight: bold;"
                " background: transparent;"
            )
            self._desc.setStyleSheet(
                "color: rgba(255, 255, 255, 208); font-size: 14px;"
                " background: transparent;"
            )
        else:
            self._title.setAlignment(Qt.AlignCenter)
            self._desc.setAlignment(Qt.AlignCenter)
            self._title.setStyleSheet(
                "color: #1a1d24; font-size: 19px; font-weight: bold;"
                " background: transparent;"
            )
            self._desc.setStyleSheet(
                "color: #6a6d74; font-size: 12px; background: transparent;"
            )

        lay.addWidget(self._title)
        lay.addWidget(self._desc)
        lay.addStretch(1)
        self._apply_style()

    def _apply_style(self):
        if self._primary:
            if self._hover:
                grad = "stop:0 #61798f, stop:1 #3b5064"
            else:
                grad = "stop:0 #50667b, stop:1 #2f4050"
            self.setStyleSheet(f"""
                #keyActionPrimary {{
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                                {grad});
                    border: 1px solid rgba(255, 255, 255, 60);
                    border-radius: 20px;
                }}
            """)
        else:
            bg = "#f0f5fc" if self._hover else "#ffffff"
            border = ("rgba(91, 141, 239, 160)" if self._hover
                      else "rgba(0, 0, 0, 20)")
            self.setStyleSheet(f"""
                #keyActionSecondary {{
                    background: {bg};
                    border: 1px solid {border};
                    border-radius: 18px;
                }}
            """)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        if self._primary:
            # 深色大卡片上的柔和装饰光斑（裁剪在圆角内）
            path = QPainterPath()
            path.addRoundedRect(
                QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5),
                20, 20)
            p.setClipPath(path)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 22 if self._hover else 14))
            r = w * 0.42
            p.drawEllipse(QPointF(w * 0.88, h * 0.12), r, r)
            p.setBrush(QColor(255, 255, 255, 10))
            p.drawEllipse(QPointF(w * 0.08, h * 1.02), w * 0.34, w * 0.34)
        else:
            # 左侧彩色强调条
            bar_h = max(28, h - 48)
            c = QColor(self._accent)
            c.setAlpha(215)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(
                QRectF(0, (h - bar_h) / 2, 4, bar_h), 2, 2)
        p.end()

    def enterEvent(self, event):
        self._hover = True
        self._apply_style()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self._apply_style()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if (event.button() == Qt.LeftButton
                and self.rect().contains(event.position().toPoint())):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)


# ==================== 首页 ====================
class _HomeNightArt(QWidget):
    """联机首页的小插画：弯月 + 星星 + 夜坡，给页面一点美术点缀"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(118, 60)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()

        # 柔和光晕
        halo = QRadialGradient(QPointF(w * 0.5, h * 0.55), w * 0.55)
        c0 = QColor(theme.ACCENT)
        c0.setAlpha(24)
        c1 = QColor(theme.ACCENT)
        c1.setAlpha(0)
        halo.setColorAt(0.0, c0)
        halo.setColorAt(1.0, c1)
        p.setPen(Qt.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QPointF(w * 0.5, h * 0.55), w * 0.52, h * 0.6)

        # 底部夜坡
        hill = QPainterPath()
        hill.moveTo(4, h - 6)
        hill.cubicTo(w * 0.28, h - 22, w * 0.55, h - 2, w - 4, h - 14)
        hill.lineTo(w - 4, h - 2)
        hill.lineTo(4, h - 2)
        hill.closeSubpath()
        c_hill = QColor("#5b8def")
        c_hill.setAlpha(34)
        p.setBrush(c_hill)
        p.drawPath(hill)

        # 弯月
        moon = QPainterPath()
        moon.addEllipse(QRectF(w * 0.42, 9, 26, 26))
        cut = QPainterPath()
        cut.addEllipse(QRectF(w * 0.42 + 9, 5, 25, 25))
        crescent = moon.subtracted(cut)
        c_moon = QColor("#e0a94f")
        c_moon.setAlpha(215)
        p.setBrush(c_moon)
        p.drawPath(crescent)

        # 星星
        c_star = QColor("#e0a94f")
        c_star.setAlpha(180)
        p.setBrush(c_star)
        for fx, fy, r in ((0.22, 0.3, 2.0), (0.78, 0.28, 1.6),
                          (0.68, 0.58, 1.3), (0.13, 0.62, 1.2)):
            p.drawEllipse(QPointF(w * fx, h * fy), r, r)
        p.end()


class KillHomePage(QWidget):
    joinRequested = Signal()
    createRequested = Signal()
    searchRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 2, 0, 2)
        root.setSpacing(0)

        # 顶部插画横幅：左边说明文字，右边弯月星星小景
        hero = QFrame(self)
        hero.setObjectName("killHomeHero")
        hero.setFixedHeight(82)
        hero_lay = QHBoxLayout(hero)
        hero_lay.setContentsMargins(22, 10, 16, 10)
        hero_lay.setSpacing(12)
        hint = QLabel(tr("key_home_hint"))
        hint.setWordWrap(True)
        hint.setStyleSheet(
            "color: #3a4d61; font-size: 13px; background: transparent;"
        )
        hero_lay.addWidget(hint, 1)
        hero_lay.addWidget(_HomeNightArt(hero), 0, Qt.AlignRight | Qt.AlignVCenter)
        hero.setStyleSheet("""
            #killHomeHero {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 rgba(91, 141, 239, 34),
                    stop:0.55 rgba(91, 141, 239, 16),
                    stop:1 rgba(224, 169, 79, 26));
                border: 1px solid rgba(91, 141, 239, 36);
                border-radius: 18px;
            }
        """)
        root.addWidget(hero)
        root.addSpacing(14)

        row = QHBoxLayout()
        row.setSpacing(16)

        self.join_btn = BigActionButton(
            tr("key_join_title"), tr("key_join_desc"),
            primary=True, parent=self,
        )
        self.join_btn.setMinimumHeight(200)
        self.join_btn.setSizePolicy(
            QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.join_btn.clicked.connect(self.joinRequested.emit)

        right_col = QVBoxLayout()
        right_col.setSpacing(16)

        self.create_btn = BigActionButton(
            tr("key_create_title"), tr("key_create_desc"),
            accent=ACCENT_CREATE, parent=self,
        )
        self.create_btn.setMinimumHeight(96)
        self.create_btn.setSizePolicy(
            QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.create_btn.clicked.connect(self.createRequested.emit)

        self.search_btn = BigActionButton(
            tr("key_search_title"), tr("key_search_desc"),
            accent=ACCENT_SEARCH, parent=self,
        )
        self.search_btn.setMinimumHeight(96)
        self.search_btn.setSizePolicy(
            QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.search_btn.clicked.connect(self.searchRequested.emit)

        right_col.addWidget(self.create_btn, 1)
        right_col.addWidget(self.search_btn, 1)

        row.addWidget(self.join_btn, 45)
        row.addLayout(right_col, 55)
        root.addLayout(row, 1)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        # 页面两角的淡色光晕，让留白区域不显得空
        for cx, cy, r, color, alpha in (
            (w * 0.94, h * 0.16, w * 0.30, "#5b8def", 16),
            (w * 0.05, h * 0.98, w * 0.26, "#c9853c", 12),
        ):
            g = QRadialGradient(QPointF(cx, cy), max(1.0, r))
            c0 = QColor(color)
            c0.setAlpha(alpha)
            c1 = QColor(color)
            c1.setAlpha(0)
            g.setColorAt(0.0, c0)
            g.setColorAt(1.0, c1)
            p.setPen(Qt.NoPen)
            p.setBrush(g)
            p.drawEllipse(QPointF(cx, cy), r, r)
        p.end()


# ==================== 加入房间 ====================
class JoinRoomPage(QWidget):
    roomJoined = Signal(dict)
    roomLost = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        self._client = RoomClient(self)
        self._client.joined.connect(self._on_joined)
        self._client.failed.connect(self._on_failed)
        self._client.disconnected.connect(self._on_disconnected)
        self._client.roomClosed.connect(self.roomLost.emit)
        self._client.joinPending.connect(self._on_join_pending)

        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(4, 4, 4, 4)
        v.setSpacing(0)

        card = _make_card(inner)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(24, 16, 24, 20)
        lay.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(8)
        title = QLabel(tr("key_join_title"))
        title.setStyleSheet(
            "color: #1a1d24; font-size: 21px; font-weight: bold;"
            " background: transparent;"
        )
        header.addWidget(_make_accent_dot(ACCENT_JOIN, 8, card))
        header.addWidget(title)
        header.addStretch(1)
        lay.addLayout(header)

        hint = QLabel(tr("key_join_hint"))
        hint.setWordWrap(True)
        hint.setStyleSheet(
            "color: #6a6d74; font-size: 13px; background: transparent;"
        )
        lay.addWidget(hint)

        self._ip_edit = _make_edit(
            tr("key_field_ip_ph"), max_len=64)
        self._port_edit = _make_edit(
            tr("key_field_port_ph"), str(DEFAULT_ROOM_PORT),
            validator=QIntValidator(1, 65535, self), max_len=5,
        )
        self._pin_edit = _make_edit(
            tr("key_field_pin_join_ph"), max_len=MAX_PIN_LEN)

        ip_port_row = QHBoxLayout()
        ip_port_row.setSpacing(12)
        ip_port_row.addWidget(
            _field_box(tr("key_field_ip"), self._ip_edit, card), 2)
        ip_port_row.addWidget(
            _field_box(tr("key_field_port"), self._port_edit, card), 1)
        lay.addLayout(ip_port_row)
        lay.addWidget(_field_box(
            tr("key_field_pin"), self._pin_edit, card))

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self._connect_btn = QPushButton(tr("key_btn_connect"), card)
        self._connect_btn.setCursor(Qt.PointingHandCursor)
        self._connect_btn.setFixedHeight(40)
        self._connect_btn.setMinimumWidth(120)
        self._connect_btn.setStyleSheet(BTN_PRIMARY_QSS)
        self._connect_btn.clicked.connect(self._on_connect_clicked)
        btn_row.addWidget(self._connect_btn)

        self._disconnect_btn = QPushButton(tr("key_btn_disconnect"), card)
        self._disconnect_btn.setCursor(Qt.PointingHandCursor)
        self._disconnect_btn.setFixedHeight(40)
        self._disconnect_btn.setMinimumWidth(110)
        self._disconnect_btn.setStyleSheet(BTN_SECONDARY_QSS)
        self._disconnect_btn.clicked.connect(self._on_disconnect_clicked)
        self._disconnect_btn.setVisible(False)
        btn_row.addWidget(self._disconnect_btn)
        btn_row.addStretch(1)

        self._status = QLabel("", card)
        self._status.setWordWrap(True)
        self._status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._status.setVisible(False)
        lay.addWidget(self._status)

        lay.addLayout(btn_row)

        self._note = QLabel("", card)
        self._note.setWordWrap(True)
        self._note.setStyleSheet(
            "color: #6a6d74; font-size: 12px; background: transparent;"
        )
        self._note.setVisible(False)
        lay.addWidget(self._note)

        v.addStretch(1)
        v.addWidget(_centered(card, 640))
        v.addStretch(1)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(_wrap_scroll(inner))

    # ==================== 交互 ====================
    @staticmethod
    def _player_name():
        return _current_account_name(tr("kill_room_default_player"))

    def prefill_room(self, ip, port, pin=""):
        """从搜索结果带入房间信息；有 PIN 的房间由用户补填 PIN"""
        if self._client.is_joined():
            self._client.disconnect_from_room()
        for edit in (self._ip_edit, self._port_edit, self._pin_edit):
            _set_edit_error(edit, False)
            edit.setEnabled(True)
        self._ip_edit.setText(str(ip or ""))
        self._port_edit.setText(str(port or ""))
        self._pin_edit.setText(str(pin or ""))
        self._set_connected_ui(False)
        self._note.setVisible(False)
        _set_status(self._status, "")
        if pin:
            self._connect_btn.setFocus()
        else:
            self._pin_edit.setFocus()

    def join_direct(self, ip, port, pin=""):
        """搜索结果直接加入：填好房间地址并立即连接"""
        self.prefill_room(ip, port, pin)
        if self._client.is_busy() or self._client.is_joined():
            return
        result = self._validate()
        if result is None:
            return
        ip_text, port_num, pin_text = result
        _set_status(self._status, tr("key_btn_connecting"), "muted")
        self._set_busy(True)
        self._client.connect_to_room(
            ip_text, port_num, pin_text, name=self._player_name())

    def _set_busy(self, busy):
        self._connect_btn.setEnabled(not busy)
        self._connect_btn.setText(
            tr("key_btn_connecting") if busy else tr("key_btn_connect"))
        if busy:
            self._disconnect_btn.setVisible(False)

    def _set_connected_ui(self, connected):
        for edit in (self._ip_edit, self._port_edit, self._pin_edit):
            edit.setEnabled(not connected)
        if connected:
            self._connect_btn.setEnabled(False)
            self._connect_btn.setText(tr("key_btn_connected"))
            self._disconnect_btn.setVisible(True)
            self._disconnect_btn.setEnabled(True)
        else:
            self._connect_btn.setEnabled(True)
            self._connect_btn.setText(tr("key_btn_connect"))
            self._disconnect_btn.setVisible(False)
            self._disconnect_btn.setEnabled(True)

    def _validate(self):
        for edit in (self._ip_edit, self._port_edit, self._pin_edit):
            _set_edit_error(edit, False)

        ip = self._ip_edit.text().strip()
        try:
            addr = ipaddress.ip_address(ip)
            if addr.version != 4:
                raise ValueError
        except ValueError:
            _set_edit_error(self._ip_edit, True)
            _set_status(self._status, tr("key_err_ip_invalid"), "error")
            self._ip_edit.setFocus()
            return None

        port_text = self._port_edit.text().strip()
        try:
            port = int(port_text)
            if not (1 <= port <= 65535):
                raise ValueError
        except ValueError:
            _set_edit_error(self._port_edit, True)
            _set_status(self._status, tr("key_err_port_invalid"), "error")
            self._port_edit.setFocus()
            return None

        pin = self._pin_edit.text().strip()
        if len(pin) > MAX_PIN_LEN:
            _set_edit_error(self._pin_edit, True)
            _set_status(self._status, tr("key_err_too_long"), "error")
            self._pin_edit.setFocus()
            return None
        return str(addr), port, pin

    @safe_slot
    def _on_connect_clicked(self):
        if self._client.is_busy() or self._client.is_joined():
            return
        result = self._validate()
        if result is None:
            return
        ip, port, pin = result
        _set_status(self._status, "")
        self._note.setVisible(False)
        self._set_busy(True)
        self._client.connect_to_room(
            ip, port, pin, name=self._player_name())

    @safe_slot
    def _on_disconnect_clicked(self):
        self._client.disconnect_from_room()
        self._set_connected_ui(False)
        self._note.setVisible(False)
        _set_status(self._status, tr("key_join_disconnected"), "muted")

    @safe_slot
    def _on_joined(self, room):
        self._set_connected_ui(True)
        _set_status(
            self._status,
            tr("key_join_success",
               name=room.get("name") or tr("key_search_unnamed"),
               ip=room.get("ip") or self._ip_edit.text().strip(),
               port=room.get("port") or self._port_edit.text().strip()),
            "success",
        )
        self._note.setText(tr("key_join_connected_note"))
        self._note.setVisible(True)
        data = dict(room) if isinstance(room, dict) else {}
        data.setdefault("name", self._ip_edit.text().strip())
        data.setdefault("port", self._port_edit.text().strip())
        self.roomJoined.emit(data)

    @safe_slot
    def _on_join_pending(self):
        _set_status(self._status, tr("key_join_waiting_approval"), "muted")

    @safe_slot
    def _on_failed(self, code, detail):
        self._set_connected_ui(False)
        self._note.setVisible(False)
        if code == "wrong_pin":
            _set_edit_error(self._pin_edit, True)
            self._pin_edit.setFocus()
        if code in _JOIN_ERROR_KEYS:
            text = tr(_JOIN_ERROR_KEYS[code])
        else:
            text = tr("key_err_network", detail=detail or code)
        _set_status(self._status, text, "error")

    @safe_slot
    def _on_disconnected(self):
        self._set_connected_ui(False)
        self._note.setVisible(False)
        _set_status(self._status, tr("key_join_remote_closed"), "warning")
        self.roomLost.emit()

    # ==================== 清理 ====================
    def leave_cleanup(self):
        if self._client.is_busy() or self._client.is_joined():
            self._client.disconnect_from_room()
        self._set_connected_ui(False)
        self._note.setVisible(False)
        _set_status(self._status, "")

    def shutdown(self):
        try:
            self._client.disconnect_from_room()
        except RuntimeError:
            pass


# ==================== 创建房间 ====================
class CreateRoomPage(QWidget):
    roomCreated = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        self._server = None
        self._boards = []
        self._board = None
        self._selected_tags = []          # 当前勾选的标签（有序）
        self._tag_buttons = {}            # 标签文本 -> 可勾选胶囊按钮
        self._settings_switches = {}      # 设置项 key -> ToggleSwitch

        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(4, 4, 4, 4)
        v.setSpacing(0)

        card = _make_card(inner)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(24, 16, 24, 18)
        lay.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(8)
        title = QLabel(tr("key_create_title"))
        title.setStyleSheet(
            "color: #1a1d24; font-size: 21px; font-weight: bold;"
            " background: transparent;"
        )
        header.addWidget(_make_accent_dot(ACCENT_CREATE, 8, card))
        header.addWidget(title)
        header.addStretch(1)
        lay.addLayout(header)

        self._hint = QLabel(tr("key_create_hint"))
        self._hint.setWordWrap(True)
        self._hint.setStyleSheet(
            "color: #6a6d74; font-size: 13px; background: transparent;"
        )
        lay.addWidget(self._hint)

        self._form_box = QWidget(card)
        self._form_box.setStyleSheet("background: transparent;")
        form_lay = QVBoxLayout(self._form_box)
        form_lay.setContentsMargins(0, 0, 0, 0)
        form_lay.setSpacing(10)

        self._name_edit = _make_edit(
            tr("key_field_room_name_ph"), max_len=MAX_NAME_LEN)
        self._port_edit = _make_edit(
            tr("key_field_port_ph"), str(DEFAULT_ROOM_PORT),
            validator=QIntValidator(1, 65535, self), max_len=5,
        )
        self._pin_edit = _make_edit(
            tr("key_field_pin_create_ph"), max_len=MAX_PIN_LEN)

        form_lay.addWidget(_field_box(
            tr("key_field_room_name"), self._name_edit, self._form_box))

        # ---------- 板子选择 ----------
        form_lay.addWidget(self._build_board_box())

        # ---------- 标签编辑 ----------
        form_lay.addWidget(self._build_tag_box())

        # ---------- 端口 / PIN ----------
        port_row = QHBoxLayout()
        port_row.setSpacing(12)
        port_row.addWidget(_field_box(
            tr("key_field_port"), self._port_edit, self._form_box), 1)
        port_row.addWidget(_field_box(
            tr("key_field_pin"), self._pin_edit, self._form_box), 1)
        form_lay.addLayout(port_row)

        # ---------- 房间设置 ----------
        settings_lbl = QLabel(tr("key_room_settings"), self._form_box)
        settings_lbl.setStyleSheet(
            "color: #4a4f59; font-size: 12px; font-weight: 600;"
            " background: transparent;"
        )
        form_lay.addWidget(settings_lbl)
        grid_host = QWidget(self._form_box)
        grid_host.setStyleSheet("background: transparent;")
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(8)
        for i, (key, title_key, hint_key) in enumerate(ROOM_SETTING_ITEMS):
            row, sw = make_setting_toggle_row(
                grid_host, title_key, hint_key, True)
            self._settings_switches[key] = sw
            grid.addWidget(row, i // 2, i % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        form_lay.addWidget(grid_host)

        lay.addWidget(self._form_box)

        # ---------- 创建成功后的房间信息面板 ----------
        self._room_panel = QFrame(card)
        self._room_panel.setObjectName("killRoomPanel")
        self._room_panel.setStyleSheet("""
            QFrame#killRoomPanel {
                background: #ffffff;
                border: 1px solid #dfe6ee;
                border-radius: 14px;
            }
        """)
        rp = QVBoxLayout(self._room_panel)
        rp.setContentsMargins(16, 14, 16, 14)
        rp.setSpacing(9)

        self._info_name = QLabel("", self._room_panel)
        self._info_name.setWordWrap(True)
        self._info_name.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._info_name.setStyleSheet(
            "color: #1a1d24; font-size: 17px; font-weight: bold;"
            " background: transparent;"
        )
        rp.addWidget(self._info_name)

        self._info_meta = QLabel("", self._room_panel)
        self._info_meta.setWordWrap(True)
        self._info_meta.setStyleSheet(
            "color: #4a5a6b; font-size: 12px; background: transparent;"
        )
        rp.addWidget(self._info_meta)

        chip_row = QHBoxLayout()
        chip_row.setSpacing(8)
        chip_qss = (
            "color: #3a4d61; background: #eaf0f6; border-radius: 9px;"
            " padding: 4px 10px; font-size: 12px; font-weight: 600;"
        )
        self._chip_port = QLabel("", self._room_panel)
        self._chip_port.setStyleSheet(chip_qss)
        self._chip_pin = QLabel("", self._room_panel)
        self._chip_pin.setStyleSheet(chip_qss)
        self._chip_mic = QLabel("", self._room_panel)
        self._chip_mic.setStyleSheet(chip_qss)
        self._chip_join = QLabel("", self._room_panel)
        self._chip_join.setStyleSheet(chip_qss)
        chip_row.addWidget(self._chip_port)
        chip_row.addWidget(self._chip_pin)
        chip_row.addWidget(self._chip_mic)
        chip_row.addWidget(self._chip_join)
        chip_row.addStretch(1)
        rp.addLayout(chip_row)

        addr_title = QLabel(tr("key_create_addresses"), self._room_panel)
        addr_title.setStyleSheet(
            "color: #6a6d74; font-size: 12px; background: transparent;"
        )
        rp.addWidget(addr_title)

        self._info_addrs = QLabel("", self._room_panel)
        self._info_addrs.setWordWrap(True)
        self._info_addrs.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._info_addrs.setStyleSheet("""
            QLabel {
                color: #2f3d4c;
                background: #f5f8fb;
                border: 1px solid #e2e9f1;
                border-radius: 10px;
                padding: 8px 12px;
                font-size: 13px;
            }
        """)
        rp.addWidget(self._info_addrs)

        self._info_wait = QLabel("", self._room_panel)
        self._info_wait.setWordWrap(True)
        self._info_wait.setStyleSheet(
            "color: #6a6d74; font-size: 12px; background: transparent;"
        )
        rp.addWidget(self._info_wait)
        self._room_panel.setVisible(False)
        lay.addWidget(self._room_panel)

        self._status = QLabel("", card)
        self._status.setWordWrap(True)
        self._status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._status.setVisible(False)
        lay.addWidget(self._status)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self._create_btn = QPushButton(tr("key_btn_create"), card)
        self._create_btn.setCursor(Qt.PointingHandCursor)
        self._create_btn.setFixedHeight(40)
        self._create_btn.setMinimumWidth(120)
        self._create_btn.setStyleSheet(BTN_PRIMARY_QSS)
        self._create_btn.clicked.connect(self._on_create_clicked)
        btn_row.addWidget(self._create_btn)

        self._close_btn = QPushButton(tr("key_btn_close_room"), card)
        self._close_btn.setCursor(Qt.PointingHandCursor)
        self._close_btn.setFixedHeight(40)
        self._close_btn.setMinimumWidth(120)
        self._close_btn.setStyleSheet(SOFT_DANGER_QSS)
        self._close_btn.clicked.connect(self._on_close_clicked)
        self._close_btn.setVisible(False)
        btn_row.addWidget(self._close_btn)
        btn_row.addStretch(1)
        lay.addLayout(btn_row)

        v.addStretch(1)
        v.addWidget(_centered(card, 640))
        v.addStretch(1)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(_wrap_scroll(inner))
        self._reload_boards()

    # ==================== 板子 / 标签 / 设置 ====================
    def showEvent(self, event):
        super().showEvent(event)
        # 每次显示都重新读取板子列表，刚新建 / 修改的板子能立即选到
        if not self._is_running():
            self._reload_boards()

    def _build_board_box(self):
        box = QWidget(self._form_box)
        box.setStyleSheet("background: transparent;")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(6)
        lbl = QLabel(tr("key_field_board"), box)
        lbl.setStyleSheet(
            "color: #4a4f59; font-size: 12px; font-weight: 600;"
            " background: transparent;"
        )
        bl.addWidget(lbl)

        row = QFrame(box)
        row.setObjectName("killBoardPick")
        row.setStyleSheet("""
            QFrame#killBoardPick {
                background: #ffffff;
                border: 1px solid #dfe6ee;
                border-radius: 12px;
            }
        """)
        rl = QHBoxLayout(row)
        rl.setContentsMargins(12, 10, 12, 10)
        rl.setSpacing(10)
        self._board_dot = _make_accent_dot(ACCENT_CREATE, 8, row)
        rl.addWidget(self._board_dot, 0, Qt.AlignVCenter)
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        self._board_name = QLabel("", row)
        self._board_name.setStyleSheet(
            "color: #1a1d24; font-size: 14px; font-weight: bold;"
            " background: transparent;"
        )
        self._board_sub = QLabel("", row)
        self._board_sub.setWordWrap(True)
        self._board_sub.setStyleSheet(
            "color: #6a6d74; font-size: 12px; background: transparent;"
        )
        col.addWidget(self._board_name)
        col.addWidget(self._board_sub)
        rl.addLayout(col, 1)
        pick_btn = QPushButton(tr("key_btn_pick_board"), row)
        pick_btn.setCursor(Qt.PointingHandCursor)
        pick_btn.setFixedHeight(30)
        pick_btn.setMinimumWidth(84)
        pick_btn.setFocusPolicy(Qt.NoFocus)
        pick_btn.setStyleSheet(theme.SMALL_BTN_QSS)
        pick_btn.clicked.connect(self._open_board_picker)
        rl.addWidget(pick_btn, 0, Qt.AlignVCenter)
        bl.addWidget(row)
        return box

    def _build_tag_box(self):
        box = QWidget(self._form_box)
        box.setStyleSheet("background: transparent;")
        tl = QVBoxLayout(box)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(6)
        lbl = QLabel(tr("key_field_tags"), box)
        lbl.setStyleSheet(
            "color: #4a4f59; font-size: 12px; font-weight: 600;"
            " background: transparent;"
        )
        tl.addWidget(lbl)

        self._tag_host = QWidget(box)
        self._tag_host.setStyleSheet("background: transparent;")
        self._tag_flow = FlowLayout(self._tag_host, 0, 6, 6)
        tl.addWidget(self._tag_host)
        for key in ROOM_PRESET_TAGS:
            self._add_tag_chip(tr(key), removable=False)

        custom_row = QHBoxLayout()
        custom_row.setSpacing(8)
        self._tag_edit = _make_edit(
            tr("key_tags_custom_ph"), max_len=MAX_TAG_LEN)
        self._tag_edit.setFixedHeight(36)
        self._tag_edit.returnPressed.connect(self._on_add_custom_tag)
        custom_row.addWidget(self._tag_edit, 1)
        add_btn = QPushButton(tr("key_tags_add"), box)
        add_btn.setCursor(Qt.PointingHandCursor)
        add_btn.setFixedHeight(36)
        add_btn.setMinimumWidth(64)
        add_btn.setFocusPolicy(Qt.NoFocus)
        add_btn.setStyleSheet(theme.SMALL_BTN_QSS)
        add_btn.clicked.connect(self._on_add_custom_tag)
        custom_row.addWidget(add_btn)
        tl.addLayout(custom_row)

        hint = QLabel(tr("key_tags_hint", n=MAX_TAGS), box)
        hint.setStyleSheet(
            "color: #8b919b; font-size: 11px; background: transparent;"
        )
        tl.addWidget(hint)
        return box

    def _add_tag_chip(self, text, removable=False):
        btn = QPushButton(text, self._tag_host)
        btn.setCheckable(True)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFixedHeight(28)
        btn.setFocusPolicy(Qt.NoFocus)
        btn.setStyleSheet(theme.CHIP_QSS)
        btn.toggled.connect(
            lambda checked, t=text, b=btn, r=removable:
                self._on_tag_toggled(t, b, bool(checked), r))
        self._tag_flow.addWidget(btn)
        self._tag_buttons[text] = (btn, removable)
        return btn

    def _remove_tag_chip(self, text):
        entry = self._tag_buttons.pop(text, None)
        if entry is None:
            return
        btn = entry[0]
        for i in range(self._tag_flow.count()):
            item = self._tag_flow.itemAt(i)
            if item is not None and item.widget() is btn:
                self._tag_flow.takeAt(i)
                break
        btn.setParent(None)
        btn.deleteLater()

    def _on_tag_toggled(self, text, btn, checked, removable):
        if checked:
            if (text not in self._selected_tags
                    and len(self._selected_tags) >= MAX_TAGS):
                btn.blockSignals(True)
                btn.setChecked(False)
                btn.blockSignals(False)
                _set_status(
                    self._status, tr("key_tags_max", n=MAX_TAGS), "warning")
                return
            if text not in self._selected_tags:
                self._selected_tags.append(text)
        else:
            if text in self._selected_tags:
                self._selected_tags.remove(text)
            if removable:
                self._remove_tag_chip(text)
        if self._status.text() == tr("key_tags_max", n=MAX_TAGS):
            _set_status(self._status, "")

    def _on_add_custom_tag(self, *_):
        text = self._tag_edit.text().strip()[:MAX_TAG_LEN]
        if not text:
            return
        entry = self._tag_buttons.get(text)
        if entry is not None:
            btn = entry[0]
            if not btn.isChecked():
                btn.setChecked(True)
        else:
            if len(self._selected_tags) >= MAX_TAGS:
                _set_status(
                    self._status, tr("key_tags_max", n=MAX_TAGS), "warning")
                return
            btn = self._add_tag_chip(text, removable=True)
            btn.setChecked(True)
        self._tag_edit.clear()

    def _reload_boards(self):
        try:
            from ..storage import load_boards
            loaded = load_boards() or []
        except Exception:
            loaded = []
        self._boards = [b for b in loaded if isinstance(b, dict)]
        if self._boards:
            matched = None
            cur = self._board if isinstance(self._board, dict) else None
            if cur:
                for b in self._boards:
                    if ((cur.get("id") and b.get("id") == cur.get("id"))
                            or b.get("name") == cur.get("name")):
                        matched = b
                        break
            self._board = copy.deepcopy(matched or self._boards[0])
        else:
            self._board = None
        self._refresh_board_box()

    def _refresh_board_box(self):
        board = self._board if isinstance(self._board, dict) else None
        if board:
            total = 0
            for entry in board.get("roles") or []:
                if isinstance(entry, dict):
                    try:
                        total += int(entry.get("count", 0) or 0)
                    except (TypeError, ValueError):
                        pass
            sub = tr("board_player_count", n=total)
            desc = str(board.get("desc") or "").strip()
            if desc:
                sub = f"{sub} · {desc}"
            self._board_dot.setVisible(True)
            self._board_name.setText(
                str(board.get("name") or tr("key_search_unnamed")))
            self._board_name.setStyleSheet(
                "color: #1a1d24; font-size: 14px; font-weight: bold;"
                " background: transparent;"
            )
            self._board_sub.setText(sub)
            self._board_sub.setVisible(bool(sub))
        else:
            self._board_dot.setVisible(False)
            self._board_name.setText(
                tr("key_board_none_selected") if self._boards
                else tr("key_board_no_boards"))
            self._board_name.setStyleSheet(
                "color: #8b919b; font-size: 13px; font-weight: 600;"
                " background: transparent;"
            )
            self._board_sub.setVisible(False)

    def _open_board_picker(self, *_):
        if not self._boards:
            _set_status(self._status, tr("key_board_no_boards"), "warning")
            return
        dlg = BoardPickerDialog(self, self._boards)
        dlg.exec()
        board = dlg.get_board()
        if isinstance(board, dict):
            self._board = copy.deepcopy(board)
            self._refresh_board_box()

    # ==================== 状态 ====================
    def _is_running(self):
        return self._server is not None and self._server.is_running

    def _validate(self):
        for edit in (self._name_edit, self._port_edit, self._pin_edit):
            _set_edit_error(edit, False)

        name = self._name_edit.text().strip()
        if not name:
            _set_edit_error(self._name_edit, True)
            _set_status(self._status, tr("key_err_name_required"), "error")
            self._name_edit.setFocus()
            return None
        if len(name) > MAX_NAME_LEN:
            _set_edit_error(self._name_edit, True)
            _set_status(self._status, tr("key_err_too_long"), "error")
            self._name_edit.setFocus()
            return None

        try:
            port = int(self._port_edit.text().strip())
            if not (1 <= port <= 65535):
                raise ValueError
        except ValueError:
            _set_edit_error(self._port_edit, True)
            _set_status(self._status, tr("key_err_port_invalid"), "error")
            self._port_edit.setFocus()
            return None

        # PIN 可留空：留空表示房间不设置密码
        pin = self._pin_edit.text().strip()
        if len(pin) > MAX_PIN_LEN:
            _set_edit_error(self._pin_edit, True)
            _set_status(self._status, tr("key_err_too_long"), "error")
            self._pin_edit.setFocus()
            return None
        return name, port, pin

    def _refresh_room_info(self):
        server = self._server
        if server is None or not server.is_running:
            self._room_panel.setVisible(False)
            return
        self._info_name.setText(server.name)
        board = server.board if isinstance(server.board, dict) else None
        board_text = (tr("key_create_meta_board",
                         board=board.get("name") or "")
                      if board else tr("key_create_meta_no_board"))
        tags = server.tags
        tags_text = (tr("key_create_meta_tags", tags=" · ".join(tags))
                     if tags else tr("key_create_meta_no_tags"))
        self._info_meta.setText(f"{board_text}　{tags_text}")
        self._chip_port.setText(
            tr("key_room_chip_port", port=server.port))
        if server.pin:
            self._chip_pin.setText(
                tr("key_room_chip_pin", pin=server.pin))
        else:
            self._chip_pin.setText(tr("key_room_chip_no_pin"))
        settings = server.settings
        self._chip_mic.setText(
            tr("key_room_chip_mic_on")
            if settings.get("allow_mic", True)
            else tr("key_room_chip_mic_off"))
        self._chip_join.setText(
            tr("key_room_chip_join_free")
            if settings.get("allow_free_join", True)
            else tr("key_room_chip_join_approval"))
        self._info_addrs.setText("\n".join(
            f"{ip}:{server.port}" for ip in local_ipv4_addresses()))
        self._info_wait.setText(
            tr("key_create_waiting_short", n=server.player_count))
        self._room_panel.setVisible(True)

    def _set_running_ui(self, running):
        self._hint.setVisible(not running)
        self._form_box.setVisible(not running)
        self._create_btn.setVisible(not running)
        self._create_btn.setEnabled(not running)
        self._close_btn.setVisible(running)
        self._close_btn.setEnabled(running)
        self._room_panel.setVisible(running)

    # ==================== 交互 ====================
    @safe_slot
    def _on_create_clicked(self):
        if self._is_running():
            _set_status(self._status, tr("key_room_running"), "warning")
            return
        result = self._validate()
        if result is None:
            return
        name, port, pin = result
        board = (copy.deepcopy(self._board)
                 if isinstance(self._board, dict) else None)
        tags = clean_tags(self._selected_tags)
        settings = {
            key: bool(sw.isChecked())
            for key, sw in self._settings_switches.items()
        }
        server = RoomServer(
            name, port, pin, self,
            host_name=_current_account_name(tr("kill_room_host")),
            board=board, tags=tags, settings=settings)
        ok, detail = server.start()
        if not ok:
            server.deleteLater()
            log.info("创建房间失败：%s", detail)
            _set_status(
                self._status,
                tr("key_err_server_start", detail=detail), "error",
            )
            return
        self._server = server
        server.clients_changed.connect(self._on_clients_changed)
        self._set_running_ui(True)
        _set_status(self._status, tr("key_create_success"), "success")
        self._refresh_room_info()
        self.roomCreated.emit({
            "name": name, "port": port, "pin": pin,
            "tags": tags, "board": board,
        })

    def dissolve_room(self):
        """解散 / 关闭当前创建的房间并恢复创建表单"""
        self._stop_server()
        self._set_running_ui(False)
        _set_status(self._status, tr("key_room_closed"), "muted")

    @safe_slot
    def _on_clients_changed(self, _count):
        self._refresh_room_info()

    @safe_slot
    def _on_close_clicked(self):
        self._stop_server()
        self._set_running_ui(False)
        _set_status(self._status, tr("key_room_closed"), "muted")

    def _stop_server(self):
        server = self._server
        self._server = None
        if server is not None:
            try:
                server.clients_changed.disconnect(self._on_clients_changed)
            except (RuntimeError, TypeError):
                pass
            try:
                server.stop()
            except RuntimeError:
                pass
            server.deleteLater()
        self._room_panel.setVisible(False)

    def leave_cleanup(self):
        # 在 Kill 模块内部切换子页（回到首页 / 去搜索 / 去加入）时保留房间，
        # 方便在同一个应用里创建房间后搜索或加入；只有点「关闭房间」、
        # 离开整个 Kill 页面或退出应用时才真正关闭。
        pass

    def shutdown(self):
        try:
            if self._server is not None:
                self._stop_server()
                self._set_running_ui(False)
                _set_status(self._status, "")
        except RuntimeError:
            pass


# ==================== 搜索房间 ====================
class RoomRow(QFrame):
    """搜索结果里的一条房间：点击整行或“加入”按钮直接加入"""

    clicked = Signal(dict)

    def __init__(self, room, parent=None):
        super().__init__(parent)
        self._room = room
        self._hover = False
        self.setObjectName("keyRoomRow")
        self.setAttribute(Qt.WA_Hover, True)
        self.setCursor(Qt.PointingHandCursor)
        self._apply_style()

        row = QHBoxLayout(self)
        row.setContentsMargins(12, 10, 12, 10)
        row.setSpacing(12)

        # 房间首字图标
        room_name = room.get("name") or tr("key_search_unnamed")
        avatar = QLabel(room_name[:1], self)
        avatar.setFixedSize(38, 38)
        avatar.setAlignment(Qt.AlignCenter)
        avatar.setStyleSheet("""
            QLabel {
                background: #e9eff7;
                color: #3d5a78;
                border-radius: 11px;
                font-size: 16px;
                font-weight: bold;
            }
        """)
        row.addWidget(avatar, 0, Qt.AlignVCenter)

        left = QVBoxLayout()
        left.setSpacing(3)
        name = QLabel(room_name, self)
        name.setStyleSheet(
            "color: #1a1d24; font-size: 14px; font-weight: bold;"
            " background: transparent;"
        )
        meta_parts = [
            tr("key_search_room_meta",
               ip=room.get("ip") or "", port=room.get("port") or 0,
               n=room.get("players") or 0),
        ]
        if room.get("board"):
            meta_parts.append(
                tr("key_create_meta_board", board=room.get("board")))
        meta = QLabel(" · ".join(meta_parts), self)
        meta.setStyleSheet(
            "color: #6a6d74; font-size: 12px; background: transparent;"
        )
        left.addWidget(name)
        left.addWidget(meta)
        row.addLayout(left, 1)

        tags = [str(t) for t in (room.get("tags") or []) if t]
        if tags:
            tags_lbl = QLabel(" · ".join(tags), self)
            tags_lbl.setStyleSheet(
                "color: #2f5fc9; background: #eef3fd; border-radius: 9px;"
                " padding: 3px 9px; font-size: 11px; font-weight: 600;"
            )
            row.addWidget(tags_lbl, 0, Qt.AlignVCenter)

        if not room.get("allow_mic", True):
            mic_off = QLabel(tr("key_search_mic_off"), self)
            mic_off.setStyleSheet(
                "color: #6a6d74; background: #eef0f4;"
                " border-radius: 10px; padding: 4px 10px;"
                " font-size: 11px; font-weight: 600;"
            )
            row.addWidget(mic_off, 0, Qt.AlignVCenter)

        if not room.get("allow_free_join", True):
            appr = QLabel(tr("key_search_need_approval"), self)
            appr.setStyleSheet(
                "color: #9a6510; background: rgba(224, 160, 48, 22);"
                " border: 1px solid rgba(224, 160, 48, 52);"
                " border-radius: 10px; padding: 4px 10px;"
                " font-size: 11px; font-weight: 600;"
            )
            row.addWidget(appr, 0, Qt.AlignVCenter)

        if room.get("has_pin"):
            badge = QLabel(tr("key_search_need_pin"), self)
            badge.setStyleSheet(
                "color: #a16207; background: rgba(224, 160, 48, 26);"
                " border: 1px solid rgba(224, 160, 48, 60);"
                " border-radius: 10px; padding: 4px 10px;"
                " font-size: 11px; font-weight: 600;"
            )
        else:
            badge = QLabel(tr("key_search_no_pin"), self)
            badge.setStyleSheet(
                "color: #237a45; background: rgba(46, 158, 91, 22);"
                " border: 1px solid rgba(46, 158, 91, 52);"
                " border-radius: 10px; padding: 4px 10px;"
                " font-size: 11px; font-weight: 600;"
            )
        row.addWidget(badge, 0, Qt.AlignVCenter)

        self._join_btn = QPushButton(tr("key_search_join_btn"), self)
        self._join_btn.setCursor(Qt.PointingHandCursor)
        self._join_btn.setFixedHeight(30)
        self._join_btn.setMinimumWidth(64)
        self._join_btn.setFocusPolicy(Qt.NoFocus)
        self._join_btn.setStyleSheet(f"""
            QPushButton {{
                background: {theme.ACCENT};
                border: none;
                border-radius: 15px;
                color: #ffffff;
                font-size: 12px;
                font-weight: bold;
                padding: 0 14px;
            }}
            QPushButton:hover {{ background: #4a7fe0; }}
            QPushButton:pressed {{ background: #3a6fd0; }}
        """)
        self._join_btn.clicked.connect(
            lambda _=False, r=room: self.clicked.emit(r))
        row.addWidget(self._join_btn, 0, Qt.AlignVCenter)

    def _apply_style(self):
        if self._hover:
            self.setStyleSheet(theme.LIST_ITEM_HOVER_QSS.replace(
                "#uiListItem", "#keyRoomRow"))
        else:
            self.setStyleSheet(theme.LIST_ITEM_QSS.replace(
                "#uiListItem", "#keyRoomRow"))

    def enterEvent(self, event):
        self._hover = True
        self._apply_style()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self._apply_style()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(
                event.position().toPoint()):
            self.clicked.emit(self._room)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class SearchRoomPage(QWidget):
    joinRoomRequested = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        self._scanner = None
        self._result_rows = []

        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(4, 4, 4, 4)
        v.setSpacing(0)

        base_prefix = default_ipv4_prefix()

        # ---------- 左侧：搜索条件 ----------
        left_card = _make_card(inner)
        left_card.setFixedWidth(330)
        ll = QVBoxLayout(left_card)
        ll.setContentsMargins(18, 16, 18, 16)
        ll.setSpacing(8)

        left_header = QHBoxLayout()
        left_header.setSpacing(8)
        title = QLabel(tr("key_search_title"), left_card)
        title.setStyleSheet(
            "color: #1a1d24; font-size: 20px; font-weight: bold;"
            " background: transparent;"
        )
        left_header.addWidget(_make_accent_dot(ACCENT_SEARCH, 8, left_card))
        left_header.addWidget(title)
        left_header.addStretch(1)
        ll.addLayout(left_header)

        hint = QLabel(tr("key_search_hint"), left_card)
        hint.setWordWrap(True)
        hint.setStyleSheet(
            "color: #6a6d74; font-size: 12px; background: transparent;"
        )
        ll.addWidget(hint)

        self._prefix_edit = _make_edit(
            tr("key_search_prefix_ph"), base_prefix, max_len=15)
        self._prefix_edit.textChanged.connect(self._update_range_label)
        ll.addWidget(_field_box(
            tr("key_search_prefix"), self._prefix_edit, left_card))

        # IPv4 范围：0 ~ 指定值（实际地址前缀由上方前缀决定）
        self._ip_end_edit = _make_edit(
            "255", "255", validator=QIntValidator(0, 255, self), max_len=3)
        self._ip_end_edit.textChanged.connect(self._update_range_label)
        ip_row_host = QWidget(left_card)
        ip_row_host.setStyleSheet("background: transparent;")
        ip_row = QHBoxLayout(ip_row_host)
        ip_row.setContentsMargins(0, 0, 0, 0)
        ip_row.setSpacing(8)
        ip_row.addWidget(_range_start_box("0"), 1)
        ip_row.addWidget(_make_tilde(ip_row_host))
        ip_row.addWidget(self._ip_end_edit, 1)

        ip_field = QWidget(left_card)
        ip_field.setStyleSheet("background: transparent;")
        ip_lay = QVBoxLayout(ip_field)
        ip_lay.setContentsMargins(0, 0, 0, 0)
        ip_lay.setSpacing(5)
        ip_title = QLabel(tr("key_search_ipv4_range"), ip_field)
        ip_title.setStyleSheet(
            "color: #4a4f59; font-size: 12px; font-weight: 600;"
            " background: transparent;"
        )
        ip_lay.addWidget(ip_title)
        ip_lay.addWidget(ip_row_host)
        self._ip_preview = QLabel("", ip_field)
        self._ip_preview.setStyleSheet(
            "color: #8b919b; font-size: 11px; background: transparent;"
        )
        ip_lay.addWidget(self._ip_preview)
        ll.addWidget(ip_field)

        # 端口范围：0 ~ 指定值
        self._port_end_edit = _make_edit(
            "65535", "65535", validator=QIntValidator(0, 65535, self),
            max_len=5,
        )
        port_row_host = QWidget(left_card)
        port_row_host.setStyleSheet("background: transparent;")
        port_row = QHBoxLayout(port_row_host)
        port_row.setContentsMargins(0, 0, 0, 0)
        port_row.setSpacing(8)
        port_row.addWidget(_range_start_box("0"), 1)
        port_row.addWidget(_make_tilde(port_row_host))
        port_row.addWidget(self._port_end_edit, 1)
        ll.addWidget(_field_box(
            tr("key_search_port_range"), port_row_host, left_card))

        self._status = QLabel("", left_card)
        self._status.setWordWrap(True)
        self._status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        ll.addWidget(self._status)

        self._search_btn = QPushButton(tr("key_btn_search"), left_card)
        self._search_btn.setCursor(Qt.PointingHandCursor)
        self._search_btn.setFixedHeight(40)
        self._search_btn.setStyleSheet(BTN_PRIMARY_QSS)
        self._search_btn.clicked.connect(self._on_search_clicked)
        ll.addWidget(self._search_btn)
        ll.addStretch(1)

        # ---------- 右侧：搜索结果 ----------
        right_card = _make_card(inner)
        rl = QVBoxLayout(right_card)
        rl.setContentsMargins(18, 16, 18, 16)
        rl.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(8)
        res_title = QLabel(tr("key_search_results_title"), right_card)
        res_title.setStyleSheet(
            "color: #1a1d24; font-size: 16px; font-weight: bold;"
            " background: transparent;"
        )
        self._count_label = QLabel("", right_card)
        self._count_label.setStyleSheet(
            "color: #3a4d61; background: #eaf0f6; border-radius: 9px;"
            " padding: 2px 8px; font-size: 11px; font-weight: 600;"
        )
        self._count_label.setVisible(False)
        header.addWidget(res_title)
        header.addWidget(self._count_label)
        header.addStretch(1)
        self._direct_hint = QLabel(tr("key_search_direct_hint"), right_card)
        self._direct_hint.setStyleSheet(
            f"color: {theme.SUBTLE}; font-size: 11px;"
            " background: transparent;"
        )
        self._direct_hint.setVisible(False)
        header.addWidget(self._direct_hint)
        rl.addLayout(header)

        results_scroll = QScrollArea(right_card)
        results_scroll.setWidgetResizable(True)
        results_scroll.setFrameShape(QFrame.NoFrame)
        results_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        results_scroll.setStyleSheet(SCROLL_STYLE + """
            QScrollArea { background: transparent; border: none; }
            QScrollArea > QWidget > QWidget { background: transparent; }
        """)
        results_scroll.viewport().setStyleSheet("background: transparent;")

        results_host = QWidget()
        results_host.setStyleSheet("background: transparent;")
        rh = QVBoxLayout(results_host)
        rh.setContentsMargins(0, 0, 4, 0)
        rh.setSpacing(8)

        self._empty_label = QLabel(tr("key_search_empty"), results_host)
        self._empty_label.setAlignment(Qt.AlignCenter)
        self._empty_label.setWordWrap(True)
        self._empty_label.setStyleSheet(
            "color: #909098; font-size: 13px; background: transparent;"
            " padding: 16px 8px;"
        )
        rh.addWidget(self._empty_label)

        self._rows_host = QWidget(results_host)
        self._rows_host.setStyleSheet("background: transparent;")
        self._rows_lay = QVBoxLayout(self._rows_host)
        self._rows_lay.setContentsMargins(0, 0, 0, 0)
        self._rows_lay.setSpacing(8)
        self._rows_lay.addStretch(1)
        self._rows_host.setVisible(False)
        rh.addWidget(self._rows_host)
        rh.addStretch(1)

        results_scroll.setWidget(results_host)
        rl.addWidget(results_scroll, 1)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(16)
        cards_row.addWidget(left_card, 0)
        cards_row.addWidget(right_card, 1)
        v.addLayout(cards_row, 1)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(_wrap_scroll(inner))

        self._update_range_label(base_prefix)
        _set_status(self._status, tr("key_search_idle"), "muted")

    # ==================== 表单辅助 ====================
    def _update_range_label(self, _text=None):
        prefix = self._prefix_edit.text().strip().strip(".") or "?"
        end = self._ip_end_edit.text().strip() or "0"
        self._ip_preview.setText(
            tr("key_search_ipv4_preview",
               start=f"{prefix}.0", end=f"{prefix}.{end}")
        )

    def _set_searching_ui(self, searching):
        self._search_btn.setEnabled(not searching)
        self._search_btn.setText(
            tr("key_btn_searching") if searching else tr("key_btn_search"))

    def _clear_results(self):
        for row in self._result_rows:
            self._rows_lay.removeWidget(row)
            row.deleteLater()
        self._result_rows = []
        self._rows_host.setVisible(False)
        self._count_label.setText("")
        self._count_label.setVisible(False)
        self._direct_hint.setVisible(False)

    def _validate(self):
        for edit in (self._prefix_edit, self._ip_end_edit,
                     self._port_end_edit):
            _set_edit_error(edit, False)

        raw_prefix = self._prefix_edit.text().strip().strip(".")
        parts = raw_prefix.split(".")
        if len(parts) != 3:
            _set_edit_error(self._prefix_edit, True)
            _set_status(self._status, tr("key_err_prefix_invalid"), "error")
            self._prefix_edit.setFocus()
            return None
        try:
            nums = [int(p) for p in parts]
            if any(n < 0 or n > 255 for n in nums):
                raise ValueError
            if any(not p.isdigit() for p in parts):
                raise ValueError
        except ValueError:
            _set_edit_error(self._prefix_edit, True)
            _set_status(self._status, tr("key_err_prefix_invalid"), "error")
            self._prefix_edit.setFocus()
            return None
        prefix = ".".join(str(n) for n in nums)

        try:
            ip_end = int(self._ip_end_edit.text().strip())
            if not (0 <= ip_end <= 255):
                raise ValueError
        except ValueError:
            _set_edit_error(self._ip_end_edit, True)
            _set_status(
                self._status, tr("key_err_range_invalid", max=255), "error")
            self._ip_end_edit.setFocus()
            return None

        try:
            port_end = int(self._port_end_edit.text().strip())
            if not (0 <= port_end <= 65535):
                raise ValueError
        except ValueError:
            _set_edit_error(self._port_end_edit, True)
            _set_status(
                self._status, tr("key_err_range_invalid", max=65535), "error")
            self._port_end_edit.setFocus()
            return None

        return prefix, ip_end, port_end

    # ==================== 搜索 ====================
    @safe_slot
    def _on_search_clicked(self):
        self._stop_scanner()
        result = self._validate()
        if result is None:
            return
        prefix, ip_end, port_end = result

        self._clear_results()
        self._empty_label.setText(tr("key_search_scanning"))
        self._empty_label.setVisible(True)
        self._set_searching_ui(True)
        _set_status(self._status, tr("key_search_scanning"), "muted")

        scanner = RoomScanner(prefix, ip_end, port_end, parent=self)
        self._scanner = scanner
        scanner.scanFinished.connect(self._on_scan_finished)
        scanner.finished.connect(
            lambda s=scanner: self._on_scanner_thread_done(s))
        scanner.start()

    @safe_slot
    def _on_scan_finished(self, results):
        # 已取消 / 已离开搜索页时忽略旧任务排队送达的结果
        if self._scanner is None or self.sender() is not self._scanner:
            return
        self._scanner = None
        self._set_searching_ui(False)
        self._clear_results()
        if not results:
            self._empty_label.setText(tr("key_search_none"))
            self._empty_label.setVisible(True)
            _set_status(self._status, tr("key_search_none"), "muted")
            return

        self._empty_label.setVisible(False)
        for room in results:
            row = RoomRow(room, self._rows_host)
            row.clicked.connect(self._on_room_clicked)
            self._rows_lay.insertWidget(
                self._rows_lay.count() - 1, row)
            self._result_rows.append(row)
        self._rows_host.setVisible(True)
        self._count_label.setText(
            tr("key_search_count", n=len(results)))
        self._count_label.setVisible(True)
        self._direct_hint.setVisible(True)
        _set_status(
            self._status, tr("key_search_found", n=len(results)), "success")

    def _on_room_clicked(self, room):
        """点击搜索结果：交给 KillPage 处理直接加入 / 填 PIN"""
        if isinstance(room, dict):
            self.joinRoomRequested.emit(room)

    def _on_scanner_thread_done(self, scanner):
        try:
            scanner.deleteLater()
        except RuntimeError:
            pass
        if self._scanner is scanner:
            self._scanner = None
            self._set_searching_ui(False)

    def _stop_scanner(self):
        scanner = self._scanner
        self._scanner = None
        if scanner is not None:
            scanner.cancel()
            if scanner.isRunning():
                scanner.wait(3000)

    # ==================== 清理 ====================
    def leave_cleanup(self):
        self._stop_scanner()
        self._set_searching_ui(False)
        self._clear_results()
        self._empty_label.setText(tr("key_search_empty"))
        self._empty_label.setVisible(True)
        _set_status(self._status, tr("key_search_idle"), "muted")

    def shutdown(self):
        try:
            self._stop_scanner()
        except RuntimeError:
            pass


# ==================== KillPage ====================
class KillPage(QWidget):
    """右侧 Kill 模块页面：首页 + 加入 / 创建 / 搜索三个子页"""

    back_requested = Signal()

    VIEW_HOME = 0
    VIEW_JOIN = 1
    VIEW_CREATE = 2
    VIEW_SEARCH = 3

    def __init__(self, font_family, parent=None):
        super().__init__(parent)
        self._font_family = font_family
        self.setStyleSheet("background: transparent;")

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._top_spacer = QWidget(self)
        self._top_spacer.setStyleSheet("background: transparent;")
        root.addWidget(self._top_spacer)

        content_wrap = QWidget(self)
        self._content_wrap = content_wrap
        content_wrap.setStyleSheet("background: transparent;")
        wrap_lay = QVBoxLayout(content_wrap)
        wrap_lay.setContentsMargins(24, 10, 24, 24)
        wrap_lay.setSpacing(10)

        # 顶部一行：左侧「开始联机」标题与右侧返回按钮同一水平线
        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        self._home_title = QLabel(tr("key_home_title"), content_wrap)
        self._home_title.setFixedHeight(34)
        self._home_title.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self._home_title.setStyleSheet(
            "color: #1a1d24; font-size: 22px; font-weight: bold;"
            " background: transparent;"
        )
        top_row.addWidget(self._home_title)
        top_row.addStretch(1)
        self._account_label = QLabel("", content_wrap)
        self._account_label.setStyleSheet(theme.HINT_QSS)
        top_row.addWidget(self._account_label)
        top_row.addSpacing(6)
        self._back_btn = QPushButton(tr("key_back_home"), content_wrap)
        self._back_btn.setCursor(Qt.PointingHandCursor)
        self._back_btn.setFixedHeight(34)
        self._back_btn.setMinimumWidth(88)
        self._back_btn.setStyleSheet(BTN_SECONDARY_QSS)
        self._back_btn.clicked.connect(self._on_back_clicked)
        top_row.addWidget(self._back_btn)
        wrap_lay.addLayout(top_row)

        self.stack = QStackedWidget(content_wrap)
        self.stack.setStyleSheet("background: transparent;")
        wrap_lay.addWidget(self.stack, 1)

        self.home_page = KillHomePage(self.stack)
        self.join_page = JoinRoomPage(self.stack)
        self.create_page = CreateRoomPage(self.stack)
        self.search_page = SearchRoomPage(self.stack)
        self.stack.addWidget(self.home_page)
        self.stack.addWidget(self.join_page)
        self.stack.addWidget(self.create_page)
        self.stack.addWidget(self.search_page)

        self.home_page.joinRequested.connect(
            lambda: self.show_view(self.VIEW_JOIN))
        self.home_page.createRequested.connect(
            lambda: self.show_view(self.VIEW_CREATE))
        self.home_page.searchRequested.connect(
            lambda: self.show_view(self.VIEW_SEARCH))
        self.search_page.joinRoomRequested.connect(self._on_search_join)
        self.create_page.roomCreated.connect(self._on_room_created)
        self.join_page.roomJoined.connect(self._on_player_joined)
        self.join_page.roomLost.connect(self._on_player_room_lost)

        self._room_view = None
        self._room_is_host = False
        self._toast = None
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._hide_toast)

        root.addWidget(content_wrap, 1)
        self._update_back_hint()
        self.refresh_account()

    def refresh_account(self):
        """刷新顶部显示的当前登录账号（登录 / 切换 / 退出后调用）"""
        name = _current_account_name("")
        if name:
            self._account_label.setText(tr("kill_account_label", name=name))
        else:
            self._account_label.setText(tr("kill_account_none"))

    # ==================== 视图切换 ====================
    def show_view(self, index):
        current = self.stack.currentIndex()
        if current != index:
            if current == self.VIEW_JOIN:
                self.join_page.leave_cleanup()
            elif current == self.VIEW_CREATE:
                self.create_page.leave_cleanup()
            elif current == self.VIEW_SEARCH:
                self.search_page.leave_cleanup()
        self.stack.setCurrentIndex(index)
        self._update_back_hint()

    def _on_back_clicked(self):
        if self.stack.currentIndex() == self.VIEW_HOME:
            self.back_requested.emit()
        else:
            self.show_view(self.VIEW_HOME)

    def _update_back_hint(self):
        on_home = self.stack.currentIndex() == self.VIEW_HOME
        self._home_title.setVisible(on_home)
        self._back_btn.setToolTip(
            tr("key_back_main_tip") if on_home else tr("key_back_home_tip"))

    @safe_slot
    def _on_search_join(self, room):
        """搜索结果直接加入：无 PIN 直接连接，有 PIN 进加入页补填"""
        if not isinstance(room, dict):
            return
        ip = str(room.get("ip") or "").strip()
        try:
            port = int(room.get("port") or 0)
        except (TypeError, ValueError):
            port = 0
        if not ip or not (1 <= port <= 65535):
            return

        self.show_view(self.VIEW_JOIN)
        if room.get("has_pin"):
            self.join_page.prefill_room(ip, port)
            _set_status(self.join_page._status,
                        tr("key_search_join_need_pin"), "muted")
        else:
            self.join_page.join_direct(ip, port)

    def current_view(self):
        return self.stack.currentIndex()

    # ==================== 房间视图 ====================
    def _on_room_created(self, info):
        info = info or {}
        name = str(info.get("name") or "")
        self._show_room_view(
            name, is_host=True,
            port=int(info.get("port") or 0),
            pin=str(info.get("pin") or ""),
            server=self.create_page._server,
        )

    def _on_player_joined(self, room):
        room = room or {}
        name = str(room.get("name") or "")
        try:
            port = int(room.get("port") or 0)
        except (TypeError, ValueError):
            port = 0
        self._show_room_view(
            name, is_host=False, port=port,
            client=self.join_page._client,
        )

    def _show_room_view(self, room_name, is_host, port=0, pin="",
                        server=None, client=None):
        self._dispose_room_view()
        view = KillRoomView(
            self._font_family, room_name, is_host=is_host, parent=self,
            port=port, pin=pin, server=server, client=client)
        view.menuActionRequested.connect(self._on_room_menu_action)
        view.leaveRequested.connect(self._on_leave_room)
        view.toastRequested.connect(self._show_toast)
        view.kickedFromRoom.connect(self._on_room_kicked)
        view.setGeometry(self.rect())
        view.show()
        view.raise_()
        self._room_view = view
        self._room_is_host = bool(is_host)
        self._content_wrap.hide()

    def _dispose_room_view(self):
        view = self._room_view
        self._room_view = None
        if view is not None:
            try:
                view.stop()
                view.hide()
                view.deleteLater()
            except RuntimeError:
                pass

    def _close_room_view(self):
        self._dispose_room_view()
        self._content_wrap.show()
        self.show_view(self.VIEW_HOME)

    @safe_slot
    def _on_room_menu_action(self, action):
        if action in ("start", "manage", "vote", "board"):
            if self._room_view is None:
                self._show_toast(tr("kill_menu_no_room"))
                return
            if action == "start":
                self._room_view.start_game()
            elif action == "manage":
                self._room_view.open_manage_dialog()
            elif action == "vote":
                self._room_view.open_vote_dialog()
            else:
                self._room_view.open_board_dialog()
            return
        if action != "dissolve":
            return
        if self._room_view is not None and self._room_is_host:
            ok = ConfirmDialog.ask(
                self,
                tr("kill_dissolve_title"),
                tr("kill_dissolve_msg", name=self._room_view._room_name),
                confirm_text=tr("kill_dissolve_confirm"),
            )
            if not ok:
                return
            self._room_view.finalize_log()
            self.create_page.dissolve_room()
            self._close_room_view()
            return
        if self.create_page._is_running():
            self.create_page.dissolve_room()
            self._show_toast(tr("kill_dissolved"))
            return
        self._show_toast(tr("kill_menu_no_room"))

    @safe_slot
    def _on_leave_room(self):
        ok = ConfirmDialog.ask(
            self,
            tr("kill_room_exit_title"),
            tr("kill_room_exit_msg"),
            confirm_text=tr("kill_room_exit_confirm"),
        )
        if not ok:
            return
        if self._room_view is not None:
            self._room_view.finalize_log()
        self.join_page.leave_cleanup()
        self._close_room_view()

    @safe_slot
    def _on_player_room_lost(self):
        if self._room_view is None or self._room_is_host:
            return
        saved = False
        try:
            saved = self._room_view.finalize_log()
        except RuntimeError:
            pass
        self._dispose_room_view()
        self.join_page.leave_cleanup()
        self._content_wrap.show()
        self.show_view(self.VIEW_HOME)
        if not saved:
            self._show_toast(tr("kill_room_lost"))

    @safe_slot
    def _on_room_kicked(self, _reason=""):
        if self._room_view is None or self._room_is_host:
            return
        saved = False
        try:
            saved = self._room_view.finalize_log()
        except RuntimeError:
            pass
        self._dispose_room_view()
        self.join_page.leave_cleanup()
        self._content_wrap.show()
        self.show_view(self.VIEW_HOME)
        if not saved:
            self._show_toast(tr("kill_room_kicked_msg"))

    # ==================== 提示条 ====================
    def _show_toast(self, text):
        if not text:
            return
        if self._toast is None:
            self._toast = QLabel(self)
            self._toast.setAlignment(Qt.AlignCenter)
            self._toast.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            self._toast.setStyleSheet(f"""
                QLabel {{
                    background: rgba(15, 18, 24, 210);
                    color: #ffffff;
                    border-radius: 14px;
                    padding: 7px 18px;
                    font-size: 13px;
                }}
            """)
        self._toast.setText(text)
        self._toast.adjustSize()
        x = (self.width() - self._toast.width()) // 2
        y = max(PANEL_HEADER_HEIGHT + 14, 96)
        self._toast.move(max(8, x), y)
        self._toast.show()
        self._toast.raise_()
        self._toast_timer.start(2000)

    def _hide_toast(self):
        if self._toast is not None:
            try:
                self._toast.hide()
            except RuntimeError:
                self._toast = None

    # ==================== 清理 ====================
    def shutdown(self):
        """离开 Kill 页面 / 应用退出时断开连接、关闭房间、停止搜索"""
        if self._room_view is not None:
            try:
                self._room_view.finalize_log()
            except RuntimeError:
                pass
            self._dispose_room_view()
            self._content_wrap.show()
        for page in (self.join_page, self.search_page):
            try:
                page.leave_cleanup()
            except RuntimeError:
                pass
        try:
            self.create_page.shutdown()
        except RuntimeError:
            pass
        self.stack.setCurrentIndex(self.VIEW_HOME)
        self._update_back_hint()
        log.info("Kill 页面已清理联机资源")

    # ==================== 背景 ====================
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = self.height()
        white_top = min(PANEL_HEADER_HEIGHT, h)
        p.fillRect(
            self.rect().adjusted(0, white_top, 0, 0),
            QColor(theme.CANVAS),
        )
        p.end()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._top_spacer.setFixedHeight(
            min(PANEL_HEADER_HEIGHT, self.height()))
        if self._room_view is not None:
            try:
                self._room_view.setGeometry(self.rect())
            except RuntimeError:
                self._room_view = None
        if self._toast is not None:
            x = (self.width() - self._toast.width()) // 2
            self._toast.move(max(8, x), max(PANEL_HEADER_HEIGHT + 14, 96))
