# -*- coding: utf-8 -*-
"""
主舞台左右两个大按钮（红色 Kits / 灰蓝 Online）

包含以下动画属性：
    hover        0~1  鼠标悬停时的白色叠层
    fill         0~1  白色从底部向上涨，涨到 85% 停下，顶部 15% 保留原色
    textProgress 0~1  原文字淡出 + 标题词（title_word）落到左上角
    leftAlign    0~1  标题词从居中过渡到左对齐（x=32）
    swapProgress 0~1  原文字 → compact_words 交叉淡入淡出（收起成窄条时）

依赖：
    ..constants → PANEL_HEADER_HEIGHT
"""

from PySide6.QtCore import (
    Qt, Signal, Property, QPointF, QRectF,
    QPropertyAnimation, QEasingCurve,
)
from PySide6.QtWidgets import QWidget
from PySide6.QtGui import (
    QColor, QPainter, QRadialGradient, QPen, QFont,
)

from ..constants import PANEL_HEADER_HEIGHT
from .. import theme


class SidePanel(QWidget):
    """可动画面板：红色/灰蓝色渐变背景 + 可变形文字"""

    clicked = Signal()

    def __init__(self, words, colors, font_family,
                 hover_words=None, compact_words=None, title_word=None,
                 title_align="left", clickable=True, parent=None):
        super().__init__(parent)
        self.c1, self.c2, self.c3 = (QColor(c) for c in colors)
        self._words = list(words)
        self._hover_words = list(hover_words) if hover_words else None
        self._compact_words = list(compact_words) if compact_words else None
        self._title_word = title_word
        self._title_align = title_align
        self._font_family = font_family
        self._clickable = clickable

        self._hover = 0.0
        self._fill = 0.0
        self._text_progress = 0.0
        self._left_align = 0.0
        self._swap_progress = 0.0
        self._frozen_px = None

        self.setCursor(Qt.PointingHandCursor if clickable else Qt.ArrowCursor)
        self.setFocusPolicy(Qt.StrongFocus)

        self._anim = QPropertyAnimation(self, b"hover", self)
        self._anim.setDuration(200)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    # ==================== 动画属性 ====================
    def _get_hover(self):
        return self._hover

    def _set_hover(self, v):
        self._hover = float(v)
        self.update()

    hover = Property(float, _get_hover, _set_hover)

    def _get_fill(self):
        return self._fill

    def _set_fill(self, v):
        self._fill = float(v)
        self.update()

    fill = Property(float, _get_fill, _set_fill)

    def _get_text_progress(self):
        return self._text_progress

    def _set_text_progress(self, v):
        self._text_progress = float(v)
        self.update()

    textProgress = Property(float, _get_text_progress, _set_text_progress)

    def _get_left_align(self):
        return self._left_align

    def _set_left_align(self, v):
        self._left_align = float(v)
        self.update()

    leftAlign = Property(float, _get_left_align, _set_left_align)

    def _get_swap(self):
        return self._swap_progress

    def _set_swap(self, v):
        self._swap_progress = float(v)
        self.update()

    swapProgress = Property(float, _get_swap, _set_swap)

    # ==================== 字号 ====================
    def freeze_font_size(self):
        """动画期间冻结字号，避免宽度变化导致文字抖动"""
        self._frozen_px = self._calc_font_px(
            self.width(), self.height(), len(self._words)
        )

    def unfreeze_font_size(self):
        self._frozen_px = None
        self.update()

    def _calc_font_px(self, w, h, n):
        if self._frozen_px is not None:
            return self._frozen_px
        if n <= 0:
            return 20
        px_by_w = int(min(52, max(16, w * 0.09)))
        avail_h = h - 64
        if avail_h > 0:
            px_by_h = int(avail_h / n * 0.9)
            return max(12, min(px_by_w, px_by_h))
        return px_by_w

    # ==================== 绘制 ====================
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.setClipRect(self.rect())

        w, h = self.width(), self.height()

        # 背景渐变
        grad = QRadialGradient(QPointF(w * 0.32, h * 0.24), max(w, h) * 0.95)
        grad.setColorAt(0.00, self.c1)
        grad.setColorAt(0.46, self.c2)
        grad.setColorAt(1.00, self.c3)
        p.fillRect(self.rect(), grad)

        # 悬停提亮
        if self._hover > 0.001:
            p.fillRect(
                self.rect(),
                QColor(255, 255, 255, int(30 * self._hover)),
            )

        # 白色填充
        if self._fill > 0.001:
            white_top = min(PANEL_HEADER_HEIGHT, h)
            final_wh = h - white_top
            wh = final_wh * self._fill
            p.fillRect(QRectF(0, h - wh, w, wh), QColor(theme.CANVAS))

        self._draw_text(p, w, h)
        p.setClipping(False)
        p.end()

    def _draw_text(self, p, w, h):
        if not self._words:
            return

        display_words = self._words
        if (self._hover_words is not None
                and self.underMouse()
                and self._swap_progress < 0.01):
            display_words = self._hover_words

        n = len(display_words)
        px = self._calc_font_px(w, h, n)
        f = QFont(self._font_family)
        f.setWeight(QFont.Bold)
        f.setPixelSize(px)
        p.setFont(f)
        fm = p.fontMetrics()
        line_h = fm.lineSpacing()
        total_h = line_h * n
        normal_top = h / 2 - total_h / 2

        white_top = min(PANEL_HEADER_HEIGHT, h)

        # 文字颜色：fill 过半后从白色过渡到页面正文色
        dark = max(0.0, (self._fill - 0.5) * 2)
        if theme.is_dark():
            target = QColor(theme.INK)
            k = dark
        else:
            target = QColor(0, 0, 0)
            k = dark * 0.88
        base = QColor(
            int(255 + (target.red() - 255) * k),
            int(255 + (target.green() - 255) * k),
            int(255 + (target.blue() - 255) * k),
        )

        # 收起成窄条（compact_words）时：普通/标题层按 (1-swap) 淡出，
        # 窄条文字按 swap 淡入；两层可同时存在，切换动画更平滑。
        has_compact = self._compact_words is not None
        layer_alpha = (1.0 - self._swap_progress) if has_compact else 1.0

        t = self._text_progress
        la = self._left_align

        title = self._title_word
        if title is None:
            title = display_words[2] if n > 2 else display_words[-1]
        title_idx = next(
            (i for i, word in enumerate(display_words) if word == title), -1)

        # 标题词在顶部条内垂直居中
        target_baseline = (white_top + fm.ascent() - fm.descent()) / 2
        target_baseline = max(target_baseline, fm.ascent() + 4)

        if layer_alpha > 0.01:
            if title_idx >= 0:
                # ===== 标题词原本就在面板文字里：其它行淡出、标题行移到侧边 =====
                kits_line_top = normal_top + title_idx * line_h
                y_offset = (target_baseline
                            - (kits_line_top + fm.ascent())) * t

                for i, word in enumerate(display_words):
                    factor = layer_alpha if i == title_idx else (
                        (1 - t) * layer_alpha)
                    a = int(255 * factor)
                    if a <= 0:
                        continue
                    tw = fm.horizontalAdvance(word)
                    normal_x = (w - tw) / 2
                    if i == title_idx:
                        target_x = (
                            w - tw - 32 if self._title_align == "right"
                            else 32)
                        x = normal_x + (target_x - normal_x) * la
                    else:
                        x = normal_x
                    y = normal_top + i * line_h + y_offset + fm.ascent()
                    c = (QColor(255, 255, 255) if i == title_idx
                         else QColor(base))
                    c.setAlpha(a)
                    p.setPen(c)
                    p.drawText(QPointF(x, y), word)
            else:
                # ===== 标题词独立：原文字整体淡出，标题淡入侧边 =====
                if t < 0.99:
                    a = int(255 * (1 - t) * layer_alpha)
                    if a > 0:
                        for i, word in enumerate(display_words):
                            tw = fm.horizontalAdvance(word)
                            x = (w - tw) / 2
                            y = normal_top + i * line_h + fm.ascent()
                            c = QColor(base)
                            c.setAlpha(a)
                            p.setPen(c)
                            p.drawText(QPointF(x, y), word)

                if t > 0.01:
                    tw = fm.horizontalAdvance(title)
                    normal_x = (w - tw) / 2
                    target_x = (w - tw - 32 if self._title_align == "right"
                                else 32)
                    x = normal_x + (target_x - normal_x) * la
                    start_baseline = normal_top + fm.ascent()
                    y = start_baseline + (target_baseline - start_baseline) * t
                    c = QColor(255, 255, 255)
                    c.setAlpha(int(255 * t * layer_alpha))
                    p.setPen(c)
                    p.drawText(QPointF(x, y), title)

        if has_compact and self._swap_progress > 0.01:
            self._draw_compact(p, w, h, base,
                               int(255 * self._swap_progress))

    def _draw_compact(self, p, w, h, base, alpha):
        fw = self._compact_words
        n2 = len(fw) if fw else 0
        if n2 == 0 or alpha <= 4:
            return
        max_px_h = int((h - 80) / n2 * 0.85)
        max_px_w = int(w * 0.55)
        px2 = max(10, min(28, max_px_h, max_px_w))

        f2 = QFont(self._font_family)
        f2.setWeight(QFont.Bold)
        f2.setPixelSize(px2)
        p.setFont(f2)
        fm2 = p.fontMetrics()
        lh2 = fm2.lineSpacing()
        total_h2 = lh2 * n2
        top2 = h / 2 - total_h2 / 2

        for i, word in enumerate(fw):
            tw2 = fm2.horizontalAdvance(word)
            x2 = (w - tw2) / 2
            y2 = top2 + i * lh2 + fm2.ascent()
            c2 = QColor(base)
            c2.setAlpha(alpha)
            p.setPen(c2)
            p.drawText(QPointF(x2, y2), word)

    # ==================== 交互 ====================
    def enterEvent(self, event):
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(1.0)
        self._anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(0.0)
        self._anim.start()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._clickable and event.button() == Qt.LeftButton:
            if self.rect().contains(event.position().toPoint()):
                self.clicked.emit()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if not self._clickable:
            super().keyPressEvent(event)
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)