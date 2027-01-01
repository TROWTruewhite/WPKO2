# -*- coding: utf-8 -*-
"""主窗口：WindowBackground + Stage + MainWindow"""

import copy
import os
import sys
import time

from PySide6.QtCore import (
    Qt, Signal, QRect, QProcess, QTimer,
    QPropertyAnimation, QEasingCurve,
    QParallelAnimationGroup, QSequentialAnimationGroup,
)
from PySide6.QtGui import (
    QColor, QPainter, QPen, QLinearGradient, QFont, QCloseEvent,
    QShortcut, QKeySequence,
)
from PySide6.QtWidgets import (
    QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QDialog,
    QStackedWidget, QApplication, QFrame,
)

from common.logger import get_logger, safe_slot
from .constants import (
    TOPBAR_HEIGHT, FOOTER_HEIGHT, BUTTON_MARGIN, PANEL_SIDE_MARGIN,
    PANEL_BOTTOM_MARGIN, AMP_SIZE, GAP_AROUND_AMP, FONT_CANDIDATES,
    DEFAULT_CHARACTERS, DEFAULT_BOARDS, pick_font,
)
from .storage import load_config, save_config, load_data, save_data
from common.i18n import tr, set_language, get_language
from .widgets import (
    TopBar, SidePanel, Footer, MessageDialog,
    SettingsPopup, AboutDialog, ConfirmDialog,
)
from .pages import KitsPage
from .pages.kill_page import KillPage
from .widgets.account_dialogs import (
    AccountMenuDialog, AccountSwitchDialog, AccountSwitchPasswordDialog,
    EmailLoginDialog, EmailRegisterDialog, OfflineLoginDialog,
)
from account import session as account_session
from account.errors import AccountError
from account.providers import get_provider

log = get_logger(__name__)

# ==================== 窗口背景 ====================
class WindowBackground(QWidget):
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        grad = QLinearGradient(0, 0, 0, self.height())
        grad.setColorAt(0.0, QColor("#1b202b"))
        grad.setColorAt(1.0, QColor("#12151c"))
        p.fillRect(self.rect(), grad)
        p.end()


# ==================== 缩放手柄 ====================
class ResizeGrip(QWidget):
    """无边框窗口右下角的拖拽缩放手柄（自绘三条斜线）"""

    def __init__(self, target, parent=None):
        super().__init__(parent)
        self._target = target
        self._start_global = None
        self._start_geom = None
        self.setFixedSize(18, 18)
        self.setCursor(Qt.SizeFDiagCursor)
        self.setToolTip(tr("window_resize_hint"))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor(255, 255, 255, 95), 1.6)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        w, h = self.width(), self.height()
        for off in (5, 9, 13):
            p.drawLine(w - off, h - 5, w - 5, h - off)
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._start_global = event.globalPosition().toPoint()
            self._start_geom = self._target.geometry()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._start_global is not None and (event.buttons() & Qt.LeftButton):
            delta = event.globalPosition().toPoint() - self._start_global
            g = QRect(self._start_geom)
            g.setRight(g.right() + delta.x())
            g.setBottom(g.bottom() + delta.y())
            g.setWidth(max(g.width(), self._target.minimumWidth()))
            g.setHeight(max(g.height(), self._target.minimumHeight()))
            self._target.setGeometry(g)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._start_global = None
        self._start_geom = None
        event.accept()


