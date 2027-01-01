# -*- coding: utf-8 -*-
"""游戏模拟页（RUN Tab）

流程：
    1. 选板子（左半屏列表）
    2. 右半屏「立刻开始」大按钮
    3. 点击后按钮展开到整个页面，过渡到对局界面
    4. 对局界面：左侧操作序列，中间左右两列角色，顶部当前操作，底部「下一步」
"""

import copy
import random
from datetime import datetime

from PySide6.QtCore import (
    Qt, Signal, QRect, QPoint,
    QPropertyAnimation, QEasingCurve,
)
from PySide6.QtGui import QColor, QPainter, QFont, QFontMetrics
from PySide6.QtWidgets import (
    QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QGridLayout,
    QScrollArea, QFrame, QStackedWidget, QSizePolicy, QDialog,
)

from common.i18n import tr, board_tag_name
from common.logger import get_logger, safe_slot
from core.events import EVENT_IDIOT_FLIP
from core.game_state import create_game
from ..constants import (
    SCROLL_STYLE, BTN_PRIMARY_QSS, BTN_SECONDARY_QSS, stars_text,
    BOARD_SORT_FIELDS, BOARD_TAG_DEFS,
)
from .. import theme
from ..widgets import (
    ActionIconButton, MessageDialog, ConfirmDialog, FilterSortDialog,
    FlowLayout, RoleAssignDialog, TextInputDialog,
)

log = get_logger(__name__)


ABILITY_LABEL_KEYS = {
    "wolf_kill": "runner_ability_wolf_kill",
    "seer_check": "runner_ability_seer_check",
    "witch_heal": "runner_ability_witch_heal",
    "witch_poison": "runner_ability_witch_poison",
    "guard_protect": "runner_ability_guard_protect",
    "hunter_shoot": "runner_ability_hunter_shoot",
    "idiot_flip": "runner_ability_idiot_flip",
    "knight_duel": "runner_ability_knight_duel",
}

# 结算时按获胜阵营着色（好人绿 / 狼人红）
WINNER_COLOR = {"good": "#2e7d43", "wolf": "#a81f28"}

ACT_SUB_QSS = "color: #6a6d74; font-size: 12px; background: transparent;"
SIDE_ACTORS_QSS = "color: #6a6d74; font-size: 12px; background: transparent;"
WINNER_SUB_QSS = (
    "color: {color}; font-size: 15px; font-weight: bold;"
    " background: transparent;"
)
WINNER_ACTORS_QSS = (
    "color: {color}; font-size: 12px; font-weight: bold;"
    " background: transparent;"
)

# 座位容量：≤12 人用 12 个位置（左 1-6 / 右 7-12），
# 13-16 人用 16 个位置（左 1-8 / 右 9-16），超过 16 人不能模拟
SEAT_SLOTS_SMALL = 12
SEAT_SLOTS_LARGE = 16
MAX_SIM_PLAYERS = 16

SIDE_WIDTH = 150


def board_people(board):
    """板子人数 = roles[].count 之和"""
    total = 0
    for entry in (board or {}).get("roles") or []:
        try:
            total += int(entry.get("count", 0))
        except (TypeError, ValueError):
            continue
    return total


def _board_stars(board):
    try:
        return int((board or {}).get("stars", 0) or 0)
    except (TypeError, ValueError):
        return 0


# ==================== 板子行 ====================
class BoardRow(QFrame):
    clicked = Signal(object)

    def __init__(self, board, parent=None):
        super().__init__(parent)
        self._board = board
        self._selected = False
        self._hover = False
        self.setObjectName("boardRow")
        self.setFixedHeight(62)
        self.setAttribute(Qt.WA_Hover, True)
        self.setCursor(Qt.PointingHandCursor)

        v = QVBoxLayout(self)
        v.setContentsMargins(14, 9, 14, 9)
        v.setSpacing(3)

        self._name = QLabel(board.get("name") or tr("runner_no_board"))
        self._name.setStyleSheet(
            "font-size: 14px; font-weight: bold; background: transparent;")
        v.addWidget(self._name)

        people = board_people(board)
        meta = f"{tr('runner_board_people', n=people)}"
        try:
            stars_val = int(board.get("stars", 0) or 0)
        except (TypeError, ValueError):
            stars_val = 0
        if stars_val > 0:
            meta = f"{meta} · {stars_text(stars_val)}"
        self._meta = QLabel(meta)
        self._meta.setStyleSheet(
            "font-size: 12px; background: transparent;")
        v.addWidget(self._meta)

        self._apply_style()

    def enterEvent(self, event):
        self._hover = True
        self._apply_style()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self._apply_style()
        super().leaveEvent(event)

    def _apply_style(self):
        if self._selected:
            qss = theme.LIST_ITEM_SELECTED_QSS.replace(
                "#uiListItem", "#boardRow")
            meta_color = theme.ACCENT_DARK
        elif self._hover:
            qss = theme.LIST_ITEM_HOVER_QSS.replace(
                "#uiListItem", "#boardRow")
            meta_color = theme.MUTED
        else:
            qss = theme.LIST_ITEM_QSS.replace("#uiListItem", "#boardRow")
            meta_color = theme.MUTED

        self.setStyleSheet(qss)
        self._name.setStyleSheet(theme.VALUE_BOLD_QSS)
        self._meta.setStyleSheet(
            f"color: {meta_color}; font-size: 12px; background: transparent;"
        )

    def set_selected(self, selected):
        self._selected = bool(selected)
        self._apply_style()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self._board)
        super().mouseReleaseEvent(event)


