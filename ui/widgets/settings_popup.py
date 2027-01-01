# -*- coding: utf-8 -*-
"""
设置浮窗（卡片式）

按类别分为四个页面：
    外观       — 颜色主题（白天 / 黑夜 / 跟随系统）、语言
    通用       — 退出前确认
    窗口       — 窗口置顶、启动时最大化、记住窗口大小与位置
    录制与回放 — FFmpeg 路径、录制保存位置、回放默认设置

依赖：
    ..constants     → BTN_PRIMARY_QSS, BTN_SECONDARY_QSS, LINE_EDIT_QSS
    .modal_overlay  → _ModalOverlay
    .check_box      → ToggleSwitch
    .number_stepper → FloatStepper
"""

import os

from PySide6.QtCore import Qt, Signal, QUrl
from PySide6.QtGui import QFontMetrics, QDesktopServices
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QStackedWidget, QVBoxLayout, QWidget,
)

from common.i18n import tr
from ..constants import BTN_PRIMARY_QSS, BTN_SECONDARY_QSS, SCROLL_STYLE
from .. import theme
from .check_box import ToggleSwitch
from .modal_overlay import _ModalOverlay
from .number_stepper import FloatStepper


class _PathLabel(QLabel):
    """可点击的路径文字：单击打开所在位置"""

    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._clickable = False
        self.setCursor(Qt.ArrowCursor)

    def set_clickable(self, clickable):
        self._clickable = bool(clickable)
        self.setCursor(Qt.PointingHandCursor if self._clickable
                       else Qt.ArrowCursor)

    def mouseReleaseEvent(self, event):
        if (self._clickable and event.button() == Qt.LeftButton
                and self.rect().contains(event.position().toPoint())):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class SettingsPopup(_ModalOverlay):
    """设置按钮打开的模态偏好设置卡片：左侧分类导航 + 右侧设置页"""

    languageChanged = Signal(str)
    optionChanged = Signal(str, object)
    themeChanged = Signal(str)

    NAV_ITEMS = (
        ("appearance", "settings_nav_appearance"),
        ("general", "settings_nav_general"),
        ("window", "settings_nav_window"),
        ("recording", "settings_nav_recording"),
    )

    def __init__(
        self, current_lang="zh", parent=None, *,
        theme_mode="system",
        confirm_exit=True, always_on_top=False,
        start_maximized=False, remember_window=True,
        ffmpeg_path="", record_dir="",
        viewer_auto_next=True, viewer_interval=2.0,
    ):
        self._current = current_lang
        self._theme_mode = str(theme_mode or "system").lower()
        if self._theme_mode not in ("light", "dark", "system"):
            self._theme_mode = "system"
        self._confirm_exit = confirm_exit
        self._always_on_top = always_on_top
        self._start_maximized = start_maximized
        self._remember_window = remember_window
        self._ffmpeg_path = str(ffmpeg_path or "")
        self._record_dir = str(record_dir or "")
        self._viewer_auto_next = bool(viewer_auto_next)
        try:
            self._viewer_interval = float(viewer_interval)
        except (TypeError, ValueError):
            self._viewer_interval = 2.0
        self._viewer_interval = min(10.0, max(0.5, self._viewer_interval))
        self._path_widgets = {}
        self._nav_buttons = {}
        self._theme_buttons = {}
        super().__init__(parent, card_width=820)
        self._card.setFixedSize(820, 580)
        self._build_card_content()

    # ==================== 骨架 ====================
    def _build_card_content(self):
        layout = QVBoxLayout(self._card)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ---------- 标题栏 ----------
        header = QWidget()
        header.setStyleSheet("background: transparent;")
        header_lay = QHBoxLayout(header)
        header_lay.setContentsMargins(28, 18, 24, 14)
        header_lay.setSpacing(8)
        self._title = QLabel(tr("settings_title"))
        self._title.setStyleSheet(theme.TITLE_QSS)
        header_lay.addWidget(self._title)
        header_lay.addStretch(1)
        layout.addWidget(header)
        layout.addWidget(self._make_divider())

        # ---------- 主体：左侧分类 + 右侧页面 ----------
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        nav_wrap = QWidget()
        nav_wrap.setFixedWidth(178)
        nav_wrap.setObjectName("settingsNav")
        nav_wrap.setStyleSheet(f"""
            QWidget#settingsNav {{
                background: {theme.TILE_BG};
                border: none;
            }}
        """)
        nav_lay = QVBoxLayout(nav_wrap)
        nav_lay.setContentsMargins(14, 18, 14, 18)
        nav_lay.setSpacing(6)

        self._stack = QStackedWidget()
        self._stack.setStyleSheet("background: transparent;")

        for key, label_key in self.NAV_ITEMS:
            btn = QPushButton(tr(label_key))
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(40)
            btn.setAutoDefault(False)
            btn.setStyleSheet(self._nav_btn_qss())
            btn.clicked.connect(lambda _=False, k=key: self._switch_page(k))
            self._nav_buttons[key] = (btn, label_key)
            nav_lay.addWidget(btn)
            self._stack.addWidget(self._build_page(key))
        nav_lay.addStretch(1)
        body.addWidget(nav_wrap)

        body.addWidget(self._stack, 1)
        layout.addLayout(body, 1)

        # ---------- 底部 ----------
        layout.addWidget(self._make_divider())
        footer = QHBoxLayout()
        footer.setContentsMargins(24, 12, 24, 14)
        footer.addStretch(1)
        self._close_button = QPushButton(tr("about_close"), self._card)
        self._close_button.setCursor(Qt.PointingHandCursor)
        self._close_button.setFixedHeight(40)
        self._close_button.setMinimumWidth(96)
        self._close_button.setAutoDefault(False)
        self._close_button.setStyleSheet(BTN_PRIMARY_QSS)
        self._close_button.clicked.connect(self.accept)
        footer.addWidget(self._close_button)
        layout.addLayout(footer)

        self._switch_page("appearance")
        self._sync_language()
        self._sync_theme()

    def _nav_btn_qss(self):
        return f"""
            QPushButton {{
                background: transparent;
                border: none;
                border-radius: 10px;
                color: {theme.BODY};
                font-size: 13px;
                text-align: left;
                padding: 0 14px;
            }}
            QPushButton:hover {{
                background: rgba(0, 0, 0, 8);
                color: {theme.INK};
            }}
            QPushButton:checked {{
                background: {theme.ACCENT_SOFT};
                color: {theme.ACCENT_DARK};
                font-weight: bold;
            }}
        """

    def _build_page(self, key):
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet(SCROLL_STYLE)

        content = QWidget()
        content.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(content)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.setSpacing(10)

        if key == "appearance":
            self._build_appearance_page(lay)
        elif key == "general":
            self._build_general_page(lay)
        elif key == "window":
            self._build_window_page(lay)
        else:
            self._build_recording_page(lay)

        lay.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll)
        return page

    # ==================== 各分类页面 ====================
    def _build_appearance_page(self, lay):
        lay.addWidget(self._make_section_title("settings_theme_title"))
        theme_hint = QLabel(tr("settings_theme_hint"))
        theme_hint.setWordWrap(True)
        theme_hint.setStyleSheet(theme.SUBTLE_QSS)
        lay.addWidget(theme_hint)

        row = QHBoxLayout()
        row.setSpacing(10)
        for mode, key in (("light", "settings_theme_light"),
                          ("dark", "settings_theme_dark"),
                          ("system", "settings_theme_system")):
            btn = self._make_choice_btn(tr(key))
            btn.clicked.connect(lambda _=False, m=mode: self._set_theme(m))
            self._theme_buttons[mode] = (btn, key)
            row.addWidget(btn)
        row.addStretch(1)
        lay.addLayout(row)

        lay.addSpacing(8)
        lay.addWidget(self._make_divider())
        lay.addSpacing(4)

        lay.addWidget(self._make_section_title("settings_language"))
        lang_row = QHBoxLayout()
        lang_row.setSpacing(10)
        self._btn_zh = self._make_choice_btn("中文")
        self._btn_en = self._make_choice_btn("English")
        self._btn_zh.clicked.connect(lambda: self._set_lang("zh"))
        self._btn_en.clicked.connect(lambda: self._set_lang("en"))
        lang_row.addWidget(self._btn_zh)
        lang_row.addWidget(self._btn_en)
        lang_row.addStretch(1)
        lay.addLayout(lang_row)

    def _build_general_page(self, lay):
        self._confirm_exit_box = self._make_option(
            "confirm_exit", self._confirm_exit
        )
        lay.addWidget(self._confirm_exit_box.parentWidget())

    def _build_window_page(self, lay):
        self._always_on_top_box = self._make_option(
            "always_on_top", self._always_on_top
        )
        self._start_maximized_box = self._make_option(
            "start_maximized", self._start_maximized
        )
        self._remember_window_box = self._make_option(
            "remember_window", self._remember_window
        )
        for box in (self._always_on_top_box,
                    self._start_maximized_box,
                    self._remember_window_box):
            lay.addWidget(box.parentWidget())

    def _build_recording_page(self, lay):
        self._add_path_row(
            lay, "ffmpeg_path", self._ffmpeg_path,
            default_key="settings_ffmpeg_path_default",
            hint_key="settings_ffmpeg_path_hint",
            dialog_title_key="settings_choose_ffmpeg_title",
            mode="file",
        )
        self._add_path_row(
            lay, "record_dir", self._record_dir,
            default_key="settings_record_dir_default",
            hint_key="settings_record_dir_hint",
            dialog_title_key="settings_choose_record_dir_title",
            mode="dir",
        )
        lay.addSpacing(4)
        lay.addWidget(self._make_divider())
        lay.addSpacing(2)
        self._viewer_auto_next_box = self._make_option(
            "viewer_auto_next", self._viewer_auto_next
        )
        lay.addWidget(self._viewer_auto_next_box.parentWidget())
        lay.addWidget(self._make_interval_row())

    # ==================== 通用小组件 ====================
    @staticmethod
    def _make_divider():
        divider = QFrame()
        divider.setFrameShape(QFrame.HLine)
        divider.setFixedHeight(1)
        divider.setStyleSheet("background: rgba(0, 0, 0, 18); border: none;")
        return divider

    def _make_section_title(self, text_key):
        label = QLabel(tr(text_key), self._card)
        label.setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {theme.INK};"
            " background: transparent;"
        )
        return label

    def _make_choice_btn(self, text):
        button = QPushButton(text, self._card)
        button.setCheckable(True)
        button.setFixedHeight(38)
        button.setMinimumWidth(112)
        button.setCursor(Qt.PointingHandCursor)
        button.setAutoDefault(False)
        button.setStyleSheet(f"""
            QPushButton {{
                color: {theme.BODY};
                background: {theme.TILE_BG};
                border: 1px solid rgba(0, 0, 0, 18);
                border-radius: 10px;
                font-size: 13px;
                padding: 0 16px;
            }}
            QPushButton:hover {{
                background: {theme.ACCENT_SOFT};
                border-color: rgba(91, 141, 239, 100);
            }}
            QPushButton:checked {{
                color: #ffffff;
                background: {theme.ACCENT};
                border-color: {theme.ACCENT};
                font-weight: bold;
            }}
        """)
        return button

    def _make_option(self, key, checked):
        row = QWidget(self._card)
        row.setStyleSheet("background: transparent;")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(12)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(2)

        title = QLabel(tr("settings_" + key), row)
        title.setStyleSheet(
            f"font-size: 13px; color: {theme.INK}; background: transparent;"
        )
        hint = QLabel(tr("settings_" + key + "_hint"), row)
        hint.setWordWrap(True)
        hint.setStyleSheet(
            f"font-size: 12px; color: {theme.MUTED}; background: transparent;"
        )
        text_layout.addWidget(title)
        text_layout.addWidget(hint)

        checkbox = ToggleSwitch(checked, row)
        checkbox.setObjectName(key + "CheckBox")
        checkbox.setAccessibleName(tr("settings_" + key))
        checkbox.setChecked(bool(checked))
        checkbox.toggled.connect(
            lambda value, option=key: self.optionChanged.emit(option, value)
        )
        row_layout.addLayout(text_layout, 1)
        row_layout.addWidget(checkbox, 0, Qt.AlignVCenter)
        return checkbox

    # ==================== 路径设置行 ====================
    def _add_path_row(self, layout, key, value, default_key, hint_key,
                      dialog_title_key, mode):
        row = QWidget(self._card)
        row.setStyleSheet("background: transparent;")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(10)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(2)

        title = QLabel(tr("settings_" + key), row)
        title.setStyleSheet(
            f"font-size: 13px; color: {theme.INK}; background: transparent;"
        )
        hint = QLabel(tr(hint_key), row)
        hint.setWordWrap(True)
        hint.setStyleSheet(
            f"font-size: 12px; color: {theme.MUTED}; background: transparent;"
        )
        value_label = _PathLabel(row)
        value_label.clicked.connect(lambda k=key: self._open_path(k))
        text_layout.addWidget(title)
        text_layout.addWidget(hint)
        text_layout.addWidget(value_label)

        choose_btn = QPushButton(tr("settings_browse"), row)
        choose_btn.setCursor(Qt.PointingHandCursor)
        choose_btn.setFixedHeight(34)
        choose_btn.setMinimumWidth(72)
        choose_btn.setAutoDefault(False)
        choose_btn.setStyleSheet(BTN_SECONDARY_QSS)
        choose_btn.clicked.connect(lambda _=False, k=key: self._browse_path(k))

        clear_btn = QPushButton(tr("settings_reset_default"), row)
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.setFixedHeight(34)
        clear_btn.setMinimumWidth(64)
        clear_btn.setAutoDefault(False)
        clear_btn.setStyleSheet(BTN_SECONDARY_QSS)
        clear_btn.clicked.connect(
            lambda _=False, k=key: self._set_path_value(k, "")
        )

        row_layout.addLayout(text_layout, 1)
        row_layout.addWidget(choose_btn, 0, Qt.AlignVCenter)
        row_layout.addWidget(clear_btn, 0, Qt.AlignVCenter)
        layout.addWidget(row)

        self._path_widgets[key] = (
            value_label, clear_btn, default_key, dialog_title_key, mode,
        )
        self._update_path_label(key, value)

    def _update_path_label(self, key, value):
        value_label, clear_btn, default_key, _t, _m = self._path_widgets[key]
        text = str(value or "").strip()
        if text:
            native = os.path.normpath(text)
            metrics = QFontMetrics(value_label.font())
            shown = metrics.elidedText(native, Qt.ElideMiddle, 360)
            value_label.setText(shown)
            exists = os.path.exists(text)
            value_label.set_clickable(exists)
            if exists:
                value_label.setToolTip(
                    f"{native}\n{tr('settings_path_open_hint')}")
                color = theme.ACCENT_DARK
            else:
                value_label.setToolTip(
                    f"{native}\n{tr('settings_path_missing_hint')}")
                color = theme.SUBTLE
            value_label.setStyleSheet(
                f"font-size: 11px; color: {color}; background: transparent;"
            )
            clear_btn.setVisible(True)
        else:
            value_label.setText(tr(default_key))
            value_label.setToolTip("")
            value_label.set_clickable(False)
            value_label.setStyleSheet(
                f"font-size: 11px; color: {theme.SUBTLE};"
                " background: transparent;"
            )
            clear_btn.setVisible(False)

    def _open_path(self, key):
        """打开已配置路径所在的位置（文件打开所在目录，目录直接打开）"""
        raw = self._ffmpeg_path if key == "ffmpeg_path" else self._record_dir
        text = str(raw or "").strip()
        if not text:
            return
        path = os.path.abspath(os.path.expanduser(text))
        if not os.path.exists(path):
            return
        target = os.path.dirname(path) if os.path.isfile(path) else path
        QDesktopServices.openUrl(QUrl.fromLocalFile(target))

    def _set_path_value(self, key, value):
        value = str(value or "").strip()
        if key == "ffmpeg_path":
            self._ffmpeg_path = value
        elif key == "record_dir":
            self._record_dir = value
        self._update_path_label(key, value)
        self.optionChanged.emit(key, value)

    def _browse_path(self, key):
        _label, _clear, _default_key, dialog_title_key, mode = (
            self._path_widgets[key])
        current = self._ffmpeg_path if key == "ffmpeg_path" else self._record_dir
        if mode == "dir":
            start_dir = current if current and os.path.isdir(current) else ""
            path = QFileDialog.getExistingDirectory(
                self, tr(dialog_title_key), start_dir)
        else:
            start_dir = ""
            if current:
                parent_dir = os.path.dirname(current)
                start_dir = parent_dir if os.path.isdir(parent_dir) else ""
            path, _ = QFileDialog.getOpenFileName(
                self, tr(dialog_title_key), start_dir,
                tr("settings_ffmpeg_filter"))
        if path:
            self._set_path_value(key, path)

    # ==================== 回放间隔 ====================
    def _make_interval_row(self):
        row = QWidget(self._card)
        row.setStyleSheet("background: transparent;")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(12)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(2)
        title = QLabel(tr("settings_viewer_interval"), row)
        title.setStyleSheet(
            f"font-size: 13px; color: {theme.INK}; background: transparent;"
        )
        hint = QLabel(tr("settings_viewer_interval_hint"), row)
        hint.setWordWrap(True)
        hint.setStyleSheet(
            f"font-size: 12px; color: {theme.MUTED}; background: transparent;"
        )
        text_layout.addWidget(title)
        text_layout.addWidget(hint)

        stepper = FloatStepper(
            self.font().family(), value=self._viewer_interval,
            minimum=0.5, maximum=10.0, step=0.5, decimals=1, suffix=" s",
        )
        stepper.setEnabled(self._viewer_auto_next_box.isChecked())
        stepper.valueChanged.connect(self._on_interval_changed)
        self._interval_spin = stepper

        self._viewer_auto_next_box.toggled.connect(stepper.setEnabled)

        row_layout.addLayout(text_layout, 1)
        row_layout.addWidget(stepper, 0, Qt.AlignVCenter)
        return row

    def _on_interval_changed(self, value):
        self._viewer_interval = float(round(value, 1))
        self.optionChanged.emit("viewer_interval", self._viewer_interval)

    # ==================== 导航 / 主题 / 语言 ====================
    def _switch_page(self, key):
        keys = [k for k, _ in self.NAV_ITEMS]
        if key not in keys:
            return
        self._stack.setCurrentIndex(keys.index(key))
        for k, (btn, _label) in self._nav_buttons.items():
            btn.setChecked(k == key)

    def _set_theme(self, mode):
        if mode == self._theme_mode:
            return
        self._theme_mode = mode
        self._sync_theme()
        self.themeChanged.emit(mode)
        self.accept()

    def _sync_theme(self):
        for mode, (btn, _key) in self._theme_buttons.items():
            btn.setChecked(mode == self._theme_mode)

    def _set_lang(self, code):
        if self._current == code:
            return
        self._current = code
        self._sync_language()
        self.languageChanged.emit(code)
        self.accept()

    def _sync_language(self):
        self._btn_zh.setChecked(self._current == "zh")
        self._btn_en.setChecked(self._current == "en")
