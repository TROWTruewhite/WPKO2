# -*- coding: utf-8 -*-
"""
现代风格数字步进器：[-] 数字 [+] ，中间数字支持直接输入

用途：
    - 板子编辑器里的角色数量调整
    - 设置 / 回放间隔 / 角色特性等需要"加减数量"的地方

依赖：仅 QtCore / QtWidgets / QtGui，无项目内依赖。
"""

from PySide6.QtCore import Qt, Signal, QEvent, QTimer
from PySide6.QtWidgets import (
    QWidget, QLabel, QPushButton, QHBoxLayout, QLineEdit, QFrame,
)


def _btn_style(side, radius):
    return f"""
        QPushButton {{
            background: #f5f6f8;
            border: 1px solid rgba(0, 0, 0, 15);
            border-{side}: none;
            color: #1a1d24;
            font-size: 16px;
            font-weight: bold;
            {radius}
        }}
        QPushButton:hover {{
            background: #1a1d24;
            color: #ffffff;
        }}
        QPushButton:pressed {{
            background: #0a0d14;
        }}
        QPushButton:disabled {{
            background: #f0f1f3;
            color: #b0b3ba;
        }}
    """


class _NumberInput(QLineEdit):
    """步进器中间输入框：点击即全选，回车/失焦提交"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignCenter)
        self.setFrame(False)
        self.setStyleSheet(f"""
            QLineEdit {{
                background: transparent;
                border: none;
                color: #1a1d24;
                font-size: 14px;
                font-weight: bold;
                padding: 0;
                selection-background-color: #5b8def;
                selection-color: #ffffff;
            }}
            QLineEdit:disabled {{
                color: #b0b3ba;
            }}
        """)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        QTimer.singleShot(0, self.selectAll)


class _StepperMiddle(QFrame):
    """中间数字区外框：与左右按钮拼成统一底色"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("stepperMid")
        self.setFixedHeight(32)
        self.setStyleSheet("""
            QFrame#stepperMid {
                background: #f5f6f8;
                border-top: 1px solid rgba(0, 0, 0, 15);
                border-bottom: 1px solid rgba(0, 0, 0, 15);
            }
            QFrame#stepperMid:disabled {
                background: #f0f1f3;
            }
        """)


class NumberStepper(QWidget):
    """[−] 整数 [+] 步进器，带上下限、禁用态和直接输入"""

    valueChanged = Signal(int)

    def __init__(self, font_family, value=1, minimum=1, maximum=99,
                 parent=None):
        super().__init__(parent)
        self._font_family = font_family
        self._min = int(minimum)
        self._max = int(maximum)
        self._value = max(self._min, min(self._max, int(value)))

        self.setFixedSize(104, 32)
        self.setStyleSheet("background: transparent;")

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # ---- 减号 ----
        self._btn_minus = QPushButton("−")
        self._btn_minus.setCursor(Qt.PointingHandCursor)
        self._btn_minus.setFixedSize(30, 32)
        self._btn_minus.setFocusPolicy(Qt.NoFocus)
        self._btn_minus.setStyleSheet(_btn_style(
            "right",
            "border-top-left-radius: 8px; border-bottom-left-radius: 8px;",
        ))
        self._btn_minus.clicked.connect(lambda: self._step(-1))
        lay.addWidget(self._btn_minus)

        # ---- 数字输入 ----
        self._middle = _StepperMiddle()
        mid_lay = QHBoxLayout(self._middle)
        mid_lay.setContentsMargins(0, 0, 0, 0)
        mid_lay.setSpacing(0)
        self._value_label = _NumberInput()
        self._value_label.setFixedHeight(30)
        f = self._value_label.font()
        f.setFamily(font_family)
        self._value_label.setFont(f)
        self._value_label.editingFinished.connect(self._commit_text)
        mid_lay.addWidget(self._value_label, 1)
        lay.addWidget(self._middle, 1)

        # ---- 加号 ----
        self._btn_plus = QPushButton("+")
        self._btn_plus.setCursor(Qt.PointingHandCursor)
        self._btn_plus.setFixedSize(30, 32)
        self._btn_plus.setFocusPolicy(Qt.NoFocus)
        self._btn_plus.setStyleSheet(_btn_style(
            "left",
            "border-top-right-radius: 8px; border-bottom-right-radius: 8px;",
        ))
        self._btn_plus.clicked.connect(lambda: self._step(1))
        lay.addWidget(self._btn_plus)

        self._value_label.setText(str(self._value))
        self._update_state()

    def _step(self, delta):
        new_val = self._value + delta
        if new_val < self._min or new_val > self._max:
            return
        self._value = new_val
        self._refresh_text()
        self._update_state()
        self.valueChanged.emit(self._value)

    def _refresh_text(self):
        self._value_label.setText(str(self._value))

    def _commit_text(self):
        raw = self._value_label.text().strip()
        try:
            v = int(raw)
        except (TypeError, ValueError):
            self._refresh_text()
            return
        v = max(self._min, min(self._max, v))
        changed = (v != self._value)
        self._value = v
        self._refresh_text()
        self._update_state()
        if changed:
            self.valueChanged.emit(self._value)

    def _update_state(self):
        enabled = self.isEnabled()
        self._btn_minus.setEnabled(enabled and self._value > self._min)
        self._btn_plus.setEnabled(enabled and self._value < self._max)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.EnabledChange:
            self._update_state()

    def value(self):
        return self._value

    def setValue(self, v):
        try:
            v = int(v)
        except (TypeError, ValueError):
            return
        v = max(self._min, min(self._max, v))
        if v != self._value:
            self._value = v
            self._refresh_text()
            self._update_state()
            self.valueChanged.emit(self._value)


