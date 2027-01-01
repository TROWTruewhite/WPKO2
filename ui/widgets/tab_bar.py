# -*- coding: utf-8 -*-
from PySide6.QtCore import (
    Qt, Signal, QRect, QRectF, QPoint,
    QVariantAnimation, QEasingCurve,
)
from PySide6.QtWidgets import QWidget
from PySide6.QtGui import (
    QColor, QPainter, QFont, QFontMetrics, QPainterPath,
)
from .. import theme


class TabBar(QWidget):
    tabChanged = Signal(int)

    def __init__(self, tabs, font_family, parent=None):
        super().__init__(parent)
        self._tabs = tabs
        self._font_family = font_family
        self._current = 0
        self._hover_index = -1
        self._progresses = [0.0] * len(tabs)
        self._progresses[0] = 1.0
        self._base_short_w, self._base_full_w, self._base_gap = \
            self._calc_base_sizes()
        self._short_w = self._base_short_w
        self._full_w = self._base_full_w
        self._gap = self._base_gap
        self._anims_by_index = {}
        self.setFixedHeight(52)
        self.setMouseTracking(True)

    # ---------- 尺寸 ----------
    def _calc_base_sizes(self):
        f_short = QFont(self._font_family)
        f_short.setPixelSize(14)
        f_short.setWeight(QFont.Bold)
        f_short.setLetterSpacing(QFont.AbsoluteSpacing, 1)
        fm_short = QFontMetrics(f_short)

        f_full = QFont(self._font_family)
        f_full.setPixelSize(15)
        f_full.setWeight(QFont.Bold)
        fm_full = QFontMetrics(f_full)

        f_disabled = QFont(self._font_family)
        f_disabled.setPixelSize(18)
        f_disabled.setWeight(QFont.Bold)
        fm_disabled = QFontMetrics(f_disabled)

        max_short = 0
        max_full = 0
        for tab in self._tabs:
            if tab["disabled"]:
                max_short = max(
                    max_short,
                    fm_disabled.horizontalAdvance(tab["short"]),
                )
            else:
                max_short = max(
                    max_short,
                    fm_short.horizontalAdvance(tab["short"]),
                )
                max_full = max(
                    max_full,
                    fm_full.horizontalAdvance(tab["full"]),
                )

        short_w = max(max_short + 32, 56)
        full_w = max(max_full + 44, short_w + 36)
        return short_w, full_w, 8

    def _recalc_sizes(self):
        n = len(self._tabs)
        worst = (
            self._base_full_w
            + (n - 1) * self._base_short_w
            + (n - 1) * self._base_gap
        )
        avail = self.width()
        if avail <= 0 or worst <= avail:
            self._short_w = self._base_short_w
            self._full_w = self._base_full_w
            self._gap = self._base_gap
            return
        scale = avail / worst
        self._full_w = max(
            int(self._base_full_w * 0.8),
            int(self._base_full_w * scale),
        )
        self._short_w = max(
            int(self._base_short_w * 0.8),
            int(self._base_short_w * scale),
        )
        self._gap = max(6, int(self._base_gap * scale))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._recalc_sizes()
        self.update()

    # ---------- 布局 ----------
    def _layout_rects(self):
        rects = []
        x = 0
        for i, tab in enumerate(self._tabs):
            if tab["disabled"]:
                w = self._short_w
            else:
                p = self._progresses[i]
                w = self._short_w + (self._full_w - self._short_w) * p
            rects.append(QRect(int(x), 0, int(w), self.height()))
            x += int(w) + self._gap
        return rects

    def _index_at(self, pos):
        for i, rect in enumerate(self._layout_rects()):
            if rect.contains(pos):
                return i
        return -1

    # ---------- 绘制 ----------
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)

        for i, rect in enumerate(self._layout_rects()):
            tab = self._tabs[i]
            prog = self._progresses[i]
            disabled = tab["disabled"]
            hovered = (i == self._hover_index) and not disabled
            selected = (i == self._current) and not disabled

            if disabled:
                bg = QColor(0, 0, 0, 8) if not theme.is_dark() else QColor(255, 255, 255, 10)
            elif selected:
                bg = (QColor(theme.ACCENT) if theme.is_dark()
                      else QColor(26, 29, 36))
            elif hovered:
                bg = (QColor(0, 0, 0, 20) if not theme.is_dark()
                      else QColor(255, 255, 255, 28))
            else:
                bg = (QColor(0, 0, 0, 8) if not theme.is_dark()
                      else QColor(255, 255, 255, 16))

            path = QPainterPath()
            path.addRoundedRect(QRectF(rect), 12, 12)
            p.fillPath(path, bg)

            if disabled:
                f = QFont(self._font_family)
                f.setPixelSize(18)
                f.setWeight(QFont.Bold)
                p.setFont(f)
                p.setPen(QColor(theme.FAINT if theme.is_dark()
                                else "#8c8c94"))
                p.drawText(rect, Qt.AlignCenter, tab["short"])
                continue

            short_alpha = int(255 * (1 - prog))
            full_alpha = int(255 * prog)

            if selected:
                short_color = QColor(255, 255, 255)
                full_color = QColor(255, 255, 255)
            else:
                unselected = (QColor(theme.BODY) if theme.is_dark()
                              else QColor(70, 74, 82))
                short_color = unselected
                full_color = unselected

            if short_alpha > 4:
                f_short = QFont(self._font_family)
                f_short.setPixelSize(14)
                f_short.setWeight(QFont.Bold)
                f_short.setLetterSpacing(QFont.AbsoluteSpacing, 1)
                p.setFont(f_short)
                c = QColor(short_color)
                c.setAlpha(short_alpha)
                p.setPen(c)
                p.drawText(rect, Qt.AlignCenter, tab["short"])

            if full_alpha > 4:
                f_full = QFont(self._font_family)
                f_full.setPixelSize(15)
                f_full.setWeight(QFont.Bold)
                p.setFont(f_full)
                c = QColor(full_color)
                c.setAlpha(full_alpha)
                p.setPen(c)
                p.drawText(rect, Qt.AlignCenter, tab["full"])

        p.end()

    # ---------- 交互 ----------
    def mouseMoveEvent(self, event):
        idx = self._index_at(event.position().toPoint())
        if idx != self._hover_index:
            self._hover_index = idx
            clickable = 0 <= idx < len(self._tabs) and not self._tabs[idx]["disabled"]
            self.setCursor(
                Qt.PointingHandCursor if clickable else Qt.ArrowCursor)
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self._hover_index != -1:
            self._hover_index = -1
            self.setCursor(Qt.ArrowCursor)
            self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        idx = self._index_at(event.position().toPoint())
        if 0 <= idx < len(self._tabs):
            if not self._tabs[idx]["disabled"] and idx != self._current:
                self.set_current(idx)
        super().mouseReleaseEvent(event)

    def set_current(self, idx):
        if idx == self._current or self._tabs[idx]["disabled"]:
            return
        old = self._current
        self._current = idx
        self._animate(old, 0.0)
        self._animate(idx, 1.0)
        self.tabChanged.emit(idx)

    # ---------- 动画 ----------
    def _animate(self, index, target):
        anim = self._anims_by_index.get(index)
        if anim is None:
            anim = QVariantAnimation(self)
            anim.setDuration(320)
            anim.setEasingCurve(QEasingCurve.OutCubic)

            def make_slot(i):
                def slot(v):
                    self._progresses[i] = float(v)
                    self.update()
                return slot

            anim.valueChanged.connect(make_slot(index))
            self._anims_by_index[index] = anim

        anim.stop()
        anim.setStartValue(self._progresses[index])
        anim.setEndValue(float(target))
        anim.start()