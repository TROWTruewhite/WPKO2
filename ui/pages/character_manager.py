# -*- coding: utf-8 -*-
"""角色管理页（CHA Tab）：列表 + 详情 + 导入 / 导出 / 筛选 + 板子引用检查"""

import copy
import json

from PySide6.QtCore import (
    Qt, Signal, QRect, QRectF, QSize, QPoint, QTimer,
)
from PySide6.QtWidgets import (
    QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QScrollArea, QTextBrowser, QFrame, QMenu, QDialog,
    QSizePolicy, QFileDialog,
)
from PySide6.QtGui import (
    QColor, QPainter, QPainterPath, QFont, QFontMetrics, QPen,
)

from common.character_utils import (
    snapshot_character, same_character, same_character_full,
)
from common.logger import get_logger, safe_slot
from ..constants import TAG_DEFS, TAG_COLORS, SCROLL_STYLE
from .. import theme
from common.i18n import tr, tag_name
from ..widgets import (
    FlowLayout, ActionIconButton, ConfirmDialog, CharacterEditorDialog,
    OptionPickerDialog, MessageDialog, FilterSortDialog,
)
log = get_logger(__name__)


# ==================== 角色列表 ====================
class CharacterListWidget(QWidget):
    itemClicked = Signal(int)

    def __init__(self, font_family, parent=None):
        super().__init__(parent)
        self._font_family = font_family
        self._characters = []
        self._visible = []
        self._sort_rule = None
        self._filter_tags = set()
        self._current = -1
        self._hover = -1
        self._item_h = theme.ITEM_HEIGHT
        self._gap = theme.ITEM_GAP
        self.setMouseTracking(True)
        self.setStyleSheet("background: transparent;")
        
    def set_sort(self, rule):
        self._sort_rule = rule
        self._refresh_visible()

    def set_characters(self, characters):
        self._characters = characters
        if self._current >= len(characters):
            self._current = len(characters) - 1
        self._refresh_visible()

    def set_filter(self, tags):
        self._filter_tags = set(tags)
        self._refresh_visible()

    def filter_tags(self):
        return set(self._filter_tags)

    def current_index(self):
        return self._current

    def set_current(self, idx):
        if -1 <= idx < len(self._characters):
            self._current = idx
            self.update()

    def _refresh_visible(self):
        if not self._filter_tags:
            visible = list(range(len(self._characters)))
        else:
            visible = [
                i for i, c in enumerate(self._characters)
                if self._filter_tags & set(c.get("tags", []))
            ]

        if self._sort_rule:
            key = self._sort_key(self._sort_rule.get("field"))
            visible.sort(
                key=key,
                reverse=bool(self._sort_rule.get("reverse")),
            )

        self._visible = visible
        # 当前选中项被筛选隐藏时，自动落到第一个可见项（没有则为 -1）
        if self._current not in visible:
            self._current = visible[0] if visible else -1
        self._update_min_size()
        self.update()

    def _sort_key(self, field):
        if field == "name":
            return lambda i: (self._characters[i].get("name") or "")
        if field == "camp":
            return lambda i: (self._characters[i].get("camp") or "")
        if field == "tag_count":
            return lambda i: len(self._characters[i].get("tags", []))
        return lambda i: i

    def _content_height(self):
        n = len(self._visible)
        return n * self._item_h + max(0, n - 1) * self._gap

    def sizeHint(self):
        return QSize(200, max(self._content_height(), 100))

    def _update_min_size(self):
        h = max(self._content_height(), 100)
        self.setMinimumHeight(h)
        self.updateGeometry()

    def _layout_rects(self):
        rects = []
        y = 0
        for _ in self._visible:
            rects.append(QRect(0, y, self.width(), self._item_h))
            y += self._item_h + self._gap
        return rects

    def _index_at(self, pos):
        for vi, rect in enumerate(self._layout_rects()):
            if rect.contains(pos):
                return self._visible[vi]
        return -1

    def _paint_empty_hint(self, p):
        f = QFont(self._font_family)
        f.setPixelSize(12)
        p.setFont(f)
        p.setPen(QColor("#909098"))
        text = (tr("list_no_match")
                if (self._filter_tags and self._characters)
                else tr("list_empty"))
        p.drawText(self.rect().adjusted(8, 12, -8, -12),
                   Qt.AlignCenter | Qt.TextWordWrap, text)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)

        if not self._visible:
            self._paint_empty_hint(p)
            p.end()
            return

        for vi, rect in enumerate(self._layout_rects()):
            orig_i = self._visible[vi]
            char = self._characters[orig_i]
            selected = (orig_i == self._current)
            hovered = (orig_i == self._hover)
            tags = char.get("tags", []) or []

            if selected:
                bg = QColor(theme.ACCENT_SOFT)
                border = QColor(theme.ACCENT)
                name_color = QColor(theme.INK)
                camp_color = QColor(theme.ACCENT_DARK)
            elif hovered:
                bg = QColor(theme.ACCENT_HOVER)
                border = QColor(91, 141, 239, 120)
                name_color = QColor(theme.INK)
                camp_color = QColor(theme.MUTED)
            else:
                bg = QColor(theme.CARD_BG)
                border = QColor(0, 0, 0, 15)
                name_color = QColor(theme.INK)
                camp_color = QColor(theme.MUTED)

            p.setPen(QPen(border, 1))
            p.setBrush(bg)
            p.drawRoundedRect(
                QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5),
                theme.ITEM_RADIUS, theme.ITEM_RADIUS,
            )

            f = QFont(self._font_family)
            f.setWeight(QFont.Bold)
            f.setPixelSize(14)
            fm_name = QFontMetrics(f)
            name_rect = rect.adjusted(16, 8, -16, -rect.height() // 2 + 4)
            elided = fm_name.elidedText(
                char["name"], Qt.ElideRight, max(0, name_rect.width())
            )
            p.setFont(f)
            p.setPen(name_color)
            p.drawText(name_rect, Qt.AlignLeft | Qt.AlignVCenter, elided)

            f2 = QFont(self._font_family)
            f2.setPixelSize(12)
            fm_camp = QFontMetrics(f2)
            camp_rect = rect.adjusted(16, rect.height() // 2, -16, -8)

            dot_size = 6
            dot_gap = 3
            show_tags = tags[:6]
            dots_w = 0
            if show_tags:
                dots_w = (len(show_tags) * dot_size
                          + (len(show_tags) - 1) * dot_gap)

            camp_avail_w = max(
                0, camp_rect.width() - (dots_w + 12 if dots_w else 0)
            )
            camp_text = fm_camp.elidedText(
                char["camp"], Qt.ElideRight, camp_avail_w
            )
            p.setFont(f2)
            p.setPen(camp_color)
            p.drawText(camp_rect, Qt.AlignLeft | Qt.AlignVCenter, camp_text)

            if show_tags:
                x = rect.right() - 16 - dots_w
                y = camp_rect.center().y() - dot_size // 2
                for tag_id in show_tags:
                    color = QColor(TAG_COLORS.get(tag_id, "#999999"))
                    p.setBrush(color)
                    p.setPen(QPen(QColor(255, 255, 255), 1))
                    p.drawEllipse(x, y, dot_size, dot_size)
                    x += dot_size + dot_gap

        p.end()

    def mouseMoveEvent(self, event):
        idx = self._index_at(event.position().toPoint())
        if idx != self._hover:
            self._hover = idx
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self._hover = -1
        self.update()
        super().leaveEvent(event)

    def wheelEvent(self, event):
        parent = self.parentWidget()
        while parent is not None and not isinstance(parent, QScrollArea):
            parent = parent.parentWidget()
        if parent is not None:
            bar = parent.verticalScrollBar()
            if bar is not None and bar.maximum() > 0:
                delta = event.angleDelta().y()
                bar.setValue(bar.value() - delta // 2)
                event.accept()
                return
        super().wheelEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            idx = self._index_at(event.position().toPoint())
            if 0 <= idx < len(self._characters):
                if idx != self._current:
                    self._current = idx
                    self.update()
                self.itemClicked.emit(idx)
        super().mouseReleaseEvent(event)


# ==================== 角色详情 ====================
class CharacterDetailPanel(QWidget):
    HEADER_MAX_H = 100  # 简略信息区最大高度，确保不超过页面约 1/3

    def __init__(self, font_family, parent=None):
        super().__init__(parent)
        self._font_family = font_family
        self._current_char = None
        self._tags = []
        self.setStyleSheet("background: transparent;")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(*theme.DETAIL_MARGINS)
        outer.setSpacing(0)

        card = QFrame()
        card.setObjectName("uiCard")
        card.setStyleSheet(theme.CARD_QSS)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(*theme.DETAIL_CARD_MARGINS)
        lay.setSpacing(10)
        outer.addWidget(card)

        self._header_scroll = QScrollArea()
        self._header_scroll.setWidgetResizable(True)
        self._header_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._header_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._header_scroll.setFrameShape(QFrame.NoFrame)
        self._header_scroll.setStyleSheet(SCROLL_STYLE)
        self._header_scroll.setMaximumHeight(self.HEADER_MAX_H)
        self._header_scroll.setSizePolicy(
            QSizePolicy.Preferred, QSizePolicy.Maximum
        )

        header = QWidget()
        header.setStyleSheet("background: transparent;")
        header.setMinimumWidth(0)
        header.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred
        )
        header_lay = QVBoxLayout(header)
        header_lay.setContentsMargins(0, 0, 8, 0)
        header_lay.setSpacing(6)

        self._title = QLabel()
        self._title.setWordWrap(True)
        self._title.setMinimumWidth(0)
        self._title.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred
        )
        self._title.setStyleSheet(theme.TITLE_QSS)
        header_lay.addWidget(self._title)

        self._camp = QLabel()
        self._camp.setMinimumWidth(0)
        self._camp.setWordWrap(True)
        self._camp.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred
        )
        self._camp.setStyleSheet(theme.SUBTITLE_QSS)
        header_lay.addWidget(self._camp)

        self._tags_area = QWidget()
        self._tags_area.setStyleSheet("background: transparent;")
        self._tags_area.setMinimumWidth(0)
        self._tags_area.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred
        )
        self._tags_layout = FlowLayout(
            self._tags_area, margin=0, hspacing=6, vspacing=6
        )
        header_lay.addWidget(self._tags_area)

        header_lay.addStretch(1)
        self._header_scroll.setWidget(header)
        lay.addWidget(self._header_scroll)

        divider = QWidget()
        divider.setFixedHeight(1)
        divider.setStyleSheet(theme.SOFT_DIVIDER_QSS)
        lay.addWidget(divider)

        self._desc = QTextBrowser()
        self._desc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._desc.setLineWrapMode(QTextBrowser.WidgetWidth)
        self._desc.setMinimumWidth(0)
        self._desc.setMinimumHeight(120)
        self._desc.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Expanding
        )
        self._desc.setOpenExternalLinks(False)
        self._desc.setFrameShape(QFrame.NoFrame)
        self._desc.setStyleSheet(f"""
            QTextBrowser {{
                background: transparent;
                border: none;
                color: #3a3d44;
                font-family: "{font_family}";
                font-size: 15px;
            }}
            QTextBrowser QScrollBar:vertical {{
                background: transparent;
                width: 8px;
                margin: 4px 2px 4px 0px;
                border-radius: 4px;
            }}
            QTextBrowser QScrollBar::handle:vertical {{
                background: rgba(0, 0, 0, 45);
                border-radius: 4px;
                min-height: 24px;
            }}
            QTextBrowser QScrollBar::handle:vertical:hover {{
                background: rgba(0, 0, 0, 85);
            }}
            QTextBrowser QScrollBar::add-line:vertical,
            QTextBrowser QScrollBar::sub-line:vertical {{
                height: 0;
            }}
            QTextBrowser QScrollBar::add-page:vertical,
            QTextBrowser QScrollBar::sub-page:vertical {{
                background: transparent;
            }}
            QTextBrowser QScrollBar:horizontal {{
                height: 0px;
                background: transparent;
            }}
        """)
        lay.addWidget(self._desc, 1)

    def _fit_header_height(self):
        """按真实内容高度收缩简略信息区，避免内容下方留白。"""
        scroll = self._header_scroll
        inner = scroll.widget()
        vp_w = scroll.viewport().width()
        if inner is not None and vp_w > 0:
            h = inner.heightForWidth(vp_w)
        elif inner is not None:
            h = inner.sizeHint().height()
        else:
            h = 0
        if h < 0:
            h = inner.sizeHint().height() if inner is not None else 0
        scroll.setMaximumHeight(max(0, min(h, self.HEADER_MAX_H)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_header_height()

    def set_character(self, char):
        self._current_char = char
        if char is None:
            self._tags = []
            self._title.setText(tr("no_character_title"))
            self._camp.setText("")
            self._desc.setPlainText(tr("no_character_desc"))
        else:
            self._tags = list(char.get("tags", []))
            self._title.setText(char["name"])
            self._camp.setText(f"{tr('camp_label')}  ·  {char['camp']}")
            self._desc.setPlainText(char.get("desc", ""))
        self._rebuild_tags()
        # 延迟到布局完成后重算，确保用当前真实视口宽度，避免头部偏矮出现滚轮
        QTimer.singleShot(0, self._fit_header_height)

    def _rebuild_tags(self):
        while self._tags_layout.count():
            item = self._tags_layout.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()
        for tag_id in self._tags:
            self._tags_layout.addWidget(self._make_tag_chip(tag_id))
        self._tags_area.updateGeometry()

    def _make_tag_chip(self, tag_id):
        color = QColor(TAG_COLORS.get(tag_id, "#999999"))
        label = QLabel(tag_name(tag_id))
        label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        label.setStyleSheet(f"""
            QLabel {{
                background: rgba({color.red()}, {color.green()}, {color.blue()}, 40);
                color: {color.name()};
                border-radius: 10px;
                padding: 2px 10px;
                font-size: 12px;
                font-weight: bold;
            }}
        """)
        return label


# ==================== 页面 ====================
class CharacterManagerPage(QWidget):
    data_changed = Signal()
    DIVIDER_W = 1

    def __init__(self, font_family, parent=None, characters=None):
        super().__init__(parent)
        self._font_family = font_family
        self._characters = [snapshot_character(c)
                            for c in (characters or [])]
        self._filter_tags = set()
        self._sort_rule = None          # ← 只加这一行
        self._boards_provider = None
        self._boards_updater = None
        self.setStyleSheet("background: transparent;")
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

        log.info("CharacterManagerPage 构造（%d 个角色）",
                 len(self._characters))

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._left_wrap = QWidget()
        self._left_wrap.setStyleSheet("background: transparent;")
        self._left_wrap.setMinimumWidth(0)
        self._left_wrap.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred
        )
        left_layout = QHBoxLayout(self._left_wrap)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)

        left_bar = QWidget()
        left_bar.setFixedWidth(56)
        left_bar.setStyleSheet("background: transparent;")
        bar_lay = QVBoxLayout(left_bar)
        bar_lay.setContentsMargins(8, 12, 8, 12)
        bar_lay.setSpacing(6)

        self._btn_add = ActionIconButton("add", tr("action_add"))
        self._btn_edit = ActionIconButton("edit", tr("action_edit"))
        self._btn_delete = ActionIconButton("delete", tr("action_delete"))
        self._btn_import = ActionIconButton("import", tr("action_import"))
        self._btn_export = ActionIconButton("export", tr("action_export"))
        self._btn_filter = ActionIconButton("filter", tr("action_filter"))

        self._btn_add.clicked.connect(self._on_add)
        self._btn_edit.clicked.connect(self._on_edit)
        self._btn_delete.clicked.connect(self._on_delete)
        self._btn_import.clicked.connect(self._on_import)
        self._btn_export.clicked.connect(self._on_export)
        self._btn_filter.clicked.connect(self._on_filter)

        bar_lay.addStretch(1)
        bar_lay.addWidget(self._btn_add)
        bar_lay.addStretch(1)
        bar_lay.addWidget(self._btn_edit)
        bar_lay.addStretch(1)
        bar_lay.addWidget(self._btn_delete)
        bar_lay.addStretch(1)
        bar_lay.addWidget(self._btn_import)
        bar_lay.addStretch(1)
        bar_lay.addWidget(self._btn_export)
        bar_lay.addStretch(1)
        bar_lay.addWidget(self._btn_filter)
        bar_lay.addStretch(1)
        left_layout.addWidget(left_bar)

        list_wrap = QWidget()
        list_wrap.setStyleSheet("background: transparent;")
        list_wrap.setMinimumWidth(0)
        list_lay = QVBoxLayout(list_wrap)
        list_lay.setContentsMargins(4, 12, 8, 12)
        list_lay.setSpacing(8)

        self._count_label = QLabel()
        self._count_label.setStyleSheet(
            "color: #6a6d74; font-size: 12px; background: transparent;"
        )
        list_lay.addWidget(self._count_label)

        self._list = CharacterListWidget(font_family)
        self._sync_list()
        self._list.itemClicked.connect(self._on_select)
        self._list.setMinimumWidth(0)
        self._list.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred
        )

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._scroll.setFrameShape(QScrollArea.NoFrame)
        self._scroll.setWidget(self._list)
        self._scroll.setStyleSheet(SCROLL_STYLE)
        self._scroll.setMinimumWidth(0)
        list_lay.addWidget(self._scroll, 1)
        left_layout.addWidget(list_wrap, 1)

        self._divider = QWidget()
        self._divider.setFixedWidth(self.DIVIDER_W)
        self._divider.setStyleSheet("background: rgba(0, 0, 0, 30);")

        self._detail = CharacterDetailPanel(font_family)
        self._detail.setMinimumWidth(0)
        self._detail.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred
        )

        root.addWidget(self._left_wrap, 2)
        root.addWidget(self._divider, 0)
        root.addWidget(self._detail, 3)

        if self._characters:
            self._list.set_current(0)
            self._detail.set_character(self._characters[0])
        else:
            self._detail.set_character(None)

    # ---------- 外部注入 ----------
    def set_boards_provider(self, provider):
        self._boards_provider = provider

    def set_boards_updater(self, updater):
        self._boards_updater = updater

    def _sync_list(self):
        self._list.set_characters(self._characters)
        self._count_label.setText(
            tr("character_count_summary", n=len(self._characters)))

    # ---------- 引用检查 ----------
    def _get_board_usage(self, char):
        if self._boards_provider is None:
            return []
        try:
            boards = self._boards_provider() or []
        except Exception:
            log.exception("获取板子列表失败")
            return []
        hits = []
        for b in boards:
            for r in b.get("roles", []):
                role = r.get("role") if isinstance(r, dict) else None
                if isinstance(role, dict) and same_character(role, char):
                    hits.append(b.get("name", "?"))
                    break
        return hits

    def _delete_boards_with_char(self, char):
        """删除所有引用该角色的板子"""
        if self._boards_updater is None or self._boards_provider is None:
            return 0
        boards = list(self._boards_provider() or [])
        new_boards = []
        removed = 0
        for b in boards:
            hit = False
            for r in b.get("roles", []) or []:
                role = r.get("role") if isinstance(r, dict) else None
                if isinstance(role, dict) and same_character(role, char):
                    hit = True
                    break
            if hit:
                removed += 1
                continue
            new_boards.append(b)
        if removed:
            self._boards_updater(new_boards)
            log.info("删除角色时连带删除 %d 个板子", removed)
        return removed

    def _replace_role_in_boards(self, old_char, new_char):
        """同步角色基础信息到板子引用；已加入板子的特性参数保持原样"""
        if self._boards_updater is None or self._boards_provider is None:
            return
        boards = list(self._boards_provider() or [])
        changed = False
        for b in boards:
            for r in b.get("roles", []):
                role = r.get("role") if isinstance(r, dict) else None
                if isinstance(role, dict) and same_character(role, old_char):
                    updated = snapshot_character(new_char)
                    # 已经加入板子的角色特性不随角色默认值同步修改
                    updated["params"] = copy.deepcopy(
                        role.get("params") if isinstance(
                            role.get("params"), dict) else {})
                    r["role"] = updated
                    changed = True
        if changed:
            self._boards_updater(boards)
            log.info("板子引用更新: %s", new_char.get("name", ""))

    def _remove_role_from_boards(self, char):
        if self._boards_updater is None or self._boards_provider is None:
            return
        boards = list(self._boards_provider() or [])
        new_boards = []
        changed = False
        removed_boards = 0
        for b in boards:
            roles = b.get("roles", []) or []
            kept = []
            for r in roles:
                role = r.get("role") if isinstance(r, dict) else None
                if isinstance(role, dict) and same_character(role, char):
                    changed = True
                    continue
                kept.append(r)
            if len(kept) != len(roles):
                if not kept:
                    removed_boards += 1
                    continue
                b["roles"] = kept
            new_boards.append(b)
        if changed:
            self._boards_updater(new_boards)
            log.info("板子引用清理：%d 个板子保留，%d 个空板子被删除",
                     len(new_boards), removed_boards)

    # ---------- 选中 ----------
    @safe_slot
    def _on_select(self, idx):
        if 0 <= idx < len(self._characters):
            self._detail.set_character(self._characters[idx])

    # ---------- 添加 ----------
    @safe_slot
    def _on_add(self):
        dialog = CharacterEditorDialog(
            self, self._font_family, character=None, is_new=True
        )
        if dialog.exec() != QDialog.Accepted:
            return
        new_char = dialog.get_character()
        if new_char is None:
            return
        new_char = snapshot_character(new_char)
        self._characters.append(new_char)
        self._sync_list()
        new_idx = len(self._characters) - 1
        self._list.set_current(new_idx)
        self._detail.set_character(new_char)
        QTimer.singleShot(
            0,
            lambda: self._scroll.verticalScrollBar().setValue(
                self._scroll.verticalScrollBar().maximum()
            ),
        )
        log.info("新增角色: %s", new_char["name"])
        self.data_changed.emit()

    # ---------- 编辑 ----------
    @safe_slot
    def _on_edit(self):
        idx = self._list.current_index()
        if not (0 <= idx < len(self._characters)):
            return
        old = self._characters[idx]
        dialog = CharacterEditorDialog(
            self, self._font_family,
            character=old, is_new=False,
        )
        if dialog.exec() != QDialog.Accepted:
            return
        updated = dialog.get_character()
        if updated is None:
            return
        updated = snapshot_character(updated)

        # 内容没变，直接返回（包含角色特性参数）
        if same_character_full(old, updated):
            log.debug("角色内容未变化")
            return

        # 只改了默认特性：仅更新角色库，不同步到已加入的板子
        if same_character(old, updated):
            self._characters[idx] = updated
            self._sync_list()
            self._list.set_current(idx)
            self._detail.set_character(updated)
            log.info("编辑角色默认特性: %s", updated["name"])
            self.data_changed.emit()
            return

        usage = self._get_board_usage(old)
        if usage:
            boards_text = "\n".join(f"· {n}" for n in usage)
            ok = ConfirmDialog.ask(
                self,
                tr("edit_with_boards_title"),
                tr("edit_with_boards_message",
                   name=old["name"],
                   count=len(usage),
                   boards=boards_text),
                confirm_text=tr("editor_save"),
            )
            if not ok:
                return
            self._characters[idx] = updated
            self._replace_role_in_boards(old, updated)
        else:
            self._characters[idx] = updated

        self._sync_list()
        self._list.set_current(idx)
        self._detail.set_character(updated)
        log.info("编辑角色: %s", updated["name"])
        self.data_changed.emit()

    # ---------- 删除 ----------
    @safe_slot
    def _on_delete(self):
        idx = self._list.current_index()
        if not (0 <= idx < len(self._characters)):
            return
        char = self._characters[idx]
        usage = self._get_board_usage(char)

        if usage:
            boards_text = "\n".join(f"· {n}" for n in usage)
            ok = ConfirmDialog.ask(
                self,
                tr("delete_with_boards_title"),
                tr("delete_with_boards_message",
                   name=char["name"],
                   count=len(usage),
                   boards=boards_text),
                confirm_text=tr("delete_with_boards_confirm"),
                cancel_text=tr("delete_with_boards_cancel"),
                danger=True,
            )
            if not ok:
                return
            self._delete_boards_with_char(char)
        else:
            ok = ConfirmDialog.ask(
                self,
                tr("delete_title"),
                tr("delete_message", name=char["name"]),
                confirm_text=tr("delete_confirm"),
                danger=True,
            )
            if not ok:
                return

        self._characters.pop(idx)
        self._sync_list()
        if self._characters:
            new_idx = min(idx, len(self._characters) - 1)
            self._list.set_current(new_idx)
            self._detail.set_character(self._characters[new_idx])
        else:
            self._list.set_current(-1)
            self._detail.set_character(None)
        log.info("删除角色: %s", char["name"])
        self.data_changed.emit()

    # ---------- 导入 ----------
    @safe_slot
    def _on_import(self):
        log.info("进入导入流程")
        mode = OptionPickerDialog.pick_single(
            self,
            tr("action_import"),
            [
                ("append", tr("import_append")),
                ("replace", tr("import_replace")),
            ],
        )
        if mode is None:
            return
        replace_mode = (mode == "replace")

        path, _ = QFileDialog.getOpenFileName(
            self, tr("import_dialog_title"), "",
            "JSON (*.json);;All Files (*)",
        )
        if not path:
            return
        log.info("导入文件: %s", path)

        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            log.error("读取导入文件失败: %s", e)
            MessageDialog.show_warning(self, tr("import_error"), str(e))
            return

        if isinstance(data, dict):
            items = data.get("characters", [])
        elif isinstance(data, list):
            items = data
        else:
            items = []

        valid_tag_ids = {t["id"] for t in TAG_DEFS}
        valid_items = []
        for item in items:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "")).strip()
            if not name:
                continue
            # 透传 id / abilities / params / meta，导入不丢模组字段
            payload = dict(item)
            payload.update({
                "name": name,
                "camp": str(item.get("camp", "")).strip()
                        or tr("new_character_camp"),
                "desc": str(item.get("desc", "")).strip(),
                "tags": [t for t in item.get("tags", [])
                         if isinstance(t, str) and t in valid_tag_ids],
            })
            char = snapshot_character(payload)
            valid_items.append(char)

        if not valid_items:
            # 空文件 / 无合法角色时不能进入替换流程，否则会清空现有角色
            MessageDialog.show_info(
                self, tr("action_import"), tr("import_ok", n=0))
            return

        if (replace_mode and self._characters
                and not ConfirmDialog.ask(
                    self,
                    tr("import_replace_confirm_title"),
                    tr("import_replace_confirm_msg",
                       n=len(valid_items), m=len(self._characters)),
                    confirm_text=tr("import_replace_confirm"),
                    danger=True,
                )):
            log.info("用户取消替换导入角色")
            return

        if replace_mode:
            self._characters = list(valid_items)
            added = len(valid_items)
            skipped = 0
            self._sync_list()
            if self._characters:
                self._list.set_current(0)
                self._detail.set_character(self._characters[0])
            else:
                self._list.set_current(-1)
                self._detail.set_character(None)
            scroll_to = 0
        else:
            existing = self._characters
            added = 0
            skipped = 0
            start = len(self._characters)
            for char in valid_items:
                if any(same_character(char, e) for e in existing):
                    skipped += 1
                    continue
                existing.append(char)
                added += 1
            if added:
                self._sync_list()
                self._list.set_current(start)
                self._detail.set_character(self._characters[start])
            scroll_to = "max"

        self.data_changed.emit()

        def _do_scroll():
            bar = self._scroll.verticalScrollBar()
            bar.setValue(bar.maximum() if scroll_to == "max" else 0)
        QTimer.singleShot(0, _do_scroll)

        log.info("导入完成：新增 %d 条，跳过重复 %d 条",
                 added, skipped)
        msg = tr("import_ok", n=added)
        if skipped:
            msg += "\n" + tr("import_skipped", n=skipped)
        MessageDialog.show_info(self, tr("action_import"), msg)

    # ---------- 导出 ----------
    @safe_slot
    def _on_export(self):
        log.info("进入导出流程")
        scope = OptionPickerDialog.pick_single(
            self,
            tr("action_export"),
            [
                ("current", tr("export_current")),
                ("all", tr("export_all")),
            ],
        )
        if scope is None:
            return

        if scope == "current":
            idx = self._list.current_index()
            if not (0 <= idx < len(self._characters)):
                MessageDialog.show_info(
                    self, tr("action_export"), tr("export_no_selection")
                )
                return
            data = [self._characters[idx]]
            default_name = f"{self._characters[idx]['name']}.json"
        else:
            data = self._characters
            default_name = "characters.json"

        path, _ = QFileDialog.getSaveFileName(
            self, tr("export_dialog_title"), default_name,
            "JSON (*.json);;All Files (*)",
        )
        if not path:
            return

        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except OSError as e:
            log.error("写入导出文件失败: %s", e)
            MessageDialog.show_warning(self, tr("export_error"), str(e))
            return

        log.info("导出完成: %s（%d 条）", path, len(data))
        MessageDialog.show_info(
            self, tr("action_export"), tr("export_ok", path=path)
        )

    # ---------- 筛选 ----------
    @safe_slot
    def _on_filter(self):
        from ..constants import CHARACTER_SORT_FIELDS

        log.debug("打开筛选与排序浮窗（tags=%s, sort=%s）",
                  self._filter_tags, self._sort_rule)

        tag_options = [(t["id"], tag_name(t["id"])) for t in TAG_DEFS]
        sort_fields = [
            {"id": f["id"], "label": tr(f["label_key"])}
            for f in CHARACTER_SORT_FIELDS
        ]

        dlg = FilterSortDialog(
            self,
            tr("filter_sort_title"),
            tag_options,
            sort_fields,
            checked_tags=self._filter_tags,
            sort_rule=self._sort_rule,
        )
        if dlg.exec() != QDialog.Accepted:
            log.debug("筛选与排序被取消")
            return

        tags, rule = dlg.get_result()
        self._filter_tags = tags
        self._sort_rule = rule
        self._list.set_filter(self._filter_tags)
        self._list.set_sort(self._sort_rule)

        log.info("筛选=%s, 排序=%s", self._filter_tags, self._sort_rule)

        cur = self._list.current_index()
        if cur == -1:
            self._detail.set_character(None)
        else:
            self._detail.set_character(self._characters[cur])

    @safe_slot
    def add_characters_from_import(self, characters):
        """
        外部（CON 导入板子时）推送新角色进来。
        自动去重，返回实际新增的数量。
        """
        if not characters:
            return 0
        existing = self._characters
        added = 0
        for c in characters:
            c = snapshot_character(c)
            if not c.get("name"):
                continue
            if any(same_character(c, e) for e in existing):
                continue
            existing.append(c)
            added += 1
        if added:
            self._sync_list()
            # 选中最后新增的一个
            self._list.set_current(len(self._characters) - 1)
            self._detail.set_character(self._characters[-1])
            log.info("从板子导入新增角色 %d 个", added)
            self.data_changed.emit()
        return added

    def get_characters(self):
        return copy.deepcopy(self._characters)