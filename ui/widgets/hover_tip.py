# -*- coding: utf-8 -*-
"""
全局悬浮提示

用法：
    attach_hover_tip(button, "提示文字")

效果：
    · 鼠标悬浮 400ms 后显示
    · 深色圆角卡片 + 白字，风格贴近 ModalOverlay
    · 自动跟随按钮下方，超出屏幕自动钳制
    · 鼠标离开 / 点击按钮 / 再次悬浮到别处 时隐藏
"""

from PySide6.QtCore import (
    Qt, QPoint, QEvent, QTimer, QObject,
)
from PySide6.QtWidgets import (
    QWidget, QLabel, QVBoxLayout, QApplication,
)
from PySide6.QtGui import (
    QColor, QPainter, QPainterPath, QPen, QCursor,
)


# ==================== 提示窗 ====================
class HoverTip(QWidget):
    """全局唯一的悬浮提示窗"""

    _instance = None

    @classmethod
    def instance(cls):
        if cls._instance is None:
            cls._instance = HoverTip()
        return cls._instance

    @classmethod
    def reset_instance(cls):
        """应用退出时清理单例，避免访问已被 Qt 销毁的对象"""
        cls._instance = None

    @classmethod
    def safe_hide(cls):
        w = cls._instance
        if w is None:
            return
        try:
            w.hide()
        except RuntimeError:
            cls._instance = None

    def __init__(self):
        super().__init__(
            None,
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint,
        )
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(HoverTip.reset_instance)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

        self._label = QLabel(self)
        self._label.setStyleSheet(
            "color: #ffffff; background: transparent; font-size: 12px;"
        )
        self._label.setWordWrap(False)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 8, 14, 9)
        lay.addWidget(self._label)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = self.rect().adjusted(0, 0, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, 8, 8)
        p.fillPath(path, QColor(30, 36, 48, 240))
        p.setPen(QPen(QColor(255, 255, 255, 30), 1))
        p.drawPath(path)
        p.end()

    def show_at(self, text, anchor: QPoint):
        """anchor 是按钮底部中心的全局坐标"""
        if not text:
            return
        self._label.setText(text)
        self.adjustSize()

        w, h = self.width(), self.height()
        x = anchor.x() - w // 2
        y = anchor.y() + 4

        screen = QApplication.screenAt(anchor) or QApplication.primaryScreen()
        avail = screen.availableGeometry()

        if x + w > avail.right():
            x = avail.right() - w - 4
        if x < avail.left():
            x = avail.left() + 4
        if y + h > avail.bottom():
            y = anchor.y() - h - 8  # 翻到上方

        self.move(x, y)
        self.show()
        self.raise_()


# ==================== 事件过滤器 ====================
class _HoverFilter(QObject):
    def __init__(self, widget, text):
        super().__init__(widget)
        self._widget = widget
        self._text = text
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(400)
        self._timer.timeout.connect(self._show_tip)

    def eventFilter(self, obj, event):
        try:
            if obj is self._widget:
                t = event.type()
                if t == QEvent.Enter:
                    self._timer.start()
                elif t in (QEvent.Leave, QEvent.MouseButtonPress,
                           QEvent.Hide, QEvent.Destroy):
                    self._timer.stop()
                    HoverTip.safe_hide()
        except RuntimeError:
            # 控件或提示窗已随退出销毁
            self._timer.stop()
            HoverTip.reset_instance()
        return False

    def _show_tip(self):
        try:
            w = self._widget
            if not w.isVisible():
                return
            # 鼠标可能已经移走，再确认一次
            global_pos = QCursor.pos()
            local = w.mapFromGlobal(global_pos)
            if not w.rect().contains(local):
                return
            anchor = w.mapToGlobal(QPoint(w.width() // 2, w.height()))
            HoverTip.instance().show_at(self._text, anchor)
        except RuntimeError:
            self._timer.stop()
            HoverTip.reset_instance()


# ==================== 对外接口 ====================
def attach_hover_tip(widget, text: str):
    """给任意 widget 绑定悬浮提示；会清空系统 setToolTip"""
    widget.setToolTip("")
    f = _HoverFilter(widget, text)
    widget.installEventFilter(f)
    widget._hover_tip_filter = f  # 防止被 GC