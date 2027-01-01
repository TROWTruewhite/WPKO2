# -*- coding: utf-8 -*-
"""板子管理页（CON Tab）：列表 + 详情 + 导入 / 导出 / 筛选"""

import copy
import json

from PySide6.QtCore import (
    Qt, Signal, QRect, QRectF, QSize, QPoint, QTimer,
)
from PySide6.QtWidgets import (
    QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QScrollArea, QTextBrowser, QFrame, QMenu, QDialog,
    QSizePolicy, QFileDialog, QMessageBox,
)
from PySide6.QtGui import (
    QColor, QPainter, QPainterPath, QFont, QFontMetrics, QPen,
)

from common.character_utils import snapshot_character, same_character
from common.logger import get_logger, safe_slot
from ..constants import (
    SCROLL_STYLE, DEFAULT_BOARDS,
    BOARD_TAG_DEFS, BOARD_TAG_COLORS,
    stars_text,
)
from .. import theme
from common.i18n import tr, board_tag_name
from ..widgets.board_rules_dialog import describe_board_rules
from core.mod_format import normalize_role_overrides
from ..widgets import (
    FlowLayout, ActionIconButton, ConfirmDialog, BoardEditorDialog,
    OptionPickerDialog, MessageDialog, FilterSortDialog,
)

log = get_logger(__name__)