# ==================== 主舞台 ====================
class Stage(QWidget):
    def __init__(self, left: SidePanel, right: SidePanel,
                 font_family: str, parent=None):
        super().__init__(parent)
        self._left = left
        self._right = right
        self._font_family = font_family
        left.setParent(self)
        right.setParent(self)

        self._amp = QLabel("&", self)
        self._amp.setAlignment(Qt.AlignCenter)
        self._amp.setStyleSheet("background: transparent; color: #f7e8c9;")
        f = QFont(font_family)
        f.setPixelSize(26)
        f.setWeight(QFont.Bold)
        self._amp.setFont(f)
        self._amp.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._amp.setFixedSize(AMP_SIZE, AMP_SIZE)

        self._amp_opacity = 1.0

        self._animating = False
        self._expanded = False
        self._expanded_side = None   # "left"（Kits）/ "right"（Kill）
        self._seq = None
        self._kits_page = None
        self._kill_page = None
        self._init_characters = None
        self._init_boards = None
        self._init_logs = None
        self._topbar = None
        self._footer = None

        left.clicked.connect(self._on_left_clicked)
        right.clicked.connect(self._on_right_clicked)

    def set_initial_data(self, characters, boards, logs=None):
        self._init_characters = characters
        self._init_boards = boards
        self._init_logs = logs or []

    def set_chrome(self, topbar, footer):
        self._topbar = topbar
        self._footer = footer
        if footer is not None:
            if footer.parent() is not self:
                footer.setParent(self)
            footer.show()
            self._place_footer()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._animating:
            return
        if self._expanded:
            if self._expanded_side == "right":
                self._layout_expanded_right()
            else:
                self._layout_expanded_left()
        else:
            self._layout_normal()
        self._place_footer()

    def _layout_bounds(self):
        """面板从顶栏下方开始，底部留出 PANEL_BOTTOM_MARGIN 的空隙"""
        return (self.width(), 0,
                max(200, self.height() - PANEL_BOTTOM_MARGIN))

    def _place_footer(self):
        """底栏作为覆盖层贴在 Stage 底部，不占用面板空间"""
        if self._footer is None:
            return
        self._footer.setGeometry(
            0, self.height() - FOOTER_HEIGHT,
            self.width(), FOOTER_HEIGHT,
        )
        if self._footer.isVisible():
            self._footer.raise_()

    def _layout_normal(self):
        w, top, avail_h = self._layout_bounds()
        side_w = (w - PANEL_SIDE_MARGIN * 2 - AMP_SIZE
                  - GAP_AROUND_AMP * 2) / 2

        self._left.setGeometry(
            PANEL_SIDE_MARGIN, int(top), int(side_w), int(avail_h)
        )
        self._amp.setGeometry(
            int(PANEL_SIDE_MARGIN + side_w + GAP_AROUND_AMP),
            int(top + (avail_h - AMP_SIZE) / 2),
            AMP_SIZE, AMP_SIZE,
        )
        self._right.setGeometry(
            int(PANEL_SIDE_MARGIN + side_w + GAP_AROUND_AMP * 2 + AMP_SIZE),
            int(top), int(side_w), int(avail_h),
        )

    def _layout_expanded_left(self):
        w, top, avail_h = self._layout_bounds()
        final_right_w = 80
        right_seam = PANEL_SIDE_MARGIN   # 与左侧页面外边距保持一致
        gap = 20
        end_right_x = w - right_seam - final_right_w
        end_left_w = end_right_x - gap - PANEL_SIDE_MARGIN

        self._left.setGeometry(
            PANEL_SIDE_MARGIN, int(top), int(end_left_w), int(avail_h)
        )
        self._right.setGeometry(
            int(end_right_x), int(top), final_right_w, int(avail_h)
        )
        if self._kits_page is not None:
            self._kits_page.setGeometry(self._left.geometry())

    def _layout_expanded_right(self):
        """右侧 Kill 页面展开时的布局（与 Kits 镜像）"""
        w, top, avail_h = self._layout_bounds()
        final_left_w = 80
        left_seam = PANEL_SIDE_MARGIN   # 与右侧页面外边距保持一致
        gap = 20
        start_x = left_seam + final_left_w + gap
        right_w = w - PANEL_SIDE_MARGIN - start_x

        self._left.setGeometry(
            left_seam, int(top), final_left_w, int(avail_h)
        )
        self._right.setGeometry(
            int(start_x), int(top), int(right_w), int(avail_h)
        )
        if self._kill_page is not None:
            self._kill_page.setGeometry(self._right.geometry())

    @safe_slot
    def _on_left_clicked(self):
        if self._animating:
            return
        if self._expanded:
            if self._expanded_side == "left":
                self._on_kits_back()
            else:
                self.play_switch("left")
            return
        self.play_expand()

    def _login_guard(self):
        """进入联机前向主窗口询问登录状态（主窗口负责弹出登录界面）"""
        window = self.window()
        guard = getattr(window, "_ensure_online_login", None)
        if callable(guard):
            return bool(guard())
        return True

    @safe_slot
    def _on_right_clicked(self):
        if self._animating:
            return
        if self._expanded:
            if self._expanded_side == "right":
                self._on_kill_back()
                return
            if not self._login_guard():
                return
            self.play_switch("right")
            return
        if not self._login_guard():
            return
        self.play_expand_right()

    def play_expand(self):
        log.debug("Stage 展开动画开始")
        if self._footer is not None:
            self._footer.set_content_visible(False)

        self._animating = True
        self._expanded_side = "left"
        self._left.freeze_font_size()
        self._right.freeze_font_size()

        w, top, avail_h = self._layout_bounds()

        final_right_w = 80
        right_seam = PANEL_SIDE_MARGIN
        gap = 20

        start_left = self._left.geometry()
        start_right = self._right.geometry()

        end_right_x = w - right_seam - final_right_w
        end_left_w = end_right_x - gap - PANEL_SIDE_MARGIN
        end_left = QRect(PANEL_SIDE_MARGIN, int(top),
                         int(end_left_w), int(avail_h))
        end_right = QRect(int(end_right_x), int(top),
                          final_right_w, int(avail_h))

        p1 = QParallelAnimationGroup(self)

        a_fill = QPropertyAnimation(self._left, b"fill")
        a_fill.setStartValue(0.0)
        a_fill.setEndValue(1.0)
        a_fill.setDuration(1100)
        a_fill.setEasingCurve(QEasingCurve.InOutCubic)
        p1.addAnimation(a_fill)

        a_text = QPropertyAnimation(self._left, b"textProgress")
        a_text.setStartValue(0.0)
        a_text.setEndValue(1.0)
        a_text.setDuration(1100)
        a_text.setEasingCurve(QEasingCurve.InOutCubic)
        p1.addAnimation(a_text)

        a_align = QPropertyAnimation(self._left, b"leftAlign")
        a_align.setStartValue(0.0)
        a_align.setEndValue(1.0)
        a_align.setDuration(1100)
        a_align.setEasingCurve(QEasingCurve.InOutCubic)
        p1.addAnimation(a_align)

        p2 = QParallelAnimationGroup(self)

        a_geom_l = QPropertyAnimation(self._left, b"geometry")
        a_geom_l.setStartValue(start_left)
        a_geom_l.setEndValue(end_left)
        a_geom_l.setDuration(800)
        a_geom_l.setEasingCurve(QEasingCurve.InOutCubic)
        p2.addAnimation(a_geom_l)

        a_geom_r = QPropertyAnimation(self._right, b"geometry")
        a_geom_r.setStartValue(start_right)
        a_geom_r.setEndValue(end_right)
        a_geom_r.setDuration(800)
        a_geom_r.setEasingCurve(QEasingCurve.InOutCubic)
        p2.addAnimation(a_geom_r)

        a_swap = QPropertyAnimation(self._right, b"swapProgress")
        a_swap.setStartValue(0.0)
        a_swap.setEndValue(1.0)
        a_swap.setDuration(800)
        a_swap.setEasingCurve(QEasingCurve.InOutCubic)
        p2.addAnimation(a_swap)

        a_amp = QPropertyAnimation(self, b"ampOpacity")
        a_amp.setStartValue(1.0)
        a_amp.setEndValue(0.0)
        a_amp.setDuration(500)
        p2.addAnimation(a_amp)

        self._seq = QSequentialAnimationGroup(self)
        self._seq.addAnimation(p1)
        self._seq.addAnimation(p2)
        self._seq.finished.connect(self._on_anim_done)
        self._seq.start()

    def play_expand_right(self):
        """右侧 Kill 面板展开（与 Kits 镜像：左面板收成窄条）"""
        log.debug("Stage 展开 Kill 动画开始")
        if self._footer is not None:
            self._footer.set_content_visible(False)

        self._animating = True
        self._expanded_side = "right"
        self._left.freeze_font_size()
        self._right.freeze_font_size()

        w, top, avail_h = self._layout_bounds()

        final_left_w = 80
        left_seam = PANEL_SIDE_MARGIN
        gap = 20
        start_x = left_seam + final_left_w + gap
        right_w = w - PANEL_SIDE_MARGIN - start_x

        start_left = self._left.geometry()
        start_right = self._right.geometry()

        end_left = QRect(left_seam, int(top),
                         final_left_w, int(avail_h))
        end_right = QRect(int(start_x), int(top),
                          int(right_w), int(avail_h))

        p1 = QParallelAnimationGroup(self)

        a_fill = QPropertyAnimation(self._right, b"fill")
        a_fill.setStartValue(0.0)
        a_fill.setEndValue(1.0)
        a_fill.setDuration(1100)
        a_fill.setEasingCurve(QEasingCurve.InOutCubic)
        p1.addAnimation(a_fill)

        a_text = QPropertyAnimation(self._right, b"textProgress")
        a_text.setStartValue(0.0)
        a_text.setEndValue(1.0)
        a_text.setDuration(1100)
        a_text.setEasingCurve(QEasingCurve.InOutCubic)
        p1.addAnimation(a_text)

        a_align = QPropertyAnimation(self._right, b"leftAlign")
        a_align.setStartValue(0.0)
        a_align.setEndValue(1.0)
        a_align.setDuration(1100)
        a_align.setEasingCurve(QEasingCurve.InOutCubic)
        p1.addAnimation(a_align)

        p2 = QParallelAnimationGroup(self)

        a_geom_l = QPropertyAnimation(self._left, b"geometry")
        a_geom_l.setStartValue(start_left)
        a_geom_l.setEndValue(end_left)
        a_geom_l.setDuration(800)
        a_geom_l.setEasingCurve(QEasingCurve.InOutCubic)
        p2.addAnimation(a_geom_l)

        a_geom_r = QPropertyAnimation(self._right, b"geometry")
        a_geom_r.setStartValue(start_right)
        a_geom_r.setEndValue(end_right)
        a_geom_r.setDuration(800)
        a_geom_r.setEasingCurve(QEasingCurve.InOutCubic)
        p2.addAnimation(a_geom_r)

        a_swap = QPropertyAnimation(self._left, b"swapProgress")
        a_swap.setStartValue(0.0)
        a_swap.setEndValue(1.0)
        a_swap.setDuration(800)
        a_swap.setEasingCurve(QEasingCurve.InOutCubic)
        p2.addAnimation(a_swap)

        a_amp = QPropertyAnimation(self, b"ampOpacity")
        a_amp.setStartValue(1.0)
        a_amp.setEndValue(0.0)
        a_amp.setDuration(500)
        p2.addAnimation(a_amp)

        self._seq = QSequentialAnimationGroup(self)
        self._seq.addAnimation(p1)
        self._seq.addAnimation(p2)
        self._seq.finished.connect(self._on_anim_done)
        self._seq.start()

    def play_switch(self, target):
        """在 Kits 与 Kill 两个已展开页面之间直接切换动画

        不经过主界面：一侧的大页面收成窄条，另一侧的窄条展开成大页面，
        同时白底 / 标题 / 窄条文字交叉过渡。
        """
        if (self._animating or not self._expanded
                or target == self._expanded_side):
            return
        source = self._expanded_side
        log.debug("Stage 切换 %s → %s 动画开始", source, target)

        # 来源页先隐藏，由背后 SidePanel 的当前绘制状态接手过渡
        if target == "right":
            if self._kits_page is not None:
                self._kits_page.hide()
            if self._kill_page is not None:
                self._kill_page.shutdown()
                self._kill_page.hide()
        else:
            if self._kill_page is not None:
                self._kill_page.shutdown()
                self._kill_page.hide()
            if self._kits_page is not None:
                self._kits_page.hide()

        self._animating = True
        self._expanded_side = target
        self._left.freeze_font_size()
        self._right.freeze_font_size()

        w, top, avail_h = self._layout_bounds()

        # 左侧 Kits 展开 / 右侧 Kill 展开时的目标几何（两侧外边距一致）
        final_right_w, right_seam, gap = 80, PANEL_SIDE_MARGIN, 20
        end_right_x = w - right_seam - final_right_w
        exp_left = QRect(
            PANEL_SIDE_MARGIN, int(top),
            int(end_right_x - gap - PANEL_SIDE_MARGIN), int(avail_h))
        narrow_right = QRect(
            int(end_right_x), int(top), final_right_w, int(avail_h))

        final_left_w, left_seam = 80, PANEL_SIDE_MARGIN
        start_x = left_seam + final_left_w + gap
        narrow_left = QRect(
            left_seam, int(top), final_left_w, int(avail_h))
        exp_right = QRect(
            int(start_x), int(top),
            int(w - PANEL_SIDE_MARGIN - start_x), int(avail_h))

        if target == "right":
            end_left, end_right = narrow_left, exp_right
            left_target = (0.0, 0.0, 0.0, 1.0)    # fill/text/align/swap
            right_target = (1.0, 1.0, 1.0, 0.0)
        else:
            end_left, end_right = exp_left, narrow_right
            left_target = (1.0, 1.0, 1.0, 0.0)
            right_target = (0.0, 0.0, 0.0, 1.0)

        duration = 1100
        group = QParallelAnimationGroup(self)

        for panel, end in ((self._left, end_left),
                           (self._right, end_right)):
            a = QPropertyAnimation(panel, b"geometry")
            a.setStartValue(panel.geometry())
            a.setEndValue(end)
            a.setDuration(duration)
            a.setEasingCurve(QEasingCurve.InOutCubic)
            group.addAnimation(a)

        for panel, target_vals in ((self._left, left_target),
                                   (self._right, right_target)):
            specs = (
                (b"fill", float(panel.property("fill") or 0.0),
                 target_vals[0]),
                (b"textProgress",
                 float(panel.property("textProgress") or 0.0),
                 target_vals[1]),
                (b"leftAlign", float(panel.property("leftAlign") or 0.0),
                 target_vals[2]),
                (b"swapProgress",
                 float(panel.property("swapProgress") or 0.0),
                 target_vals[3]),
            )
            for name, start, end in specs:
                a = QPropertyAnimation(panel, name)
                a.setStartValue(start)
                a.setEndValue(end)
                a.setDuration(duration)
                a.setEasingCurve(QEasingCurve.InOutCubic)
                group.addAnimation(a)

        self._seq = group
        group.finished.connect(self._on_anim_done)
        group.start()

    def _get_amp_opacity(self):
        return self._amp_opacity

    def _set_amp_opacity(self, v):
        self._amp_opacity = float(v)
        self._amp.setStyleSheet(
            f"background: transparent; color: rgba(247, 232, 201, "
            f"{int(self._amp_opacity * 255)});"
        )

    from PySide6.QtCore import Property
    ampOpacity = Property(float, _get_amp_opacity, _set_amp_opacity)

    @safe_slot
    def _on_anim_done(self):
        log.debug("Stage 展开动画结束")
        self._animating = False
        self._expanded = True

        if self._expanded_side == "right":
            if self._kill_page is None:
                log.info("创建 KillPage")
                self._kill_page = KillPage(self._font_family, self)
                self._kill_page.back_requested.connect(self._on_kill_back)
                app = QApplication.instance()
                if app is not None:
                    app.aboutToQuit.connect(self._kill_page.shutdown)
            self._kill_page.setGeometry(self._right.geometry())
            self._kill_page.show()
            self._kill_page.raise_()
            return

        if self._kits_page is None:
            log.info("创建 KitsPage")
            self._kits_page = KitsPage(
                self._font_family, self,
                characters=self._init_characters,
                boards=self._init_boards,
                logs=self._init_logs,
            )
            self._kits_page.back_requested.connect(self._on_kits_back)

        self._kits_page.setGeometry(self._left.geometry())
        self._kits_page.show()
        self._kits_page.raise_()

    @safe_slot
    def _on_kits_back(self):
        if self._animating:
            return
        if self._kits_page is not None:
            self._kits_page.hide()
        self.play_collapse()

    @safe_slot
    def _on_kill_back(self):
        if self._animating:
            return
        if self._kill_page is not None:
            self._kill_page.shutdown()
            self._kill_page.hide()
        self.play_collapse()

    def play_collapse(self):
        log.debug("Stage 收起动画开始")
        if self._footer is not None:
            self._footer.set_content_visible(True)
            self._place_footer()

        self._animating = True
        side = self._expanded_side or "left"
        self._left.freeze_font_size()
        self._right.freeze_font_size()

        w, top, avail_h = self._layout_bounds()
        side_w = (w - PANEL_SIDE_MARGIN * 2 - AMP_SIZE
                  - GAP_AROUND_AMP * 2) / 2

        normal_left = QRect(PANEL_SIDE_MARGIN, int(top),
                            int(side_w), int(avail_h))
        normal_right_x = (PANEL_SIDE_MARGIN + side_w
                          + GAP_AROUND_AMP * 2 + AMP_SIZE)
        normal_right = QRect(int(normal_right_x), int(top),
                             int(side_w), int(avail_h))

        p1 = QParallelAnimationGroup(self)

        a_geom_l = QPropertyAnimation(self._left, b"geometry")
        a_geom_l.setStartValue(self._left.geometry())
        a_geom_l.setEndValue(normal_left)
        a_geom_l.setDuration(800)
        a_geom_l.setEasingCurve(QEasingCurve.InOutCubic)
        p1.addAnimation(a_geom_l)

        a_geom_r = QPropertyAnimation(self._right, b"geometry")
        a_geom_r.setStartValue(self._right.geometry())
        a_geom_r.setEndValue(normal_right)
        a_geom_r.setDuration(800)
        a_geom_r.setEasingCurve(QEasingCurve.InOutCubic)
        p1.addAnimation(a_geom_r)

        swap_panel = self._right if side == "left" else self._left
        a_swap = QPropertyAnimation(swap_panel, b"swapProgress")
        a_swap.setStartValue(1.0)
        a_swap.setEndValue(0.0)
        a_swap.setDuration(800)
        a_swap.setEasingCurve(QEasingCurve.InOutCubic)
        p1.addAnimation(a_swap)

        a_amp = QPropertyAnimation(self, b"ampOpacity")
        a_amp.setStartValue(0.0)
        a_amp.setEndValue(1.0)
        a_amp.setDuration(500)
        p1.addAnimation(a_amp)

        p2 = QParallelAnimationGroup(self)
        target_panel = self._left if side == "left" else self._right

        a_fill = QPropertyAnimation(target_panel, b"fill")
        a_fill.setStartValue(1.0)
        a_fill.setEndValue(0.0)
        a_fill.setDuration(1100)
        a_fill.setEasingCurve(QEasingCurve.InOutCubic)
        p2.addAnimation(a_fill)

        a_text = QPropertyAnimation(target_panel, b"textProgress")
        a_text.setStartValue(1.0)
        a_text.setEndValue(0.0)
        a_text.setDuration(1100)
        a_text.setEasingCurve(QEasingCurve.InOutCubic)
        p2.addAnimation(a_text)

        a_align = QPropertyAnimation(target_panel, b"leftAlign")
        a_align.setStartValue(1.0)
        a_align.setEndValue(0.0)
        a_align.setDuration(1100)
        a_align.setEasingCurve(QEasingCurve.InOutCubic)
        p2.addAnimation(a_align)

        self._seq = QSequentialAnimationGroup(self)
        self._seq.addAnimation(p1)
        self._seq.addAnimation(p2)
        self._seq.finished.connect(self._on_collapse_done)
        self._seq.start()

    @safe_slot
    def _on_collapse_done(self):
        log.debug("Stage 收起动画结束")
        self._animating = False
        self._expanded = False
        self._expanded_side = None
        self._left.unfreeze_font_size()
        self._right.unfreeze_font_size()
        self._layout_normal()
        self._place_footer()

    def reset(self):
        log.debug("Stage.reset()")
        if self._seq is not None:
            self._seq.stop()
            self._seq = None
        for panel in (self._left, self._right):
            panel.setProperty("fill", 0.0)
            panel.setProperty("textProgress", 0.0)
            panel.setProperty("leftAlign", 0.0)
            panel.setProperty("swapProgress", 0.0)
        self._amp_opacity = 1.0
        self._amp.setStyleSheet(
            "background: transparent; color: #f7e8c9;"
        )
        if self._footer is not None:
            self._footer.set_content_visible(True)
        self._left.unfreeze_font_size()
        self._right.unfreeze_font_size()
        self._animating = False
        self._expanded = False
        self._expanded_side = None
        self._layout_normal()
        self._place_footer()

    def reset_kits_page(self):
        if self._kits_page is not None:
            self._kits_page.deleteLater()
            self._kits_page = None

    def reset_kill_page(self):
        if self._kill_page is not None:
            self._kill_page.shutdown()
            self._kill_page.deleteLater()
            self._kill_page = None