# ==================== 座位 ====================
class SeatCell(QWidget):
    """一个座位：序号按钮铺满外侧，职业文字靠中间

    左列：[序号按钮（铺满左侧）] [职业]
    右列：[职业] [序号按钮（铺满右侧）]
    """

    picked = Signal(int)

    ROLE_W = 76

    def __init__(self, seat, mirror=False, compact=False, parent=None):
        super().__init__(parent)
        self._seat = seat
        self._mirror = mirror
        self._selected = False
        self._selectable = False
        self._compact = compact
        self.state_name = "alive"

        role_w = 64 if compact else self.ROLE_W
        self._role_w = role_w

        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)

        self._btn = QPushButton(f"{seat:02d}", self)
        self._btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._btn.setMinimumSize(56, 32)
        self._btn.setCursor(Qt.ArrowCursor)
        self._btn.clicked.connect(self._on_clicked)

        self._role = QLabel("", self)
        self._role.setFixedWidth(role_w)
        align = Qt.AlignRight if mirror else Qt.AlignLeft
        self._role.setAlignment(align | Qt.AlignVCenter)

        if mirror:
            h.addWidget(self._role)
            h.addWidget(self._btn, 1)
        else:
            h.addWidget(self._btn, 1)
            h.addWidget(self._role)

        self._apply("#f7f8fa", "1px solid transparent",
                    "#1a1d24", "#3a3d44")
        self._role.setText("")

    def _on_clicked(self, _checked=False):
        if self._selectable or self._selected:
            self.picked.emit(self._seat)

    def _apply(self, bg, border, num_color, role_color):
        num_fs = 17 if self._compact else 20
        role_fs = 12 if self._compact else 13
        self._btn.setStyleSheet(f"""
            QPushButton {{
                background: {bg};
                border: {border};
                border-radius: 12px;
                color: {num_color};
                font-size: {num_fs}px;
                font-weight: bold;
            }}
        """)
        self._role.setStyleSheet(
            f"color: {role_color}; font-size: {role_fs}px;"
            " background: transparent;"
        )

    def set_state(self, role_name, selectable, selected, acting, alive):
        self._selectable = selectable
        self._selected = selected

        if selected:
            self._apply(
                "qlineargradient(x1:0, y1:0, x2:0, y2:1,"
                " stop:0 #6b9bf2, stop:1 #4a7fe0)",
                "1px solid #4a7fe0", "#ffffff", "#1a1d24")
            self.state_name = "selected"
            self._btn.setCursor(Qt.PointingHandCursor)
        elif selectable:
            self._apply("#eef3fd", "1px solid #5b8def", "#3d6fd0", "#3d6fd0")
            self.state_name = "selectable"
            self._btn.setCursor(Qt.PointingHandCursor)
        elif acting:
            self._apply("#fff8ea", "1px solid #e0a030", "#8a6a20", "#8a6a20")
            self.state_name = "acting"
            self._btn.setCursor(Qt.ArrowCursor)
        elif not alive:
            self._apply("#f0f1f3", "1px solid transparent",
                        "#b0b3ba", "#b0b3ba")
            self.state_name = "dead"
            self._btn.setCursor(Qt.ArrowCursor)
        else:
            self._apply("#f7f8fa", "1px solid rgba(0, 0, 0, 10)",
                        "#1a1d24", "#3a3d44")
            self.state_name = "alive"
            self._btn.setCursor(Qt.ArrowCursor)

        fm = QFontMetrics(self._role.font())
        self._role.setText(
            fm.elidedText(role_name or "?", Qt.ElideRight, self._role_w))

    def set_empty(self):
        self._selectable = False
        self._selected = False
        self.state_name = "empty"
        self._apply("transparent", "1px dashed rgba(0, 0, 0, 30)",
                    "#c0c3ca", "#c0c3ca")
        self._role.setText("—")
        self._btn.setCursor(Qt.ArrowCursor)


# ==================== 开始过渡遮罩 ====================
class StartOverlay(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.hide()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor("#1a1d24"))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(self.rect(), 18, 18)

        p.setPen(QColor("#ffffff"))
        f = QFont(self.font())
        f.setPixelSize(24)
        f.setWeight(QFont.Bold)
        p.setFont(f)
        p.drawText(self.rect(), Qt.AlignCenter, tr("runner_start_now"))
        p.end()