# ==================== 板子列表 ====================
class BoardListWidget(QWidget):
    itemClicked = Signal(int)

    def __init__(self, font_family, parent=None):
        super().__init__(parent)
        self._font_family = font_family
        self._boards = []
        self._visible = []
        self._filter_tags = set()
        self._sort_rule = None
        self._current = -1
        self._hover = -1
        self._item_h = theme.ITEM_HEIGHT
        self._gap = theme.ITEM_GAP
        self.setMouseTracking(True)
        self.setStyleSheet("background: transparent;")

    def set_sort(self, rule):
        self._sort_rule = rule
        self._refresh_visible()

    def _refresh_visible(self):
        if not self._filter_tags:
            visible = list(range(len(self._boards)))
        else:
            visible = [
                i for i, b in enumerate(self._boards)
                if self._filter_tags & set(b.get("tags", []))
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
        def _total(b):
            s = 0
            for r in b.get("roles", []) or []:
                try:
                    s += int(r.get("count", 0))
                except (TypeError, ValueError):
                    pass
            return s

        def _stars(b):
            try:
                return int(b.get("stars", 0) or 0)
            except (TypeError, ValueError):
                return 0

        if field == "name":
            return lambda i: (self._boards[i].get("name") or "")
        if field == "total":
            return lambda i: _total(self._boards[i])
        if field == "tag_count":
            return lambda i: len(self._boards[i].get("tags", []))
        if field == "stars":
            return lambda i: _stars(self._boards[i])
        return lambda i: i

    def set_boards(self, boards):
        self._boards = boards
        if self._current >= len(boards):
            self._current = len(boards) - 1
        self._refresh_visible()

    def set_filter(self, tags):
        self._filter_tags = set(tags)
        self._refresh_visible()

    def filter_tags(self):
        return set(self._filter_tags)

    def current_index(self):
        return self._current

    def set_current(self, idx):
        if -1 <= idx < len(self._boards):
            self._current = idx
            self.update()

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

    def _board_total(self, board):
        total = 0
        for r in board.get("roles", []) or []:
            try:
                total += int(r.get("count", 0))
            except (TypeError, ValueError):
                pass
        return total

    def _paint_empty_hint(self, p):
        f = QFont(self._font_family)
        f.setPixelSize(12)
        p.setFont(f)
        p.setPen(QColor("#909098"))
        text = (tr("list_no_match")
                if (self._filter_tags and self._boards)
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
            board = self._boards[orig_i]
            selected = (orig_i == self._current)
            hovered = (orig_i == self._hover)

            if selected:
                bg = QColor(theme.ACCENT_SOFT)
                border = QColor(theme.ACCENT)
                name_color = QColor(theme.INK)
                sub_color = QColor(theme.ACCENT_DARK)
            elif hovered:
                bg = QColor(theme.ACCENT_HOVER)
                border = QColor(91, 141, 239, 120)
                name_color = QColor(theme.INK)
                sub_color = QColor(theme.MUTED)
            else:
                bg = QColor(theme.CARD_BG)
                border = QColor(0, 0, 0, 15)
                name_color = QColor(theme.INK)
                sub_color = QColor(theme.MUTED)

            p.setPen(QPen(border, 1))
            p.setBrush(bg)
            p.drawRoundedRect(
                QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5),
                theme.ITEM_RADIUS, theme.ITEM_RADIUS,
            )

            # 星级短标签
            try:
                stars_val = int(board.get("stars", 0) or 0)
            except (TypeError, ValueError):
                stars_val = 0

            f_stars = QFont(self._font_family)
            f_stars.setWeight(QFont.Bold)
            f_stars.setPixelSize(12)
            fm_stars = QFontMetrics(f_stars)
            stars_str = tr("board_stars_short", n=stars_val) if stars_val else ""
            stars_w = (fm_stars.horizontalAdvance(stars_str) + 8
                       if stars_str else 0)

            f = QFont(self._font_family)
            f.setWeight(QFont.Bold)
            f.setPixelSize(14)
            fm_name = QFontMetrics(f)
            name_rect = rect.adjusted(
                16, 8, -16 - stars_w, -rect.height() // 2 + 4
            )
            elided = fm_name.elidedText(
                board["name"], Qt.ElideRight, max(0, name_rect.width())
            )
            p.setFont(f)
            p.setPen(name_color)
            p.drawText(name_rect, Qt.AlignLeft | Qt.AlignVCenter, elided)

            if stars_str:
                stars_rect = rect.adjusted(
                    rect.width() - 16 - stars_w, 8,
                    -16, -rect.height() // 2 + 4
                )
                p.setFont(f_stars)
                star_color = QColor(theme.WARNING)
                p.setPen(star_color)
                p.drawText(
                    stars_rect, Qt.AlignRight | Qt.AlignVCenter, stars_str
                )

            tags = board.get("tags", []) or []
            dot_size = 6
            dot_gap = 3
            show_tags = tags[:5]
            dots_w = 0
            if show_tags:
                dots_w = (len(show_tags) * dot_size
                          + (len(show_tags) - 1) * dot_gap)

            sub_text = tr("board_player_count", n=self._board_total(board))

            f2 = QFont(self._font_family)
            f2.setPixelSize(12)
            fm_sub = QFontMetrics(f2)
            sub_rect = rect.adjusted(16, rect.height() // 2, -16, -8)
            sub_avail_w = max(
                0, sub_rect.width() - (dots_w + 12 if dots_w else 0)
            )
            sub_elided = fm_sub.elidedText(
                sub_text, Qt.ElideRight, sub_avail_w
            )
            p.setFont(f2)
            p.setPen(sub_color)
            p.drawText(sub_rect, Qt.AlignLeft | Qt.AlignVCenter, sub_elided)

            if show_tags:
                x = rect.right() - 16 - dots_w
                y = sub_rect.center().y() - dot_size // 2
                for tag_id in show_tags:
                    color = QColor(BOARD_TAG_COLORS.get(tag_id, "#999999"))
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
            if 0 <= idx < len(self._boards):
                if idx != self._current:
                    self._current = idx
                    self.update()
                self.itemClicked.emit(idx)
        super().mouseReleaseEvent(event)


# ==================== 板子详情 ====================
class BoardDetailPanel(QWidget):
    HEADER_MAX_H = 210  # 简略信息区最大高度，控制在页面约 1/3 内

    def __init__(self, font_family, parent=None):
        super().__init__(parent)
        self._font_family = font_family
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

        self._subtitle = QLabel()
        self._subtitle.setMinimumWidth(0)
        self._subtitle.setWordWrap(True)
        self._subtitle.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred
        )
        self._subtitle.setStyleSheet(theme.SUBTITLE_QSS)
        header_lay.addWidget(self._subtitle)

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

        roles_label = QLabel(tr("board_roles_label"))
        roles_label.setStyleSheet(
            "color: #6a6d74; font-size: 12px; font-weight: 600;"
            " background: transparent;"
        )
        header_lay.addWidget(roles_label)

        self._roles_area = QWidget()
        self._roles_area.setStyleSheet("background: transparent;")
        self._roles_area.setMinimumWidth(0)
        self._roles_area.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred
        )
        self._roles_layout = FlowLayout(
            self._roles_area, margin=0, hspacing=6, vspacing=6
        )
        header_lay.addWidget(self._roles_area)

        self._rules_label = QLabel()
        self._rules_label.setMinimumWidth(0)
        self._rules_label.setWordWrap(True)
        self._rules_label.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred
        )
        self._rules_label.setStyleSheet(
            "color: #6a6d74; font-size: 12px; background: transparent;"
        )
        header_lay.addWidget(self._rules_label)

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
        self._desc.setMinimumHeight(100)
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

    def set_board(self, board):
        while self._roles_layout.count():
            item = self._roles_layout.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()
        while self._tags_layout.count():
            item = self._tags_layout.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()

        if board is None:
            self._title.setText(tr("board_no_title"))
            self._subtitle.setText("")
            self._desc.setPlainText(tr("board_no_desc"))
            self._rules_label.setText("")
            self._rules_label.setVisible(False)
            return

        self._title.setText(board["name"])
        total = 0
        for r in board.get("roles", []) or []:
            try:
                total += int(r.get("count", 0))
            except (TypeError, ValueError):
                pass
        try:
            stars_val = int(board.get("stars", 0) or 0)
        except (TypeError, ValueError):
            stars_val = 0
        sub_text = tr("board_player_count", n=total)
        if stars_val:
            sub_text += "  ·  " + stars_text(stars_val)
        self._subtitle.setText(sub_text)
        self._desc.setPlainText(board.get("desc", ""))

        for tag_id in board.get("tags", []):
            color = QColor(BOARD_TAG_COLORS.get(tag_id, "#999999"))
            chip = QLabel(board_tag_name(tag_id))
            chip.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            chip.setStyleSheet(f"""
                QLabel {{
                    background: rgba({color.red()}, {color.green()}, {color.blue()}, 40);
                    color: {color.name()};
                    border-radius: 9px;
                    padding: 1px 8px;
                    font-size: 11px;
                    font-weight: bold;
                }}
            """)
            self._tags_layout.addWidget(chip)
        self._tags_area.updateGeometry()

        for r in board.get("roles", []) or []:
            role = r.get("role") if isinstance(r, dict) else None
            if not isinstance(role, dict):
                continue
            role_name = role.get("name", "?")
            try:
                cnt = int(r.get("count", 0))
            except (TypeError, ValueError):
                cnt = 0
            chip = QLabel(f"{role_name} × {cnt}")
            chip.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            chip.setStyleSheet("""
                QLabel {
                    background: rgba(26, 29, 36, 20);
                    color: #1a1d24;
                    border-radius: 9px;
                    padding: 1px 8px;
                    font-size: 11px;
                    font-weight: bold;
                }
            """)
            self._roles_layout.addWidget(chip)
        self._roles_area.updateGeometry()

        rules_text = describe_board_rules(board)
        self._rules_label.setText(rules_text)
        self._rules_label.setVisible(bool(rules_text))
        # 延迟到布局完成后重算，确保用当前真实视口宽度，避免头部偏矮出现滚轮
        QTimer.singleShot(0, self._fit_header_height)