# ==================== 占位页 ====================
class PlaceholderPage(QWidget):
    back_requested = Signal()

    def __init__(self, title, subtitle="", parent=None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(40, 32, 40, 32)
        lay.setSpacing(0)

        top = QHBoxLayout()
        back = QPushButton(tr("page_back"), self)
        back.setCursor(Qt.PointingHandCursor)
        back.setStyleSheet("""
            QPushButton {
                color: #dfe6f0;
                background: rgba(255, 255, 255, 22);
                border: 1px solid rgba(255, 255, 255, 20);
                border-radius: 12px;
                padding: 0 18px;
                font-size: 13px;
                font-weight: 600;
            }
            QPushButton:hover {
                background: rgba(255, 255, 255, 46);
                border-color: rgba(255, 255, 255, 50);
                color: #ffffff;
            }
            QPushButton:pressed {
                background: rgba(255, 255, 255, 30);
            }
        """)
        back.setFixedHeight(40)
        back.setMinimumWidth(120)
        back.clicked.connect(self.back_requested.emit)
        top.addWidget(back)
        top.addStretch(1)
        lay.addLayout(top)

        body = QVBoxLayout()
        body.addStretch(1)

        card = QFrame()
        card.setObjectName("placeholderCard")
        card.setFixedWidth(460)
        card.setStyleSheet("""
            QFrame#placeholderCard {
                background: rgba(255, 255, 255, 14);
                border: 1px solid rgba(255, 255, 255, 28);
                border-radius: 20px;
            }
        """)
        cv = QVBoxLayout(card)
        cv.setContentsMargins(36, 36, 36, 36)
        cv.setSpacing(12)
        cv.setAlignment(Qt.AlignCenter)

        icon = QLabel("✦")
        icon.setFixedSize(64, 64)
        icon.setAlignment(Qt.AlignCenter)
        icon.setStyleSheet("""
            QLabel {
                background: rgba(255, 255, 255, 20);
                border: 1px solid rgba(255, 255, 255, 30);
                border-radius: 32px;
                color: #f7e8c9;
                font-size: 26px;
            }
        """)

        t = QLabel(title, self)
        t.setWordWrap(True)
        t.setAlignment(Qt.AlignCenter)
        t.setStyleSheet(
            "color:#f2f4f8; font-size:24px; font-weight:700;"
            " background: transparent;"
        )
        s = QLabel(subtitle or tr("coming_soon"), self)
        s.setWordWrap(True)
        s.setAlignment(Qt.AlignCenter)
        s.setStyleSheet(
            "color:#8b97a8; font-size:14px; background: transparent;"
        )

        cv.addWidget(icon, 0, Qt.AlignCenter)
        cv.addWidget(t)
        cv.addWidget(s)
        body.addWidget(card, 0, Qt.AlignCenter)
        body.addStretch(1)
        lay.addLayout(body, 1)


# ==================== 主窗口 ====================
class MainWindow(QWidget):
    def __init__(self, auto_join=None, auto_host_port=None, auto_board="",
                 auto_start=False, geometry_override=None, dev_mode=False):
        super().__init__()
        self._auto_join = auto_join          # (ip, port) 或 None
        self._auto_host_port = auto_host_port
        self._auto_board = str(auto_board or "").strip()
        self._auto_start = bool(auto_start)
        self._cli_geometry = dict(geometry_override or {})
        self._dev_mode = bool(dev_mode)
        self._dev_shortcut = None
        self._settings = load_config()
        self._confirm_exit = self._settings.get("confirm_exit", True) is not False
        self._always_on_top = self._settings.get("always_on_top") is True
        self._start_maximized = self._settings.get("start_maximized") is True
        self._remember_window = self._settings.get("remember_window", True) is not False

        self.setWindowTitle("WPKO2")
        flags = Qt.FramelessWindowHint | Qt.Window
        if self._always_on_top:
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.resize(
            int(self._cli_geometry.get("width") or 1280),
            int(self._cli_geometry.get("height") or 800))
        self.setMinimumSize(1040, 700)

        self._font_family = pick_font(FONT_CANDIDATES, "sans-serif")
        self.topbar = None
        self.stage = None
        self._is_maximized = False
        self._normal_geom = None
        self._first_show_done = False
        self._restored_geometry = False
        self._launch_maximized = self._start_maximized
        self._restarting = False
        self._restore_window_state()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.background = WindowBackground()
        outer.addWidget(self.background)
        self._size_grip = ResizeGrip(self, self.background)

        inner = QVBoxLayout(self.background)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(0)

        self.stack = QStackedWidget()
        self.stack.setStyleSheet("background: transparent;")
        inner.addWidget(self.stack)

        self.main_page = self._build_main_page()
        self.stack.addWidget(self.main_page)
        self._pages: dict[str, QWidget] = {}
        self._setup_dev_mode()

    # ---------- 隐藏的开发者模式（仅启动参数 --dev / --developer 开启） ----------
    def _setup_dev_mode(self):
        if not self._dev_mode or self.topbar is None:
            return
        self.topbar.btn_dev.show()
        self.topbar.btn_dev.clicked.connect(self._open_dev_tools)
        try:
            sc = QShortcut(QKeySequence("Ctrl+Shift+D"), self)
            sc.setContext(Qt.ApplicationShortcut)
            sc.activated.connect(self._open_dev_tools)
            self._dev_shortcut = sc
        except (RuntimeError, TypeError):
            pass

    def _open_dev_tools(self):
        if not self._dev_mode:
            return
        from .widgets.dev_tools_dialog import DevToolsDialog
        user = account_session.current_user()
        nickname = str(getattr(user, "nickname", "") or "")
        if nickname:
            nickname = f"{nickname}（{getattr(user, 'provider', '')}）"
        info = {"args": list(sys.argv[1:]), "account": nickname}
        try:
            dlg = DevToolsDialog(self, info=info)
            dlg.exec()
        except RuntimeError:
            pass

    def _build_main_page(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")

        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        topbar = TopBar(self._font_family, page)
        self.topbar = topbar
        root.addWidget(topbar)

        left = SidePanel(
            ["Werewolves", "Personal", "Kits", "Only"],
            ("#d13b3f", "#a81f28", "#6f0f16"),
            self._font_family,
            compact_words=["Kits"],
        )
        right = SidePanel(
            ["Wolf", "People", "Kill", "Online"],
            ("#8fa4b8", "#64798e", "#3d4c5c"),
            self._font_family,
            compact_words=["Kill"],
            title_word="Kill",
            title_align="right",
            clickable=True,
        )

        self.stage = Stage(left, right, self._font_family, page)
        root.addWidget(self.stage, 1)

        # 底栏浮在 Stage 底部（不占布局高度），面板可一直铺到窗口底部
        footer = Footer(self.stage)
        self.stage.set_chrome(topbar, footer)

        data = load_data()
        migrated = False
        if data is None:
            data = {
                "characters": copy.deepcopy(DEFAULT_CHARACTERS),
                "boards": copy.deepcopy(DEFAULT_BOARDS),
            }
            migrated = True
            log.info("首次运行，使用默认数据")

        from common.character_utils import (
            snapshot_character, migrate_boards_to_full_roles,
        )

        raw_chars = data.get("characters") or []
        chars = [snapshot_character(c) for c in raw_chars]
        raw_boards = data.get("boards") or []
        boards = migrate_boards_to_full_roles(raw_boards, chars)

        # 迁移后再归一化一遍，防止被 migrate 函数塞进老字段
        chars = [snapshot_character(c) for c in chars]
        for b in boards:
            b.pop("fingerprint", None)

        # 老数据缺 id / abilities / params / meta 时补一次盘
        if any(isinstance(c, dict) and "id" not in c for c in raw_chars):
            migrated = True

        if migrated or len(boards) != len(raw_boards):
            save_data({
                "characters": chars,
                "boards": boards,
                "logs": data.get("logs") or [],
            })
            log.info("数据已迁移为完整角色 JSON 格式")

        logs = data.get("logs") or []
        self.stage.set_initial_data(chars, boards, logs)

        topbar.btn_about.clicked.connect(self._on_about_clicked)
        topbar.btn_account.clicked.connect(self._on_account_clicked)
        topbar.avatar.clicked.connect(self._switch_account)
        topbar.btn_settings.clicked.connect(self._on_settings_clicked)
        topbar.btn_minimize.clicked.connect(self.showMinimized)
        topbar.btn_maximize.clicked.connect(self._toggle_maximize)
        topbar.btn_exit.clicked.connect(self._quit)

        restored_account = account_session.restore_session()
        if restored_account is not None:
            topbar.set_account_avatar(restored_account.nickname)
            log.info("账户会话已恢复：%s", restored_account.nickname)
        self._update_window_title()

        return page

    def _update_window_title(self):
        """窗口标题：WPKO2 - 当前账号昵称（未登录时只显示 WPKO2；开发者模式追加 [DEV]）"""
        user = account_session.current_user()
        name = str(getattr(user, "nickname", "") or "").strip()
        title = f"WPKO2 - {name}" if name else "WPKO2"
        if self._dev_mode:
            title += " [DEV]"
        self.setWindowTitle(title)

    # ---------- 窗口状态：恢复 / 保存 / 首次显示定位 ----------
    @staticmethod
    def _rect_visible_on_screen(rect):
        """矩形是否仍有足够区域落在某块屏幕的可用范围内"""
        for screen in QApplication.screens():
            inter = screen.availableGeometry().intersected(rect)
            if inter.width() >= 120 and inter.height() >= 60:
                return True
        return False

    def _restore_window_state(self):
        if self._cli_geometry:
            # 命令行显式指定了窗口位置 / 尺寸 / 最大化：本次不读配置，也不回写配置
            if "x" in self._cli_geometry and "y" in self._cli_geometry:
                self.setGeometry(
                    int(self._cli_geometry["x"]), int(self._cli_geometry["y"]),
                    self.width(), self.height())
                self._restored_geometry = True
            if self._cli_geometry.get("maximized"):
                self._launch_maximized = True
            return
        if not self._remember_window:
            return
        rect = None
        try:
            x, y, w, h = (int(v) for v in self._settings.get("window_rect"))
            rect = QRect(x, y, max(w, self.minimumWidth()),
                         max(h, self.minimumHeight()))
        except (TypeError, ValueError):
            rect = None
        if rect is not None and self._rect_visible_on_screen(rect):
            self.setGeometry(rect)
            self._restored_geometry = True
        if self._settings.get("window_maximized") is True:
            self._launch_maximized = True

    def _save_window_state(self):
        if self._cli_geometry:
            return
        if not self._remember_window:
            return
        try:
            cfg = load_config()
            if self._is_maximized and self._normal_geom is not None:
                g = self._normal_geom
                cfg["window_maximized"] = True
            else:
                g = self.geometry()
                cfg["window_maximized"] = bool(self._is_maximized)
            cfg["window_rect"] = [g.x(), g.y(), g.width(), g.height()]
            save_config(cfg)
            self._settings = cfg
        except OSError as e:
            log.warning("保存窗口状态失败: %s", e)

    def showEvent(self, event):
        super().showEvent(event)
        if self._first_show_done:
            return
        self._first_show_done = True
        if not self._restored_geometry:
            screen = self.screen() or QApplication.primaryScreen()
            if screen is not None:
                avail = screen.availableGeometry()
                self.move(
                    avail.center().x() - self.width() // 2,
                    avail.center().y() - self.height() // 2,
                )
        if self._launch_maximized and not self._is_maximized:
            QTimer.singleShot(0, self._toggle_maximize)
        if self._auto_join or self._auto_host_port:
            QTimer.singleShot(700, self._run_automation)

    # ---------- 自动测试（多开脚本用 --auto-host / --auto-join 触发） ----------
    def _run_automation(self):
        if account_session.current_user() is None:
            log.warning("自动进入联机需要已登录账号，请使用 multi_open.py 启动")
            return
        try:
            self.stage._on_right_clicked()
        except RuntimeError:
            return
        QTimer.singleShot(200, self._wait_kill_page_for_automation)

    def _wait_kill_page_for_automation(self, attempts=0):
        stage = self.stage
        if stage is None:
            return
        if stage._animating or stage._kill_page is None:
            if attempts < 100:
                QTimer.singleShot(
                    100,
                    lambda: self._wait_kill_page_for_automation(attempts + 1))
            return
        page = stage._kill_page
        if self._auto_host_port:
            page.show_view(page.VIEW_CREATE)
            cp = page.create_page
            if self._auto_board:
                cp._reload_boards()
                selected = None
                raw = self._auto_board.strip()
                if raw.isdigit():
                    idx = int(raw) - 1
                    if 0 <= idx < len(cp._boards):
                        selected = cp._boards[idx]
                if selected is None:
                    for b in cp._boards:
                        if (str(b.get("name") or "").strip().casefold()
                                == raw.casefold()):
                            selected = b
                            break
                if selected is not None:
                    cp._board = copy.deepcopy(selected)
                    cp._refresh_board_box()
                else:
                    log.warning("--auto-board 未找到板子：%s", raw)
            if not cp._name_edit.text().strip():
                cp._name_edit.setText(tr("auto_test_room_name"))
            cp._port_edit.setText(str(self._auto_host_port))
            cp._on_create_clicked()
            if self._auto_start:
                QTimer.singleShot(300, lambda: self._wait_auto_start(page, 0))
            return
        if self._auto_join:
            ip, port = self._auto_join
            page.show_view(page.VIEW_JOIN)
            deadline = time.monotonic() + 30.0
            self._auto_join_retry(page, ip, port, deadline)

    def _wait_auto_start(self, page, attempts=0):
        """--auto-start：等房间人数刚好达到板子人数时自动开始对局"""
        try:
            view = getattr(page, "_room_view", None)
            if (view is None
                    or not getattr(page, "_room_is_host", False)):
                if attempts < 100:
                    QTimer.singleShot(
                        200, lambda: self._wait_auto_start(page, attempts + 1))
                return
            srv = view._server
            if srv is None or not srv.is_running:
                return
            if getattr(srv, "_game_started", False):
                return
            board = srv.board
            need = 0
            if isinstance(board, dict):
                for entry in board.get("roles") or []:
                    if isinstance(entry, dict):
                        try:
                            need += int(entry.get("count", 0) or 0)
                        except (TypeError, ValueError):
                            pass
            if need <= 0:
                return
            have = 1 + int(srv.player_count)
            if have == need:
                log.info("自动开始对局：%d 人 / 板子 %d 人", have, need)
                view.start_game()
                return
            if have > need:
                log.warning(
                    "自动开始对局取消：房间 %d 人超过板子 %d 人", have, need)
                return
            if attempts < 1200:
                QTimer.singleShot(
                    500, lambda: self._wait_auto_start(page, attempts + 1))
        except RuntimeError:
            return

    def _auto_join_retry(self, page, ip, port, deadline):
        """自动加入：房主还没开好房时每隔一会儿重试，直到成功或超时"""
        try:
            if self.stage is None or self.stage._kill_page is not page:
                return
            join_page = page.join_page
            if join_page._client.is_joined():
                return
            if not join_page._client.is_busy():
                join_page.join_direct(ip, port)
        except RuntimeError:
            return
        if time.monotonic() < deadline:
            QTimer.singleShot(
                1200, lambda: self._auto_join_retry(page, ip, port, deadline))

    # ---------- 无边框窗口：最大化 / 还原 / 缩放手柄 ----------
    def resizeEvent(self, event):
        super().resizeEvent(event)
        # 布局在 resizeEvent 之后才更新子控件几何，延迟到事件循环下一拍再定位
        QTimer.singleShot(0, self._place_size_grip)

    def _place_size_grip(self):
        grip = getattr(self, "_size_grip", None)
        if grip is None:
            return
        bg = self.background
        grip.move(max(0, bg.width() - grip.width() - 2),
                  max(0, bg.height() - grip.height() - 2))
        grip.raise_()

    @safe_slot
    def _toggle_maximize(self):
        if self._is_maximized:
            if self._normal_geom is not None:
                self.setGeometry(self._normal_geom)
            self._is_maximized = False
        else:
            self._normal_geom = self.geometry()
            screen = self.screen() or QApplication.primaryScreen()
            if screen is not None:
                self.setGeometry(screen.availableGeometry())
            self._is_maximized = True
        if self.topbar is not None:
            self.topbar.set_maximized(self._is_maximized)
        if getattr(self, "_size_grip", None) is not None:
            self._size_grip.setVisible(not self._is_maximized)
        self._place_size_grip()

    def _apply_always_on_top(self, value):
        """切换窗口置顶。

        Windows 下直接调用 SetWindowPos 修改原生窗口的 TOPMOST 层级，不重建
        窗口：避免 setWindowFlag() 隐式隐藏再 show() 时把正在显示的设置浮窗
        等子窗口弄丢/顶到主窗口后面，也能保持窗口位置、最大化与焦点不变。
        """
        value = bool(value)
        self._always_on_top = value
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes

                hwnd = wintypes.HWND(int(self.winId()))
                insert_after = wintypes.HWND(-1 if value else -2)
                SWP_NOSIZE = 0x0001
                SWP_NOMOVE = 0x0002
                SWP_NOACTIVATE = 0x0010
                ok = ctypes.windll.user32.SetWindowPos(
                    hwnd, insert_after, 0, 0, 0, 0,
                    SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE,
                )
                if ok:
                    return
                log.warning("SetWindowPos 切换置顶失败，回退 Qt 窗口标志")
            except Exception as e:
                log.warning("SetWindowPos 切换置顶异常，回退 Qt 窗口标志: %s", e)

        # 非 Windows 或原生调用失败：回退到 Qt 窗口标志方式
        was_visible = self.isVisible()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, value)
        if was_visible:
            self.show()
            QTimer.singleShot(0, self._place_size_grip)
            modal = QApplication.activeModalWidget()
            if modal is not None:
                modal.raise_()
                modal.activateWindow()

    def _ensure_online_login(self):
        """进入联机（Kill）前强制要求登录；登录成功返回 True"""
        if account_session.current_user() is not None:
            return True
        menu = AccountMenuDialog(
            self, None,
            title_text=tr("online_login_title"),
            hint_text=tr("online_login_required_hint"),
        )
        if menu.exec() != QDialog.DialogCode.Accepted:
            return False
        action = menu.action
        if action == "switch":
            return self._switch_account()
        if action == "email_login":
            return self._open_account_form(EmailLoginDialog)
        if action == "register":
            return self._open_account_form(EmailRegisterDialog)
        if action == "offline":
            return self._open_account_form(OfflineLoginDialog)
        if isinstance(action, str) and action.startswith("provider:"):
            return self._login_with_provider(action.split(":", 1)[1])
        return False

    def _refresh_account_ui(self):
        self._update_window_title()
        if self.stage is not None and self.stage._kill_page is not None:
            try:
                self.stage._kill_page.refresh_account()
            except RuntimeError:
                pass

    def _reset_online_for_account_change(self):
        """登录 / 切换 / 退出账号后重置联机状态，防止旧账号房间残留"""
        stage = self.stage
        if (stage is not None and not stage._animating
                and stage._expanded
                and stage._expanded_side == "right"):
            stage._on_kill_back()
        if stage is not None:
            stage.reset_kill_page()
        self._refresh_account_ui()

    @safe_slot
    def _on_account_clicked(self):
        account = account_session.current_user()
        menu = AccountMenuDialog(self, account)
        if menu.exec() != QDialog.DialogCode.Accepted:
            return

        if menu.action == "switch":
            self._switch_account()
            return

        if menu.action == "logout":
            nickname = account.nickname if account is not None else ""
            if not ConfirmDialog.ask(
                    self,
                    tr("account_logout_confirm_title"),
                    tr("account_logout_confirm_msg", nickname=nickname),
                    confirm_text=tr("account_logout_confirm_action"),
                    danger=True):
                return
            account_session.logout()
            if self.topbar is not None:
                self.topbar.set_account_avatar(None)
            log.info("用户已退出账户")
            self._reset_online_for_account_change()
            return

        if menu.action == "email_login":
            self._open_account_form(EmailLoginDialog)
        elif menu.action == "register":
            self._open_account_form(EmailRegisterDialog)
        elif menu.action == "offline":
            self._open_account_form(OfflineLoginDialog)
        elif isinstance(menu.action, str) and menu.action.startswith("provider:"):
            self._login_with_provider(menu.action.split(":", 1)[1])

    @safe_slot
    def _login_with_provider(self, provider_id: str):
        """第三方渠道登录入口（Steam / TapTap 等，渠道开放后启用）。

        未开放 / 未配置时按错误码弹出提示；接入真实浏览器授权流程后
        由 provider.login() 返回 Account 即可沿用这里的成功处理。
        """
        try:
            provider = get_provider(provider_id)
            available, reason = provider.availability()
            if not available:
                raise AccountError(reason or "provider_coming_soon")
            account = provider.login(remember=True)
        except AccountError as e:
            MessageDialog(
                self,
                tr("account_error_title"),
                tr("account_err_" + (e.code or "unknown")),
                kind="warning",
            ).exec()
            return False
        except Exception:
            log.exception("第三方登录入口异常：%s", provider_id)
            MessageDialog(
                self,
                tr("account_error_title"),
                tr("account_err_unknown"),
                kind="warning",
            ).exec()
            return False
        if account is None:
            return False
        if self.topbar is not None:
            self.topbar.set_account_avatar(account.nickname)
        log.info(
            "第三方账户登录成功：%s（%s）",
            account.nickname, account.provider,
        )
        self._refresh_account_ui()
        return True

    @safe_slot
    def _switch_account(self):
        chooser = AccountSwitchDialog(self, account_session.list_accounts())
        if chooser.exec() != QDialog.DialogCode.Accepted or chooser.account is None:
            return False

        try:
            account = account_session.switch_account(chooser.account.id)
        except AccountError as e:
            if e.code == "password_required":
                dialog = AccountSwitchPasswordDialog(self, chooser.account)
                dialog.exec()
                account = dialog.account
                if account is None:
                    return False
            else:
                MessageDialog(
                    self,
                    tr("account_error_title"),
                    tr("account_err_" + (e.code or "unknown")),
                    kind="danger",
                ).exec()
                return False

        if self.topbar is not None:
            self.topbar.set_account_avatar(account.nickname)
        log.info(
            "账户快捷切换成功：%s（%s）",
            account.nickname, account.provider,
        )
        self._reset_online_for_account_change()
        return True

    def _open_account_form(self, dialog_type):
        dialog = dialog_type(self)
        dialog.exec()
        if dialog.account is not None:
            if self.topbar is not None:
                self.topbar.set_account_avatar(dialog.account.nickname)
            log.info(
                "账户登录成功：%s（%s）",
                dialog.account.nickname, dialog.account.provider,
            )
            self._refresh_account_ui()
            return True
        return False

    @safe_slot
    def _on_settings_clicked(self):
        if self.topbar is None:
            return
        log.debug("打开设置悬浮窗")
        cfg = self._settings or {}
        try:
            viewer_interval = float(cfg.get("viewer_interval", 2.0))
        except (TypeError, ValueError):
            viewer_interval = 2.0
        popup = SettingsPopup(
            get_language(),
            self,
            theme_mode=str(cfg.get("theme", "system") or "system"),
            confirm_exit=self._confirm_exit,
            always_on_top=self._always_on_top,
            start_maximized=self._start_maximized,
            remember_window=self._remember_window,
            ffmpeg_path=str(cfg.get("ffmpeg_path", "") or ""),
            record_dir=str(cfg.get("record_dir", "") or ""),
            viewer_auto_next=cfg.get("viewer_auto_next", True) is not False,
            viewer_interval=viewer_interval,
        )
        popup.languageChanged.connect(self._on_language_changed)
        popup.themeChanged.connect(self._on_theme_changed)
        popup.optionChanged.connect(self._on_setting_changed)
        popup.exec()

    @safe_slot
    def _on_setting_changed(self, key, value):
        if key not in {"confirm_exit", "always_on_top",
                       "start_maximized", "remember_window",
                       "ffmpeg_path", "record_dir",
                       "viewer_auto_next", "viewer_interval"}:
            log.warning("忽略未知设置项: %s", key)
            return

        if key in {"ffmpeg_path", "record_dir"}:
            value = str(value or "").strip()
        elif key == "viewer_interval":
            try:
                value = max(0.5, min(10.0, round(float(value), 1)))
            except (TypeError, ValueError):
                value = 2.0
        elif key in {"confirm_exit", "always_on_top",
                     "start_maximized", "remember_window",
                     "viewer_auto_next"}:
            value = bool(value)

        cfg = load_config()
        cfg[key] = value
        if key == "remember_window" and not value:
            # 关闭记忆后清除已保存的窗口几何，避免下次开启时恢复过期位置
            cfg.pop("window_rect", None)
            cfg.pop("window_maximized", None)
        save_config(cfg)
        self._settings = cfg

        if key == "confirm_exit":
            self._confirm_exit = value
        elif key == "always_on_top":
            self._apply_always_on_top(value)
        elif key == "start_maximized":
            self._start_maximized = value
        elif key == "remember_window":
            self._remember_window = value

        log.info("设置已更新：%s = %s", key, value)

    @safe_slot
    def _on_language_changed(self, code):
        log.info("请求切换语言: %s", code)
        if code == get_language():
            return

        if not ConfirmDialog.ask(
            self,
            tr("restart_title"),
            tr("restart_text"),
            confirm_text=tr("restart_confirm"),
        ):
            log.debug("用户取消语言切换")
            return

        if self.stage is not None and self.stage._kits_page is not None:
            self.stage._kits_page._save_data()

        cfg = load_config()
        cfg["language"] = code
        save_config(cfg)
        self._settings = cfg
        log.info("语言配置已写入，准备重启")

        self._restart_app()

    @safe_slot
    def _on_theme_changed(self, mode):
        log.info("请求切换颜色主题: %s", mode)
        cfg = load_config()
        old = str(cfg.get("theme", "system") or "system")
        if mode == old:
            return

        if not ConfirmDialog.ask(
            self,
            tr("restart_title"),
            tr("restart_text_theme"),
            confirm_text=tr("restart_confirm"),
        ):
            log.debug("用户取消主题切换")
            return

        if self.stage is not None and self.stage._kits_page is not None:
            self.stage._kits_page._save_data()

        cfg["theme"] = mode
        save_config(cfg)
        self._settings = cfg
        log.info("主题配置已写入: %s，准备重启", mode)

        self._restart_app()

    @safe_slot
    def _on_about_clicked(self):
        log.debug("打开关于浮窗")
        AboutDialog(self, self._font_family).exec()

    def _restart_app(self):
        self._save_window_state()
        # 指定工作目录为项目根目录，否则从其他目录启动时新进程找不到 main.py
        from common.paths import project_root
        root = project_root()
        if getattr(sys, "frozen", False):
            result = QProcess.startDetached(sys.executable, sys.argv[1:], root)
        else:
            result = QProcess.startDetached(sys.executable, sys.argv, root)
        # PySide6 新版本返回 (started, pid) 元组，旧版本返回 bool
        started = result[0] if isinstance(result, tuple) else bool(result)
        if not started:
            log.error("重启失败：无法启动新进程（%s）", sys.executable)
            return
        log.info("启动新进程，退出当前进程")
        self._restarting = True

        # 此处通常仍在设置浮窗 / 确认框的嵌套事件循环里（语言按钮 → languageChanged
        # 信号同步回调）；直接 quit() 会被局部循环吞掉，旧进程继续存活，表现为
        # 出现两个窗口、关掉旧窗口时还会再弹一次「是否退出」。延迟到回到主事件
        # 循环后再退出；万一仍未退出则超时强制结束旧进程。
        def _finish_restart():
            app = QApplication.instance()
            if app is not None:
                app.quit()
            QTimer.singleShot(2000, _force_exit_if_alive)

        def _force_exit_if_alive():
            log.warning("重启退出超时，强制结束旧进程")
            os._exit(0)

        QTimer.singleShot(0, _finish_restart)

    def open_page(self, key, title, subtitle=""):
        log.debug("打开占位页: %s", key)
        page = self._pages.get(key)
        if page is None:
            page = PlaceholderPage(title, subtitle, self.stack)
            page.back_requested.connect(
                lambda: self.stack.setCurrentWidget(self.main_page)
            )
            self.stack.addWidget(page)
            self._pages[key] = page
        self.stack.setCurrentWidget(page)

    @safe_slot
    def _quit(self):
        self.close()

    def closeEvent(self, event: QCloseEvent):
        # 重启时旧进程在退出/销毁阶段也会收到关闭事件，此时不再询问「是否退出」
        if self._restarting:
            self._save_window_state()
            event.accept()
            return
        if self._confirm_exit and not ConfirmDialog.ask(
                self,
                tr("exit_title"),
                tr("exit_message"),
                confirm_text=tr("exit_confirm"),
                danger=True,
        ):
            event.ignore()
            return

        self._save_window_state()
        log.info("用户确认退出")
        event.accept()


# ==================== 入口 ====================
def main():
    from PySide6.QtWidgets import QApplication as _App
    app = _App(sys.argv)

    cfg = load_config()
    set_language(cfg.get("language", "zh"))

    f = QFont(pick_font(FONT_CANDIDATES, "sans-serif"))
    f.setPixelSize(14)
    app.setFont(f)

    win = MainWindow()
    win.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()