# ==================== 页面 ====================
class RunnerPage(QWidget):
    back_to_log_requested = Signal()

    def __init__(self, font_family, parent=None,
                 boards_provider=None, log_adder=None, log_renamer=None):
        super().__init__(parent)
        self._font_family = font_family
        self._boards_provider = boards_provider
        self._log_adder = log_adder
        self._log_renamer = log_renamer

        self._board = None
        self._state = None
        self._engine = None
        self._req = None
        self._steps = []
        self._saved = False
        self._saved_log_dict = None
        self._rows = {}
        self._capacity = 0
        self._selected_seat = None
        self._record_mode = False
        self._review_mode = False

        self._board_rows = []
        self._selected_board = None
        self._all_boards = []
        self._filter_tags = set()
        self._sort_rule = None
        self._pending_assignments = None   # 记录模式：已确认的随机分配结果
        self._start_anim = None

        self.setStyleSheet("background: transparent;")

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._stack = QStackedWidget(self)
        self._stack.setStyleSheet("background: transparent;")
        root.addWidget(self._stack)

        self._setup_page = self._build_setup()
        self._game_page = self._build_game()
        self._stack.addWidget(self._setup_page)
        self._stack.addWidget(self._game_page)

        self._overlay = StartOverlay(self)
        self._reload_boards()

    # ==================== 选板子 ====================
    def _build_setup(self):
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        h = QHBoxLayout(page)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        left_col = QWidget()
        left_col.setStyleSheet("background: transparent;")
        left_col.setMinimumWidth(0)
        left_col.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        lv = QVBoxLayout(left_col)
        lv.setContentsMargins(*theme.LIST_COL_MARGINS)
        lv.setSpacing(theme.LIST_SPACING)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(4)
        title = QLabel(tr("runner_setup_title"))
        title.setStyleSheet(theme.SECTION_QSS)
        title_row.addWidget(title)
        title_row.addStretch(1)
        self._btn_filter = ActionIconButton("filter", tr("action_filter"))
        self._btn_filter.clicked.connect(self._on_filter)
        title_row.addWidget(self._btn_filter)
        lv.addLayout(title_row)

        # 记录模式提示 + 退出记录模式按钮
        self._record_bar = QWidget()
        self._record_bar.setStyleSheet("background: transparent;")
        rb = QHBoxLayout(self._record_bar)
        rb.setContentsMargins(0, 0, 0, 0)
        rb.setSpacing(6)

        self._record_hint = QLabel(tr("runner_record_mode_hint"))
        self._record_hint.setWordWrap(False)
        self._record_hint.setSizePolicy(
            QSizePolicy.Preferred, QSizePolicy.Preferred)
        self._record_hint.setStyleSheet(
            "color: #2f5fc9; font-size: 11px; background: transparent;"
        )
        rb.addWidget(self._record_hint, 0, Qt.AlignTop)

        # 记录模式：随机分配身份（确认后隐藏，避免重复分配）
        self._btn_random_assign = self._small_button(
            tr("runner_random_assign"))
        self._btn_random_assign.setFixedHeight(24)
        self._btn_random_assign.clicked.connect(self._on_random_assign)
        rb.addWidget(self._btn_random_assign, 0, Qt.AlignTop)

        self._btn_exit_record = self._small_button(tr("runner_exit_record"))
        self._btn_exit_record.setFixedHeight(24)
        self._btn_exit_record.clicked.connect(self._on_back_to_log)
        rb.addWidget(self._btn_exit_record, 0, Qt.AlignTop)
        rb.addStretch(1)

        self._record_bar.setVisible(False)
        lv.addWidget(self._record_bar)

        self._boards_scroll = QScrollArea()
        self._boards_scroll.setWidgetResizable(True)
        self._boards_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarAlwaysOff)
        self._boards_scroll.setFrameShape(QScrollArea.NoFrame)
        self._boards_scroll.setStyleSheet(SCROLL_STYLE)

        self._boards_wrap = QWidget()
        self._boards_wrap.setStyleSheet("background: transparent;")
        self._boards_lay = QVBoxLayout(self._boards_wrap)
        self._boards_lay.setContentsMargins(0, 0, 0, 0)
        self._boards_lay.setSpacing(8)
        self._boards_lay.addStretch(1)
        self._boards_scroll.setWidget(self._boards_wrap)
        lv.addWidget(self._boards_scroll, 1)
        h.addWidget(left_col, 2)

        divider = QWidget(page)
        divider.setFixedWidth(1)
        divider.setStyleSheet(theme.DIVIDER_QSS)
        h.addWidget(divider)

        right = QWidget()
        right.setStyleSheet("background: transparent;")
        rv = QVBoxLayout(right)
        rv.setContentsMargins(*theme.DETAIL_MARGINS)
        rv.setSpacing(12)
        rv.addStretch(1)

        self._btn_start = QPushButton(tr("runner_start_now"))
        self._btn_start.setCursor(Qt.PointingHandCursor)
        self._btn_start.setFixedSize(320, 120)
        self._btn_start.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                            stop:0 #2c303b, stop:1 #1a1d24);
                border: none;
                border-radius: 22px;
                color: #ffffff;
                font-size: 24px;
                font-weight: bold;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                            stop:0 #3b4150, stop:1 #262a34);
            }
            QPushButton:pressed { background: #0a0d14; }
            QPushButton:disabled {
                background: rgba(0, 0, 0, 10);
                color: #b0b3ba;
            }
        """)
        self._btn_start.clicked.connect(self._on_start_clicked)
        self._btn_start.setEnabled(False)
        rv.addWidget(self._btn_start, 0, Qt.AlignHCenter)

        self._setup_hint = QLabel(tr("runner_start_hint"))
        self._setup_hint.setAlignment(Qt.AlignCenter)
        self._setup_hint.setStyleSheet(
            "color: #909098; font-size: 12px; background: transparent;"
        )
        rv.addWidget(self._setup_hint)
        rv.addStretch(1)

        h.addWidget(right, 3)
        return page

    def refresh_boards(self):
        """切回 RUN 选板子页时刷新列表（保留已选中的板子）。

        对局进行中 / 已开局停留在对局页时不刷新，避免打断当前对局。
        """
        if (self._state is not None
                or self._stack.currentWidget() is not self._setup_page):
            return
        selected_name = (self._selected_board or {}).get("name")
        self._reload_boards(preserve_name=selected_name)

    def _reload_boards(self, preserve_name=None):
        boards = []
        if self._boards_provider is not None:
            try:
                boards = list(self._boards_provider() or [])
            except Exception:
                log.exception("获取板子列表失败")
        self._all_boards = [b for b in boards if isinstance(b, dict)]
        self._apply_boards(preserve_name=preserve_name)

    def _visible_boards(self):
        """按当前筛选/排序规则返回要显示的板子"""
        boards = list(self._all_boards)
        if self._filter_tags:
            boards = [
                b for b in boards
                if self._filter_tags & set(b.get("tags") or [])
            ]
        rule = self._sort_rule or {}
        field = rule.get("field")
        if field == "name":
            boards.sort(key=lambda b: str(b.get("name") or ""))
        elif field == "total":
            boards.sort(key=board_people)
        elif field == "tag_count":
            boards.sort(key=lambda b: len(b.get("tags") or []))
        elif field == "stars":
            boards.sort(key=_board_stars)
        if rule.get("reverse"):
            boards.reverse()
        return boards

    def _apply_boards(self, preserve_name=None):
        while self._boards_lay.count() > 1:
            item = self._boards_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        self._board_rows = []
        self._selected_board = None
        self._pending_assignments = None
        self._btn_random_assign.setVisible(True)
        self._btn_start.setEnabled(False)
        self._setup_hint.setText(tr("runner_start_hint"))

        boards = self._visible_boards()
        if not boards:
            empty = QLabel(
                tr("runner_no_boards") if not self._all_boards
                else tr("list_no_match")
            )
            empty.setWordWrap(True)
            empty.setStyleSheet(
                "color: #909098; font-size: 12px; background: transparent;"
            )
            self._boards_lay.insertWidget(0, empty)
            return

        for i, board in enumerate(boards):
            row = BoardRow(board, self._boards_wrap)
            tags = [board_tag_name(t) for t in (board.get("tags") or []) if t]
            if tags:
                row.setToolTip(" · ".join(tags))
            row.clicked.connect(self._on_board_clicked)
            self._boards_lay.insertWidget(i, row)
            self._board_rows.append(row)

        if preserve_name:
            for row in self._board_rows:
                if (row._board or {}).get("name") == preserve_name:
                    self._on_board_clicked(row._board)
                    break

    @safe_slot
    def _on_filter(self):
        tag_options = [
            (t["id"], board_tag_name(t["id"])) for t in BOARD_TAG_DEFS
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
            return
        tags, rule = dlg.get_result()
        self._filter_tags = set(tags)
        self._sort_rule = rule
        selected_name = (self._selected_board or {}).get("name")
        self._apply_boards(preserve_name=selected_name)
        log.info("板子筛选=%s, 排序=%s",
                 self._filter_tags, self._sort_rule)

    @safe_slot
    def _on_board_clicked(self, board):
        if board is not self._selected_board and self._pending_assignments:
            # 换板子后旧的随机分配结果作废，重新显示「随机分配」按钮
            self._pending_assignments = None
            self._btn_random_assign.setVisible(True)
        self._selected_board = board
        for row in self._board_rows:
            row.set_selected(row._board is board)
        self._btn_start.setEnabled(True)
        if self._record_mode and self._pending_assignments:
            self._setup_hint.setText(tr("runner_assign_confirmed_hint"))
        else:
            self._setup_hint.setText(tr(
                "runner_board_summary",
                name=board.get("name", ""),
                n=board_people(board),
            ))

    # ==================== 开始过渡 ====================
    @safe_slot
    def _on_start_clicked(self):
        if self._selected_board is None or self._start_anim is not None:
            return

        start = QRect(
            self._btn_start.mapTo(self, QPoint(0, 0)),
            self._btn_start.size(),
        )
        self._overlay.setGeometry(start)
        self._overlay.show()
        self._overlay.raise_()

        anim = QPropertyAnimation(self._overlay, b"geometry", self)
        anim.setStartValue(start)
        anim.setEndValue(self.rect())
        anim.setDuration(420)
        anim.setEasingCurve(QEasingCurve.InOutCubic)
        anim.finished.connect(self._on_start_anim_finished)
        self._start_anim = anim
        anim.start()

    @safe_slot
    def _on_start_anim_finished(self):
        self._overlay.hide()
        self._start_anim = None
        board = self._selected_board
        if board is None:
            return
        if self._record_mode:
            # 从 LOG 进入记录模式：使用已确认的随机分配，否则弹窗手动分发
            assignments = self._pending_assignments
            if assignments is None:
                assignments = self._prompt_role_assignments(board)
            if assignments is None:
                self._btn_start.setEnabled(True)
                return
            if not self._start_game(board, assignments=assignments):
                self._btn_start.setEnabled(True)
                return
            self._pending_assignments = None
            return
        if not self._start_game(board):
            self._btn_start.setEnabled(True)

    # ==================== 身份分发（记录模式） ====================
    def _role_specs(self, board):
        """汇总板子里可分配的身份：[{"key","name","count","role"}]"""
        specs = {}
        order = []
        for entry in (board or {}).get("roles") or []:
            if not isinstance(entry, dict):
                continue
            role = entry.get("role")
            if not isinstance(role, dict):
                continue
            try:
                cnt = int(entry.get("count", 0))
            except (TypeError, ValueError):
                cnt = 0
            if cnt <= 0:
                continue
            key = str(role.get("id") or role.get("name") or "")
            if not key:
                continue
            if key in specs:
                specs[key]["count"] += cnt
            else:
                specs[key] = {
                    "key": key,
                    "name": str(role.get("name") or key),
                    "count": cnt,
                    "role": copy.deepcopy(role),
                }
                order.append(key)
        return [specs[k] for k in order]

    def _prompt_role_assignments(self, board):
        """弹出身份分发浮窗；返回 {座位号: 角色 dict}，取消返回 None"""
        specs = self._role_specs(board)
        seat_count = sum(spec["count"] for spec in specs)
        if seat_count <= 0:
            return None
        dlg = RoleAssignDialog(
            self, str((board or {}).get("name", "")), specs, seat_count)
        if dlg.exec() != QDialog.Accepted:
            return None
        return dlg.get_assignments()

    @safe_slot
    def _on_random_assign(self):
        """记录模式：随机生成一份身份分配，弹窗确认后固定下来并隐藏按钮"""
        board = self._selected_board
        if not self._record_mode or board is None:
            return
        specs = self._role_specs(board)
        seat_count = sum(spec["count"] for spec in specs)
        if seat_count <= 0:
            return
        pool = []
        for spec in specs:
            pool.extend([spec["key"]] * int(spec["count"]))
        random.shuffle(pool)
        initial = {seat: key for seat, key in enumerate(pool, start=1)}

        dlg = RoleAssignDialog(
            self,
            str(board.get("name", "")),
            specs,
            seat_count,
            confirm_text=tr("role_assign_confirm_random"),
            initial_keys=initial,
        )
        if dlg.exec() != QDialog.Accepted:
            return
        assignments = dlg.get_assignments()
        if not assignments:
            return
        self._pending_assignments = assignments
        self._btn_random_assign.setVisible(False)
        self._setup_hint.setText(tr("runner_assign_confirmed_hint"))
        log.info("记录模式随机分配身份已确认：%s", board.get("name", ""))

    # ==================== 对局界面 ====================
    def _build_game(self):
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        h = QHBoxLayout(page)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        # 左侧：下一步谁行动
        left = QWidget()
        left.setStyleSheet("background: transparent;")
        left.setFixedWidth(SIDE_WIDTH)
        lv = QVBoxLayout(left)
        lv.setContentsMargins(4, 4, 10, 4)
        lv.setSpacing(6)

        self._side_title = QLabel(tr("runner_next_step"))
        self._side_title.setStyleSheet(
            "color: #6a6d74; font-size: 12px; font-weight: bold;"
            " background: transparent;"
        )
        lv.addWidget(self._side_title)

        self._side_action = QLabel("")
        self._side_action.setWordWrap(True)
        self._side_action.setStyleSheet(
            "color: #1a1d24; font-size: 14px; font-weight: bold;"
            " background: transparent;"
        )
        lv.addWidget(self._side_action)

        self._side_actors = QLabel("")
        self._side_actors.setWordWrap(True)
        self._side_actors.setStyleSheet(
            "color: #6a6d74; font-size: 12px; background: transparent;"
        )
        lv.addWidget(self._side_actors)

        # 记录模式：当前白天/黑夜的行动队列（rank）
        self._queue_box = QWidget()
        self._queue_box.setStyleSheet("background: transparent;")
        queue_lay = QVBoxLayout(self._queue_box)
        queue_lay.setContentsMargins(0, 4, 0, 0)
        queue_lay.setSpacing(4)

        self._queue_head = QLabel("")
        self._queue_head.setWordWrap(True)
        self._queue_head.setStyleSheet(
            "color: #6a6d74; font-size: 12px; font-weight: bold;"
            " background: transparent;"
        )
        queue_lay.addWidget(self._queue_head)

        self._queue_lay = QVBoxLayout()
        self._queue_lay.setContentsMargins(0, 0, 0, 0)
        self._queue_lay.setSpacing(4)
        queue_lay.addLayout(self._queue_lay)
        lv.addWidget(self._queue_box)
        self._queue_box.setVisible(False)

        # 复盘模式：完整流程
        self._review_box = QWidget()
        self._review_box.setStyleSheet("background: transparent;")
        rv = QVBoxLayout(self._review_box)
        rv.setContentsMargins(0, 4, 0, 0)
        rv.setSpacing(6)

        self._review_head = QLabel("")
        self._review_head.setWordWrap(True)
        self._review_head.setStyleSheet(
            "color: #6a6d74; font-size: 12px; font-weight: bold;"
            " background: transparent;"
        )
        rv.addWidget(self._review_head)

        self._review_scroll = QScrollArea()
        self._review_scroll.setWidgetResizable(True)
        self._review_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarAlwaysOff)
        self._review_scroll.setFrameShape(QFrame.NoFrame)
        self._review_scroll.setStyleSheet(SCROLL_STYLE)

        self._review_text = QLabel("")
        self._review_text.setWordWrap(True)
        self._review_text.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._review_text.setStyleSheet(
            "color: #3a3d44; font-size: 11px; background: transparent;"
        )
        self._review_scroll.setWidget(self._review_text)
        rv.addWidget(self._review_scroll, 1)
        lv.addWidget(self._review_box, 1)
        self._review_box.setVisible(False)

        lv.addStretch(1)

        # 小按钮放在最左边序列下面（侧栏较窄，放不下时自动换行）
        small_host = QWidget(left)
        small_host.setStyleSheet("background: transparent;")
        small = FlowLayout(small_host, hspacing=4, vspacing=4)
        self._btn_change = self._small_button(tr("runner_change_board"))
        self._btn_change.clicked.connect(self._on_change_board)
        small.addWidget(self._btn_change)
        self._btn_restart = self._small_button(tr("runner_restart"))
        self._btn_restart.clicked.connect(self._on_restart)
        small.addWidget(self._btn_restart)
        self._btn_exit = self._small_button(tr("runner_exit"))
        self._btn_exit.clicked.connect(self._on_exit)
        small.addWidget(self._btn_exit)
        lv.addWidget(small_host)

        h.addWidget(left)

        divider = QWidget(page)
        divider.setFixedWidth(1)
        divider.setStyleSheet("background: rgba(0, 0, 0, 30);")
        h.addWidget(divider)

        # 中间：座位铺满，标题/下一步放在两列中间
        center = QWidget()
        center.setStyleSheet("background: transparent;")
        cv = QVBoxLayout(center)
        cv.setContentsMargins(8, 6, 8, 6)
        cv.setSpacing(0)

        self._seats_wrap = QWidget()
        self._seats_wrap.setStyleSheet("background: transparent;")
        self._seats_grid = QGridLayout(self._seats_wrap)
        self._seats_grid.setContentsMargins(0, 0, 0, 0)
        self._seats_grid.setHorizontalSpacing(10)
        self._seats_grid.setVerticalSpacing(6)
        self._seats_grid.setColumnStretch(0, 1)
        self._seats_grid.setColumnStretch(2, 1)
        self._seats_grid.setColumnMinimumWidth(1, 236)
        cv.addWidget(self._seats_wrap, 1)

        # 中间一列：标题在上，下一步/跳过在下
        self._center_col = QWidget()
        self._center_col.setStyleSheet("background: transparent;")
        cc = QVBoxLayout(self._center_col)
        cc.setContentsMargins(4, 6, 4, 4)
        cc.setSpacing(4)

        self._act_title = QLabel()
        self._act_title.setAlignment(Qt.AlignCenter)
        self._act_title.setStyleSheet(
            "color: #1a1d24; font-size: 16px; font-weight: bold;"
            " background: transparent;"
        )
        self._act_title.setWordWrap(True)
        cc.addWidget(self._act_title)

        self._act_sub = QLabel()
        self._act_sub.setAlignment(Qt.AlignCenter)
        self._act_sub.setStyleSheet(ACT_SUB_QSS)
        self._act_sub.setWordWrap(True)
        cc.addWidget(self._act_sub)

        cc.addStretch(1)

        controls = QHBoxLayout()
        controls.setSpacing(6)
        controls.addStretch(1)

        self._btn_next = QPushButton(tr("runner_next_step"))
        self._btn_next.setCursor(Qt.PointingHandCursor)
        self._btn_next.setFixedHeight(36)
        self._btn_next.setMinimumWidth(120)
        self._btn_next.setStyleSheet(BTN_PRIMARY_QSS)
        self._btn_next.clicked.connect(self._on_next)
        controls.addWidget(self._btn_next)

        self._btn_skip = QPushButton(tr("runner_skip"))
        self._btn_skip.setCursor(Qt.PointingHandCursor)
        self._btn_skip.setFixedHeight(36)
        self._btn_skip.setMinimumWidth(68)
        self._btn_skip.setStyleSheet(BTN_SECONDARY_QSS)
        self._btn_skip.clicked.connect(self._on_skip)
        controls.addWidget(self._btn_skip)

        controls.addStretch(1)
        cc.addLayout(controls)

        self._btn_save = QPushButton(tr("runner_save_log"))
        self._btn_save.setCursor(Qt.PointingHandCursor)
        self._btn_save.setFixedHeight(34)
        self._btn_save.setMinimumWidth(156)
        self._btn_save.setStyleSheet("""
            QPushButton {
                background: rgba(0, 0, 0, 5);
                border: 1px solid rgba(0, 0, 0, 22);
                border-radius: 10px;
                color: #1a1d24;
                font-size: 12px;
                padding: 0 16px;
            }
            QPushButton:hover {
                background: #eef3fd;
                border-color: #5b8def;
                color: #2f5fc9;
            }
            QPushButton:pressed { background: #dbe7fb; }
            QPushButton:disabled { color: #909098; }
        """)
        self._btn_save.clicked.connect(self._on_save_log)
        self._btn_save.setVisible(False)
        cc.addWidget(self._btn_save, 0, Qt.AlignHCenter)

        self._btn_rename = QPushButton(tr("runner_rename_log"))
        self._btn_rename.setCursor(Qt.PointingHandCursor)
        self._btn_rename.setFixedHeight(34)
        self._btn_rename.setMinimumWidth(156)
        self._btn_rename.setStyleSheet("""
            QPushButton {
                background: #eef3fd;
                border: 1px solid #5b8def;
                border-radius: 10px;
                color: #2f5fc9;
                font-size: 12px;
                font-weight: 600;
                padding: 0 16px;
            }
            QPushButton:hover {
                background: #e0ebfc;
                border-color: #4a7fe0;
            }
            QPushButton:pressed { background: #d3e2fa; }
            QPushButton:disabled {
                background: rgba(0, 0, 0, 5);
                border-color: rgba(0, 0, 0, 22);
                color: #909098;
            }
        """)
        self._btn_rename.clicked.connect(self._on_rename_log)
        self._btn_rename.setVisible(False)
        cc.addWidget(self._btn_rename, 0, Qt.AlignHCenter)

        self._btn_back_log = QPushButton(tr("runner_back_log"))
        self._btn_back_log.setCursor(Qt.PointingHandCursor)
        self._btn_back_log.setFixedHeight(36)
        self._btn_back_log.setMinimumWidth(140)
        self._btn_back_log.setStyleSheet(BTN_PRIMARY_QSS)
        self._btn_back_log.clicked.connect(self._on_back_to_log)
        self._btn_back_log.setVisible(False)
        cc.addWidget(self._btn_back_log, 0, Qt.AlignHCenter)

        h.addWidget(center, 1)
        return page

    def _small_button(self, text):
        btn = QPushButton(text)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFixedHeight(30)
        btn.setMinimumWidth(36)
        btn.setStyleSheet(theme.SMALL_BTN_QSS)
        return btn

    # ==================== 开局 ====================
    def _start_game(self, board, assignments=None):
        total = board_people(board)
        if total > MAX_SIM_PLAYERS:
            MessageDialog.show_warning(
                self, tr("runner_notice_title"),
                tr("runner_too_many", n=total))
            return False

        try:
            if assignments is not None:
                # 记录模式使用手动分发的身份
                state, engine = create_game(board, assignments=assignments)
            else:
                state, engine = create_game(
                    board, seed=random.randrange(1 << 30))
        except ValueError:
            log.exception("身份分配无效，无法开局")
            MessageDialog.show_warning(
                self, tr("runner_notice_title"),
                tr("role_assign_invalid"))
            return False
        if not state.players:
            MessageDialog.show_warning(
                self, tr("runner_notice_title"), tr("runner_no_players"))
            return False

        self._board = board
        self._state = state
        self._engine = engine
        self._req = None
        self._steps = []
        self._saved = False
        self._saved_log_dict = None
        self._selected_seat = None
        self._btn_next.setText(tr("runner_next_step"))
        self._btn_save.setText(tr("runner_save_log"))
        self._btn_save.setEnabled(True)
        self._btn_save.setVisible(False)
        self._btn_rename.setVisible(False)
        self._btn_back_log.setVisible(False)
        self._review_box.setVisible(False)
        self._review_mode = False
        self._queue_box.setVisible(self._record_mode)
        self._side_title.setVisible(not self._record_mode)
        self._side_action.setVisible(not self._record_mode)
        self._side_actors.setVisible(not self._record_mode)
        self._side_action.setText("")
        self._side_actors.setText("")

        self._build_seats()
        self._stack.setCurrentWidget(self._game_page)

        self._engine.start()
        self._advance()
        return True

    def _build_seats(self):
        for row in self._rows.values():
            self._seats_grid.removeWidget(row)
            row.deleteLater()
        self._rows = {}

        total = len(self._state.players)
        capacity = (SEAT_SLOTS_SMALL if total <= SEAT_SLOTS_SMALL
                    else SEAT_SLOTS_LARGE)
        half = capacity // 2
        self._capacity = capacity

        compact = capacity == SEAT_SLOTS_LARGE
        self._seats_grid.setVerticalSpacing(4 if compact else 6)

        # 中间一列（标题 + 下一步）跨满所有行
        self._seats_grid.removeWidget(self._center_col)
        self._seats_grid.addWidget(self._center_col, 0, 1, half, 1)

        for seat in range(1, capacity + 1):
            mirror = seat > half
            cell = SeatCell(seat, mirror=mirror, compact=compact,
                            parent=self._seats_wrap)
            cell.picked.connect(self._on_seat_clicked)
            if mirror:
                grid_col, grid_row = 2, seat - half - 1
            else:
                grid_col, grid_row = 0, seat - 1
            self._seats_grid.addWidget(cell, grid_row, grid_col)
            self._seats_grid.setRowStretch(grid_row, 1)
            self._rows[seat] = cell

        self._refresh_rows()

    # ==================== 推进 ====================
    def _advance(self, eliminated_from=None, events_from=None):
        # next_action() 内部会结算上一阶段（夜晚/投票/猎人）并更新存活状态，
        # 所以出局提示必须在 next_action() 之后对比，才能写入步骤记录
        self._req = self._engine.next_action()
        self._selected_seat = None
        if eliminated_from is not None:
            after = {p.seat for p in self._state.alive_players()}
            for s in sorted(eliminated_from - after):
                self._steps.append(tr("runner_eliminated", seat=s))
        if events_from is not None:
            for ev in self._state.events[events_from:]:
                if (ev.get("type") == EVENT_IDIOT_FLIP
                        and ev.get("target") is not None):
                    self._steps.append(
                        tr("runner_idiot_flip", seat=ev["target"]))
        if self._req is None:
            self._render_finished()
        else:
            self._render()
        self._refresh_rows()

    def _refresh_rows(self):
        if self._state is None:
            return
        req = self._req or {}
        targets = set(req.get("targets") or [])
        actors = set(req.get("seats") or [])
        for seat, cell in self._rows.items():
            player = self._state.by_seat(seat)
            if player is None:
                cell.set_empty()
                continue
            cell.set_state(
                player.role_name or "?",
                selectable=seat in targets,
                selected=seat == self._selected_seat,
                acting=seat in actors,
                alive=player.alive,
            )

    def _render(self):
        req = self._req
        day = req.get("day", 1)
        actor_seat = req["seats"][0] if req.get("seats") else 0
        actor = self._state.by_seat(actor_seat)
        actor_role = actor.role_name if actor else ""
        self._act_sub.setStyleSheet(ACT_SUB_QSS)

        if req["type"] == "night":
            ability = req.get("ability") or ""
            ability_text = tr(ABILITY_LABEL_KEYS.get(ability, ability))
            self._act_title.setText(
                f"{tr('runner_night_title', n=day)} · {ability_text}")
            self._act_sub.setText(tr(
                "runner_actor_line", seat=actor_seat,
                role=actor_role or ability_text))
        elif req["type"] == "skill":
            ability = req.get("ability") or ""
            ability_text = tr(ABILITY_LABEL_KEYS.get(ability, ability))
            self._act_title.setText(
                f"{tr('runner_day_title', n=day)} · {ability_text}")
            self._act_sub.setText(tr(
                "runner_actor_line", seat=actor_seat,
                role=actor_role or ability_text))
        elif req["type"] == "hunter":
            self._act_title.setText(tr("runner_hunter_title"))
            self._act_sub.setText(tr(
                "runner_actor_line", seat=actor_seat, role=actor_role))
        elif req["type"] == "sheriff_signup":
            self._act_title.setText(tr("runner_sheriff_signup_title"))
            self._act_sub.setText(tr(
                "runner_actor_line", seat=actor_seat, role=actor_role))
        elif req["type"] == "sheriff_vote":
            key = ("runner_sheriff_pk_title" if req.get("pk")
                   else "runner_sheriff_vote_title")
            self._act_title.setText(tr(key))
            self._act_sub.setText(tr(
                "runner_actor_line", seat=actor_seat, role=actor_role))
        else:
            self._act_title.setText(
                f"{tr('runner_day_title', n=day)} · "
                f"{tr('runner_action_vote')}")
            self._act_sub.setText(tr(
                "runner_actor_line", seat=actor_seat, role=actor_role))

        self._btn_skip.setText(
            tr("runner_sheriff_not_run")
            if req["type"] == "sheriff_signup" else tr("runner_skip"))
        self._btn_next.setText(tr("runner_next_step"))
        self._update_side_panel()
        self._update_next_state()

    def _update_side_panel(self):
        if self._record_mode and not self._review_mode:
            self._render_queue()
            return

        req = self._req
        self._side_actors.setStyleSheet(SIDE_ACTORS_QSS)
        if req is None:
            self._side_action.setText(tr("runner_game_over"))
            winner = self._state.winner if self._state else None
            color = WINNER_COLOR["good" if winner == "good" else "wolf"]
            self._side_actors.setStyleSheet(
                WINNER_ACTORS_QSS.format(color=color))
            self._side_actors.setText(tr(
                "runner_winner_good" if winner == "good"
                else "runner_winner_wolf"))
            return

        seats = list(req.get("seats") or [])
        if req["type"] == "night":
            ability = req.get("ability") or ""
            self._side_action.setText(
                tr(ABILITY_LABEL_KEYS.get(ability, ability)))
        elif req["type"] == "skill":
            ability = req.get("ability") or ""
            self._side_action.setText(
                tr(ABILITY_LABEL_KEYS.get(ability, ability)))
        elif req["type"] == "hunter":
            self._side_action.setText(tr("runner_hunter_title"))
        elif req["type"] == "sheriff_signup":
            self._side_action.setText(tr("runner_sheriff_action_signup"))
        elif req["type"] == "sheriff_vote":
            self._side_action.setText(tr(
                "runner_sheriff_action_pk" if req.get("pk")
                else "runner_sheriff_action_vote"))
        else:
            self._side_action.setText(tr("runner_action_vote"))

        if req["type"] in ("vote", "sheriff_signup", "sheriff_vote"):
            alive = len(self._state.alive_players())
            self._side_actors.setText(tr("runner_alive_count", n=alive))
            return

        lines = []
        for seat in seats:
            player = self._state.by_seat(seat)
            role = player.role_name if player else ""
            lines.append(tr("runner_actor_line", seat=seat, role=role))
        self._side_actors.setText("\n".join(lines))

    def _render_queue(self):
        """记录模式左侧：当前白天/黑夜的行动队列 + 剩余数量"""
        while self._queue_lay.count():
            item = self._queue_lay.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()

        snap = self._engine.phase_snapshot() if self._engine else None
        if not snap:
            self._queue_head.setText(tr("runner_game_over"))
            return

        if snap["phase"] == "night":
            head = tr("runner_night_title", n=snap["day"])
        elif snap["phase"] == "vote":
            head = tr("runner_day_title", n=snap["day"])
        elif snap["phase"] == "skill":
            head = tr("runner_day_title", n=snap["day"])
        elif snap["phase"] == "sheriff":
            head = tr("runner_sheriff_title")
        else:
            head = tr("runner_hunter_title")

        self._queue_head.setText(
            f"{head} · {tr('runner_remaining', n=snap['remaining'])}")

        for slot in snap["slots"]:
            status = slot["status"]
            mark = {"done": "✓", "current": "●", "skip": "✕"}.get(
                status, "○")
            color = {"done": "#b0b3ba", "current": "#c98a1e",
                     "skip": "#c0c3ca"}.get(status, "#3a3d44")
            label = slot["label"]
            if snap["phase"] == "vote":
                label = tr("role_assign_seat", seat=label)
            line = QLabel(f"{mark}  {label}")
            line.setStyleSheet(
                f"color: {color}; font-size: 12px;"
                " background: transparent;"
            )
            self._queue_lay.addWidget(line)

    def _update_next_state(self):
        req = self._req
        if req is None:
            self._btn_next.setText(tr("runner_play_again"))
            self._btn_next.setEnabled(True)
            self._btn_skip.setEnabled(False)
            self._btn_save.setVisible(not self._record_mode)
            self._btn_save.setEnabled(not self._saved)
            if self._saved:
                self._btn_save.setText(tr("runner_log_saved"))
            self._btn_rename.setVisible(self._saved)
            self._btn_rename.setEnabled(self._saved)
            return

        self._btn_save.setVisible(False)
        self._btn_rename.setVisible(False)
        allow_skip = bool(req.get("allow_skip"))
        self._btn_skip.setEnabled(allow_skip)
        self._btn_next.setEnabled(
            self._selected_seat is not None or allow_skip)

    def _render_finished(self):
        winner = self._state.winner if self._state else None
        winner_text = tr(
            "runner_winner_good" if winner == "good"
            else "runner_winner_wolf")
        self._act_title.setText(tr("runner_game_over"))
        self._act_sub.setText(winner_text)
        color = WINNER_COLOR["good" if winner == "good" else "wolf"]
        self._act_sub.setStyleSheet(WINNER_SUB_QSS.format(color=color))

        # 记录模式：对局结束自动写入记录
        if self._record_mode and not self._saved:
            self._on_save_log()

        self._update_side_panel()
        self._update_next_state()
        log.info("模拟结束：%s", winner_text)

    # ==================== 交互 ====================
    @safe_slot
    def _on_seat_clicked(self, seat):
        if self._req is None:
            return
        if seat not in (self._req.get("targets") or []):
            return
        # 再点一次同一个座位 = 取消勾选
        self._selected_seat = None if seat == self._selected_seat else seat
        self._refresh_rows()
        self._update_next_state()

    @safe_slot
    def _on_next(self):
        if self._state is None:
            return
        if self._req is None:
            if self._record_mode:
                assignments = self._prompt_role_assignments(self._board)
                if assignments is None:
                    return
                self._start_game(self._board, assignments=assignments)
            else:
                self._start_game(self._board)
            return

        target = self._selected_seat
        if target is None and not self._req.get("allow_skip"):
            return
        self._submit(target)

    @safe_slot
    def _on_skip(self):
        if self._req is None or not self._req.get("allow_skip"):
            return
        self._submit(None)

    def _submit(self, target):
        req = self._req
        if req is None:
            return
        seat = req["seats"][0]

        before = {p.seat for p in self._state.alive_players()}
        events_from = len(self._state.events)
        if not self._engine.submit(seat, target):
            log.warning("提交被拒绝：seat=%s target=%s req=%s",
                        seat, target, req.get("ability"))
            return

        self._steps.append(self._format_step(req, target))
        self._advance(eliminated_from=before, events_from=events_from)

    def _format_step(self, req, target):
        day = req.get("day", 1)
        seat = req["seats"][0]

        if req["type"] == "night":
            ability = req.get("ability") or ""
            ability_text = tr(ABILITY_LABEL_KEYS.get(ability, ability))
            if target is None:
                return tr("runner_step_night_skip",
                          day=day, ability=ability_text, seat=seat)
            return tr("runner_step_night", day=day, ability=ability_text,
                      seat=seat, target=target)

        if req["type"] == "skill":
            ability = req.get("ability") or ""
            ability_text = tr(ABILITY_LABEL_KEYS.get(ability, ability))
            if target is None:
                return tr("runner_step_skill_skip", day=day,
                          ability=ability_text, seat=seat)
            return tr("runner_step_skill", day=day, ability=ability_text,
                      seat=seat, target=target)

        if req["type"] == "hunter":
            if target is None:
                return tr("runner_step_hunter_skip", seat=seat)
            return tr("runner_step_hunter", seat=seat, target=target)

        if req["type"] == "sheriff_signup":
            if target is None:
                return tr("runner_step_sheriff_no_signup", seat=seat)
            return tr("runner_step_sheriff_signup", seat=seat)

        if req["type"] == "sheriff_vote":
            if target is None:
                return tr("runner_step_sheriff_vote_skip", seat=seat)
            key = ("runner_step_sheriff_pk_vote" if req.get("pk")
                   else "runner_step_sheriff_vote")
            return tr(key, seat=seat, target=target)

        if target is None:
            return tr("runner_step_vote_skip", day=day, seat=seat)
        return tr("runner_step_vote", day=day, seat=seat, target=target)

    @safe_slot
    def _on_save_log(self):
        if self._saved or self._state is None or self._log_adder is None:
            return
        if self._state.winner is None:
            return

        board_name = (self._board or {}).get("name", "")
        today = datetime.now().strftime("%Y-%m-%d")
        winner = self._state.winner
        result = tr(
            "runner_winner_good" if winner == "good" else "runner_winner_wolf")

        log_dict = {
            "name": tr("runner_log_name", board=board_name, date=today),
            "date": today,
            "board_name": board_name,
            "board_total": len(self._state.players),
            "result": result,
            "players": [
                {
                    "seat": p.seat,
                    "name": p.name,
                    "role": p.role_name,
                    "alive": p.alive,
                }
                for p in self._state.players
            ],
            "steps": list(self._steps),
        }
        self._log_adder(log_dict)
        self._saved = True
        self._saved_log_dict = log_dict
        self._btn_save.setText(tr("runner_log_saved"))
        self._btn_save.setEnabled(False)
        self._btn_rename.setVisible(True)
        self._btn_rename.setEnabled(self._log_renamer is not None)
        log.info("模拟对局已写入记录: %s", log_dict["name"])

    @safe_slot
    def _on_rename_log(self):
        if (not self._saved or self._saved_log_dict is None
                or self._log_renamer is None):
            return
        dlg = TextInputDialog(
            self,
            tr("runner_rename_log_title"),
            tr("runner_rename_log_hint"),
            self._saved_log_dict.get("name", ""),
            confirm_text=tr("runner_rename_log_confirm"),
        )
        if dlg.exec() != QDialog.Accepted:
            return
        new_name = dlg.get_text()
        if not new_name or new_name == self._saved_log_dict.get("name", ""):
            return
        if self._log_renamer(self._saved_log_dict, new_name):
            log.info("模拟对局记录已改名: %s", new_name)

    # ==================== 控制按钮 ====================
    @safe_slot
    def _on_restart(self):
        if self._board is None:
            return
        if self._state is not None and not self._engine.is_finished():
            if not ConfirmDialog.ask(
                self,
                tr("runner_restart_title"),
                tr("runner_restart_message"),
                confirm_text=tr("runner_restart_confirm"),
                danger=True,
            ):
                return
        if self._record_mode:
            assignments = self._prompt_role_assignments(self._board)
            if assignments is None:
                return
            self._start_game(self._board, assignments=assignments)
            return
        self._start_game(self._board)

    @safe_slot
    def _on_exit(self):
        if (self._state is not None
                and not self._engine.is_finished()):
            if not ConfirmDialog.ask(
                self,
                tr("runner_exit"),
                tr("runner_exit_message"),
                confirm_text=tr("runner_exit"),
                danger=True,
            ):
                return
        # 记录模式是从 LOG 进来的，退出就回 LOG；
        # 普通对局退出只回到 RUN 的选板页（游戏模拟主界面），不退出 Kits
        was_record = self._record_mode
        self._return_to_setup()
        if was_record:
            self.back_to_log_requested.emit()

    def _return_to_setup(self):
        self._state = None
        self._engine = None
        self._req = None
        self._saved_log_dict = None
        self._record_mode = False
        self._review_mode = False
        self._pending_assignments = None
        self._btn_random_assign.setVisible(True)
        self._record_bar.setVisible(False)
        self._queue_box.setVisible(False)
        self._review_box.setVisible(False)
        self._side_title.setVisible(True)
        self._side_action.setVisible(True)
        self._side_actors.setVisible(True)
        self._btn_back_log.setVisible(False)
        self._btn_change.setVisible(True)
        self._btn_restart.setVisible(True)
        self._btn_exit.setVisible(True)
        self._btn_next.setVisible(True)
        self._btn_skip.setVisible(True)
        self._stack.setCurrentWidget(self._setup_page)
        self._reload_boards()

    # ==================== 记录 / 复盘 ====================
    def enter_record_mode(self):
        """从 LOG 的「添加」进入：本局结束后自动写入记录"""
        self._return_to_setup()
        self._record_mode = True
        self._record_bar.setVisible(True)
        self._stack.setCurrentWidget(self._setup_page)

    def review_record(self, entry):
        """从 LOG 记录进入：只读复盘"""
        entry = entry or {}
        self._state = None
        self._engine = None
        self._req = None
        self._saved_log_dict = None
        self._record_mode = False
        self._review_mode = True

        players = entry.get("players") or []
        self._build_review_seats(players)

        self._act_title.setText(entry.get("name", "") or "—")
        self._act_sub.setStyleSheet(ACT_SUB_QSS)
        self._act_sub.setText(
            entry.get("result", "") or tr("log_no_result"))

        steps = entry.get("steps") or []
        self._side_title.setVisible(False)
        self._side_action.setVisible(False)
        self._side_actors.setVisible(False)
        self._queue_box.setVisible(False)
        self._review_head.setText(
            tr("runner_review_steps", n=len(steps)))
        if steps:
            self._review_text.setText("\n".join(
                f"{i + 1}. {s}" for i, s in enumerate(steps)))
        else:
            self._review_text.setText(tr("log_no_steps"))
        self._review_box.setVisible(True)

        self._btn_next.setVisible(False)
        self._btn_skip.setVisible(False)
        self._btn_save.setVisible(False)
        self._btn_rename.setVisible(False)
        self._btn_change.setVisible(False)
        self._btn_restart.setVisible(False)
        self._btn_exit.setVisible(False)
        self._btn_back_log.setVisible(True)

        self._stack.setCurrentWidget(self._game_page)

    def leave_review(self):
        self._return_to_setup()

    def _build_review_seats(self, players):
        for row in self._rows.values():
            self._seats_grid.removeWidget(row)
            row.deleteLater()
        self._rows = {}

        by_seat = {}
        for p in players:
            try:
                by_seat[int(p.get("seat", 0))] = p
            except (TypeError, ValueError):
                continue

        total = len(by_seat)
        capacity = (SEAT_SLOTS_SMALL if total <= SEAT_SLOTS_SMALL
                    else SEAT_SLOTS_LARGE)
        half = capacity // 2
        self._capacity = capacity

        compact = capacity == SEAT_SLOTS_LARGE
        self._seats_grid.setVerticalSpacing(4 if compact else 6)

        self._seats_grid.removeWidget(self._center_col)
        self._seats_grid.addWidget(self._center_col, 0, 1, half, 1)

        for seat in range(1, capacity + 1):
            mirror = seat > half
            cell = SeatCell(seat, mirror=mirror, compact=compact,
                            parent=self._seats_wrap)
            if mirror:
                grid_col, grid_row = 2, seat - half - 1
            else:
                grid_col, grid_row = 0, seat - 1
            self._seats_grid.addWidget(cell, grid_row, grid_col)
            self._seats_grid.setRowStretch(grid_row, 1)

            p = by_seat.get(seat)
            if p is None:
                cell.set_empty()
            else:
                cell.set_state(
                    p.get("role") or "?",
                    selectable=False, selected=False, acting=False,
                    alive=bool(p.get("alive", True)),
                )
            self._rows[seat] = cell

    @safe_slot
    def _on_back_to_log(self):
        self.back_to_log_requested.emit()

    @safe_slot
    def _on_change_board(self):
        if self._state is not None and not self._engine.is_finished():
            if not ConfirmDialog.ask(
                self,
                tr("runner_change_board"),
                tr("runner_change_board_message"),
                confirm_text=tr("runner_change_board_confirm"),
                danger=True,
            ):
                return
        # 换板子仍留在记录模式，继续记录下一局
        was_record = self._record_mode
        self._return_to_setup()
        if was_record:
            self._record_mode = True
            self._record_bar.setVisible(True)