# ==================== 页面 ====================
class ConfigManagerPage(QWidget):
    data_changed = Signal()
    DIVIDER_W = 1

    def __init__(self, font_family, parent=None,
                 characters=None, characters_provider=None, boards=None):
        super().__init__(parent)
        self._font_family = font_family
        self._characters = list(characters or [])
        self._characters_provider = characters_provider
        self._characters_adder = None
        self._filter_tags = set()
        self._sort_rule = None
        self.setStyleSheet("background: transparent;")
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

        if boards is not None:
            self._boards = list(boards)
        else:
            self._boards = copy.deepcopy(DEFAULT_BOARDS)

        log.info("ConfigManagerPage 构造（%d 个板子）", len(self._boards))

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

        self._btn_add = ActionIconButton("add", tr("board_action_add"))
        self._btn_edit = ActionIconButton("edit", tr("board_action_edit"))
        self._btn_delete = ActionIconButton(
            "delete", tr("board_action_delete")
        )
        self._btn_import = ActionIconButton(
            "import", tr("board_action_import")
        )
        self._btn_export = ActionIconButton(
            "export", tr("board_action_export")
        )
        self._btn_filter = ActionIconButton(
            "filter", tr("board_action_filter")
        )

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

        self._list = BoardListWidget(font_family)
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

        self._detail = BoardDetailPanel(font_family)
        self._detail.setMinimumWidth(0)
        self._detail.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred
        )

        root.addWidget(self._left_wrap, 2)
        root.addWidget(self._divider, 0)
        root.addWidget(self._detail, 3)

        if self._boards:
            self._list.set_current(0)
            self._detail.set_board(self._boards[0])
        else:
            self._detail.set_board(None)

    def _get_current_characters(self):
        if self._characters_provider is not None:
            try:
                return [snapshot_character(c)
                        for c in (self._characters_provider() or [])]
            except Exception as e:
                log.exception("取实时角色列表失败: %s", e)
                return []
        return [snapshot_character(c) for c in self._characters]

    @safe_slot
    def set_boards(self, boards):
        """外部（CHA 联动）替换板子列表并刷新界面"""
        self._boards = list(boards)
        self._sync_list()
        cur = self._list.current_index()
        if not (0 <= cur < len(self._boards)):
            cur = -1
        self._list.set_current(cur)
        self._detail.set_board(self._boards[cur] if cur >= 0 else None)
        log.info("板子列表被外部更新（%d 个）", len(self._boards))

    def _sync_list(self):
        self._list.set_boards(self._boards)
        self._count_label.setText(
            tr("board_count_summary", n=len(self._boards)))

    @safe_slot
    def _on_select(self, idx):
        if 0 <= idx < len(self._boards):
            log.debug("选中板子 %d: %s", idx, self._boards[idx]["name"])
            self._detail.set_board(self._boards[idx])

    @safe_slot
    def _on_add(self):
        dialog = BoardEditorDialog(
            self, self._font_family,
            board=None, is_new=True,
            characters=self._get_current_characters(),
        )
        if dialog.exec() != QDialog.Accepted:
            return
        new_board = dialog.get_board()
        if new_board is None:
            return
        self._boards.append(new_board)
        self._sync_list()
        new_idx = len(self._boards) - 1
        self._list.set_current(new_idx)
        self._detail.set_board(new_board)
        QTimer.singleShot(
            0,
            lambda: self._scroll.verticalScrollBar().setValue(
                self._scroll.verticalScrollBar().maximum()
            ),
        )
        log.info("新增板子: %s", new_board["name"])
        self.data_changed.emit()

    @safe_slot
    def _on_edit(self):
        idx = self._list.current_index()
        if not (0 <= idx < len(self._boards)):
            return
        dialog = BoardEditorDialog(
            self, self._font_family,
            board=self._boards[idx], is_new=False,
            characters=self._get_current_characters(),
        )
        if dialog.exec() != QDialog.Accepted:
            return
        updated = dialog.get_board()
        if updated is None:
            return
        old_name = self._boards[idx]["name"]
        self._boards[idx] = updated
        self._sync_list()
        self._list.set_current(idx)
        self._detail.set_board(updated)
        log.info("编辑板子: %s → %s", old_name, updated["name"])
        self.data_changed.emit()

    @safe_slot
    def _on_delete(self):
        idx = self._list.current_index()
        if not (0 <= idx < len(self._boards)):
            return
        board = self._boards[idx]
        ok = ConfirmDialog.ask(
            self,
            tr("board_delete_title"),
            tr("board_delete_message", name=board["name"]),
            confirm_text=tr("board_delete_confirm"),
            danger=True,
        )
        if not ok:
            return
        self._boards.pop(idx)
        self._sync_list()
        if self._boards:
            new_idx = min(idx, len(self._boards) - 1)
            self._list.set_current(new_idx)
            self._detail.set_board(self._boards[new_idx])
        else:
            self._list.set_current(-1)
            self._detail.set_board(None)
        log.info("删除板子: %s", board["name"])
        self.data_changed.emit()

    @safe_slot
    def _on_import(self):
        log.info("进入板子导入流程")
        mode = OptionPickerDialog.pick_single(
            self,
            tr("board_action_import"),
            [
                ("append", tr("board_import_append")),
                ("replace", tr("board_import_replace")),
            ],
        )
        if mode is None:
            return
        replace_mode = (mode == "replace")

        path, _ = QFileDialog.getOpenFileName(
            self, tr("board_import_dialog_title"), "",
            "JSON (*.json);;All Files (*)",
        )
        if not path:
            return
        log.info("导入板子文件: %s", path)

        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            log.error("读取板子导入文件失败: %s", e)
            MessageDialog.show_warning(
                self, tr("board_import_error"), str(e)
            )
            return

        if isinstance(data, dict):
            items = data.get("boards", [])
        elif isinstance(data, list):
            items = data
        else:
            items = []

        existing_chars = self._get_current_characters()
        name_to_role = {}
        for c in existing_chars:
            n = (c.get("name") or "").strip()
            if n:
                name_to_role[n] = c

        valid_tag_ids = {t["id"] for t in BOARD_TAG_DEFS}

        pending_roles = []

        def _collect_role(role):
            role = snapshot_character(role)
            if not role.get("name"):
                return
            if any(same_character(role, e) for e in existing_chars):
                return
            if any(same_character(role, p) for p in pending_roles):
                return
            pending_roles.append(role)

        parsed_boards = []
        for item in items:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "")).strip()
            if not name:
                continue

            roles = []
            for r in item.get("roles", []):
                if not isinstance(r, dict):
                    continue
                try:
                    cnt = int(r.get("count", 0))
                except (TypeError, ValueError):
                    continue
                if cnt <= 0:
                    continue

                role_dict = r.get("role")
                if isinstance(role_dict, dict) and role_dict:
                    role = snapshot_character(role_dict)
                else:
                    rname = str(r.get("name", "")).strip()
                    role = name_to_role.get(rname)
                    if role is None:
                        log.debug("跳过无法识别的角色条目: %r", r)
                        continue

                if not role.get("name"):
                    continue

                if not any(same_character(role, e) for e in existing_chars):
                    _collect_role(role)

                roles.append({"role": role, "count": cnt})

            try:
                stars_val = int(item.get("stars", 0) or 0)
            except (TypeError, ValueError):
                stars_val = 0
            stars_val = max(0, min(5, stars_val))

            board = {
                "name": name,
                "desc": str(item.get("desc", "")).strip(),
                "stars": stars_val,
                "tags": [t for t in item.get("tags", [])
                         if isinstance(t, str) and t in valid_tag_ids],
                "roles": roles,
            }
            rules = item.get("rules")
            if isinstance(rules, dict) and rules:
                board["rules"] = copy.deepcopy(rules)
            overrides = normalize_role_overrides(
                item.get("role_overrides"))
            if overrides:
                board["role_overrides"] = overrides
            parsed_boards.append(board)

        # 替换模式会清空现有板子，先二次确认避免误操作
        if (replace_mode and self._boards and parsed_boards
                and not ConfirmDialog.ask(
                    self,
                    tr("import_replace_confirm_title"),
                    tr("import_replace_confirm_msg",
                       n=len(parsed_boards), m=len(self._boards)),
                    confirm_text=tr("import_replace_confirm"),
                    danger=True,
                )):
            log.info("用户取消替换导入板子")
            return

        new_chars_added = 0
        if pending_roles and self._characters_adder is not None:
            try:
                new_chars_added = self._characters_adder(pending_roles) or 0
                log.info("板子导入时自动新增角色 %d 个", new_chars_added)
            except Exception:
                log.exception("推送新角色到 CHA 失败")

        if not parsed_boards:
            log.warning("板子导入文件里没有合法条目")
            MessageDialog.show_info(
                self, tr("board_action_import"),
                tr("board_import_ok", n=0),
            )
            return

        def _board_signature(b):
            roles_sig = tuple(sorted(
                (r["role"].get("name", ""), r["count"])
                for r in b.get("roles", [])
            ))
            return (b.get("name", ""), roles_sig)

        added = 0
        skipped = 0
        if replace_mode:
            unique_boards = []
            seen_sigs = set()
            for b in parsed_boards:
                sig = _board_signature(b)
                if sig in seen_sigs:
                    skipped += 1
                    continue
                seen_sigs.add(sig)
                unique_boards.append(b)
            self._boards = unique_boards
            added = len(self._boards)
            self._sync_list()
            if self._boards:
                self._list.set_current(0)
                self._detail.set_board(self._boards[0])
            else:
                self._list.set_current(-1)
                self._detail.set_board(None)
            scroll_to = 0
        else:
            existing_sigs = {_board_signature(b) for b in self._boards}
            start = len(self._boards)
            for b in parsed_boards:
                sig = _board_signature(b)
                if sig in existing_sigs:
                    skipped += 1
                    continue
                existing_sigs.add(sig)
                self._boards.append(b)
                added += 1
            if added:
                self._sync_list()
                self._list.set_current(start)
                self._detail.set_board(self._boards[start])
            scroll_to = "max"

        self.data_changed.emit()

        def _do_scroll():
            bar = self._scroll.verticalScrollBar()
            bar.setValue(bar.maximum() if scroll_to == "max" else 0)
        QTimer.singleShot(0, _do_scroll)

        log.info(
            "板子导入完成：新增 %d 个，跳过重复 %d 个，自动创建角色 %d 个",
            added, skipped, new_chars_added,
        )
        parts = [tr("board_import_ok", n=added)]
        if skipped:
            parts.append(tr("board_import_skipped", n=skipped))
        if new_chars_added:
            parts.append(tr("board_import_chars_added", n=new_chars_added))
        MessageDialog.show_info(
            self, tr("board_action_import"), "\n".join(parts)
        )

    @safe_slot
    def _on_export(self):
        log.info("进入板子导出流程")
        scope = OptionPickerDialog.pick_single(
            self,
            tr("board_action_export"),
            [
                ("current", tr("board_export_current")),
                ("all", tr("board_export_all")),
            ],
        )
        if scope is None:
            return

        if scope == "current":
            idx = self._list.current_index()
            if not (0 <= idx < len(self._boards)):
                MessageDialog.show_info(
                    self, tr("board_action_export"),
                    tr("board_export_no_selection"),
                )
                return
            data = [self._boards[idx]]
            default_name = f"{self._boards[idx]['name']}.json"
        else:
            data = self._boards
            default_name = "boards.json"

        path, _ = QFileDialog.getSaveFileName(
            self, tr("board_export_dialog_title"), default_name,
            "JSON (*.json);;All Files (*)",
        )
        if not path:
            return

        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except OSError as e:
            log.error("写入板子导出文件失败: %s", e)
            MessageDialog.show_warning(
                self, tr("board_export_error"), str(e)
            )
            return

        log.info("板子导出完成: %s（%d 条）", path, len(data))
        MessageDialog.show_info(
            self, tr("board_action_export"),
            tr("board_export_ok", path=path),
        )

    @safe_slot
    def _on_filter(self):
        from ..constants import BOARD_SORT_FIELDS

        log.debug("打开板子筛选与排序浮窗（tags=%s, sort=%s）",
                  self._filter_tags, self._sort_rule)

        tag_options = [
            (t["id"], board_tag_name(t["id"]))
            for t in BOARD_TAG_DEFS
        ]
        sort_fields = [
            {"id": f["id"], "label": tr(f["label_key"])}
            for f in BOARD_SORT_FIELDS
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
            log.debug("板子筛选与排序被取消")
            return

        tags, rule = dlg.get_result()
        self._filter_tags = tags
        self._sort_rule = rule
        self._list.set_filter(self._filter_tags)
        self._list.set_sort(self._sort_rule)

        log.info("板子筛选=%s, 排序=%s",
                 self._filter_tags, self._sort_rule)

        cur = self._list.current_index()
        if cur == -1:
            self._detail.set_board(None)
        else:
            self._detail.set_board(self._boards[cur])

    def set_characters_adder(self, adder):
        """
        adder(chars: list) -> int
        由 KitsPage 注入，用于把板子里发现的新角色推给 CHA。
        """
        self._characters_adder = adder

    def get_boards(self):
        return copy.deepcopy(self._boards)