class FloatStepper(QWidget):
    """[−] 小数 [+] 步进器，支持小数步长、小数位、后缀和直接输入"""

    valueChanged = Signal(float)

    def __init__(self, font_family, value=1.0, minimum=0.0, maximum=10.0,
                 step=0.5, decimals=1, suffix="", parent=None):
        super().__init__(parent)
        self._font_family = font_family
        self._min = float(minimum)
        self._max = float(maximum)
        self._step_size = float(step)
        self._decimals = int(decimals)
        self._suffix = suffix or ""
        self._value = self._clamp(round(float(value), self._decimals))

        self.setFixedSize(120 if self._suffix else 104, 32)
        self.setStyleSheet("background: transparent;")

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self._btn_minus = QPushButton("−")
        self._btn_minus.setCursor(Qt.PointingHandCursor)
        self._btn_minus.setFixedSize(30, 32)
        self._btn_minus.setFocusPolicy(Qt.NoFocus)
        self._btn_minus.setStyleSheet(_btn_style(
            "right",
            "border-top-left-radius: 8px; border-bottom-left-radius: 8px;",
        ))
        self._btn_minus.clicked.connect(lambda: self._step(-1))
        lay.addWidget(self._btn_minus)

        self._middle = _StepperMiddle()
        mid_lay = QHBoxLayout(self._middle)
        mid_lay.setContentsMargins(0, 0, 0, 0)
        mid_lay.setSpacing(2)

        self._value_label = _NumberInput()
        self._value_label.setFixedHeight(30)
        f = self._value_label.font()
        f.setFamily(font_family)
        self._value_label.setFont(f)
        self._value_label.editingFinished.connect(self._commit_text)
        mid_lay.addWidget(self._value_label, 1)

        self._suffix_label = None
        if self._suffix:
            self._suffix_label = QLabel(self._suffix)
            self._suffix_label.setStyleSheet(
                "color: #6a6d74; font-size: 11px; background: transparent;"
                " padding-right: 2px;"
            )
            mid_lay.addWidget(self._suffix_label, 0, Qt.AlignVCenter)
        lay.addWidget(self._middle, 1)

        self._btn_plus = QPushButton("+")
        self._btn_plus.setCursor(Qt.PointingHandCursor)
        self._btn_plus.setFixedSize(30, 32)
        self._btn_plus.setFocusPolicy(Qt.NoFocus)
        self._btn_plus.setStyleSheet(_btn_style(
            "left",
            "border-top-right-radius: 8px; border-bottom-right-radius: 8px;",
        ))
        self._btn_plus.clicked.connect(lambda: self._step(1))
        lay.addWidget(self._btn_plus)

        self._refresh()

    def _clamp(self, v):
        return max(self._min, min(self._max, v))

    def _refresh_text(self):
        self._value_label.setText(f"{self._value:.{self._decimals}f}")

    def _refresh(self):
        self._refresh_text()
        enabled = self.isEnabled()
        self._btn_minus.setEnabled(enabled and self._value > self._min)
        self._btn_plus.setEnabled(enabled and self._value < self._max)

    def _commit_text(self):
        raw = self._value_label.text().strip().replace(",", ".")
        try:
            v = float(raw)
        except (TypeError, ValueError):
            self._refresh_text()
            return
        v = self._clamp(round(v, self._decimals))
        changed = (v != self._value)
        self._value = v
        self._refresh()
        if changed:
            self.valueChanged.emit(self._value)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.EnabledChange:
            self._refresh()

    def _step(self, direction):
        new_val = self._clamp(
            round(self._value + direction * self._step_size, self._decimals))
        if new_val != self._value:
            self._value = new_val
            self._refresh()
            self.valueChanged.emit(self._value)

    def value(self):
        return self._value

    def setValue(self, v):
        try:
            new_val = self._clamp(round(float(v), self._decimals))
        except (TypeError, ValueError):
            return
        if new_val != self._value:
            self._value = new_val
            self._refresh()
            self.valueChanged.emit(self._value)
