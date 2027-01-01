# -*- coding: utf-8 -*-
"""GAMEVIEWER page for browsing saved game records."""

import json
import os
import re
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    Qt, QSize, QPoint, Signal, Slot, QObject, QThread, QTimer, QMetaObject,
    QStandardPaths, QProcess,
)
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import (
    QApplication, QWidget, QLabel, QListWidget, QListWidgetItem, QVBoxLayout,
    QHBoxLayout, QFrame, QStackedWidget, QPushButton, QGridLayout,
    QFileDialog, QDialog, QSizePolicy,
)

from common.i18n import tr
from common.logger import get_logger, safe_slot
from common.step_parser import is_death_event, parse_steps
from ..constants import (
    BTN_PRIMARY_QSS, BTN_SECONDARY_QSS, LOG_PLAYER_DEAD, SCROLL_STYLE,
)
from .. import theme
from ..storage import load_config
from ..widgets import (
    ActionIconButton, ConfirmDialog, FilterSortDialog, MessageDialog,
)
from ..widgets.check_box import CapsuleCheckBox
from ..widgets.number_stepper import FloatStepper
from .runner_page import SEAT_SLOTS_LARGE, SEAT_SLOTS_SMALL, SIDE_WIDTH, SeatCell

log = get_logger(__name__)


def result_style(text):
    """按获胜阵营给结果文字着色：狼人红 / 好人绿 / 其他中性"""
    raw = str(text or "")
    lower = raw.lower()
    if "狼" in raw or "wolf" in lower or "wolve" in lower:
        return ("color: #a81f28; font-size: 13px; font-weight: 700;"
                " background: transparent;")
    if "好人" in raw or "good" in lower:
        return ("color: #2e7d43; font-size: 13px; font-weight: 700;"
                " background: transparent;")
    return ("color: #3a3d44; font-size: 13px; font-weight: 600;"
            " background: transparent;")


class GameViewerPage(QWidget):
    def __init__(self, font_family, parent=None, logs=None):
        super().__init__(parent)
        self._font_family = font_family
        self._logs = []
        self._visible_indices = []      # 当前筛选/排序后的记录下标（列表行顺序）
        self._filter_boards = set()
        self._sort_rule = None
        self.setFont(QFont(font_family))
        self.setStyleSheet("background: transparent;")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self._pages = QStackedWidget()
        self._pages.setStyleSheet("background: transparent;")
        outer.addWidget(self._pages)

        self._browse_page = QWidget()
        self._browse_page.setStyleSheet("background: transparent;")
        root = QHBoxLayout(self._browse_page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 左：图标操作列 + 列表列（与其他页面一致的骨架）
        left_wrap = QWidget()
        left_wrap.setStyleSheet("background: transparent;")
        left_wrap.setMinimumWidth(0)
        left_wrap.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        left_layout = QHBoxLayout(left_wrap)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)

        left_bar = QWidget()
        left_bar.setFixedWidth(theme.LIST_BAR_WIDTH)
        left_bar.setStyleSheet("background: transparent;")
        bar_lay = QVBoxLayout(left_bar)
        bar_lay.setContentsMargins(8, 12, 8, 12)
        bar_lay.setSpacing(6)

        self._btn_filter = ActionIconButton("filter", tr("action_filter"))
        self._btn_filter.clicked.connect(self._on_filter)
        bar_lay.addStretch(1)
        bar_lay.addWidget(self._btn_filter)
        bar_lay.addStretch(1)
        left_layout.addWidget(left_bar)

        list_col = QWidget()
        list_col.setStyleSheet("background: transparent;")
        list_col.setMinimumWidth(0)
        left = QVBoxLayout(list_col)
        left.setContentsMargins(*theme.LIST_COL_MARGINS)
        left.setSpacing(theme.LIST_SPACING)

        self._count = QLabel()
        self._count.setStyleSheet(theme.HINT_QSS)
        left.addWidget(self._count)

        self._list_stack = QStackedWidget()
        self._list_stack.setStyleSheet("background: transparent;")

        self._records = QListWidget()
        self._records.setMinimumWidth(160)
        self._records.setStyleSheet(
            theme.LIST_VIEW_QSS + SCROLL_STYLE)
        self._records.currentRowChanged.connect(self._on_record_selected)
        self._list_stack.addWidget(self._records)

        hint_page = QWidget()
        hint_page.setStyleSheet("background: transparent;")
        hint_lay = QVBoxLayout(hint_page)
        hint_lay.addStretch(1)
        self._empty_hint = QLabel(tr("list_empty"))
        self._empty_hint.setAlignment(Qt.AlignCenter)
        self._empty_hint.setWordWrap(True)
        self._empty_hint.setStyleSheet(theme.SUBTLE_QSS)
        hint_lay.addWidget(self._empty_hint)
        hint_lay.addStretch(1)
        self._list_stack.addWidget(hint_page)

        left.addWidget(self._list_stack, 1)
        left_layout.addWidget(list_col, 1)
        root.addWidget(left_wrap, 2)

        divider = QWidget()
        divider.setFixedWidth(1)
        divider.setStyleSheet(theme.DIVIDER_QSS)
        root.addWidget(divider)

        self._detail_stack = QStackedWidget()
        self._detail_stack.setStyleSheet("background: transparent;")
        empty_page = QWidget()
        empty_page.setStyleSheet("background: transparent;")
        empty_layout = QVBoxLayout(empty_page)
        empty_layout.addStretch(1)

        self._empty_title = QLabel(tr("viewer_empty_title"))
        self._empty_title.setAlignment(Qt.AlignCenter)
        self._empty_title.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 16px; font-weight: bold;"
            " background: transparent;"
        )
        self._empty_desc = QLabel(tr("viewer_empty_desc"))
        self._empty_desc.setWordWrap(True)
        self._empty_desc.setAlignment(Qt.AlignCenter)
        self._empty_desc.setStyleSheet(theme.SUBTLE_QSS)
        empty_layout.addWidget(self._empty_title)
        empty_layout.addWidget(self._empty_desc)
        empty_layout.addStretch(1)
        self._detail_stack.addWidget(empty_page)

        record_page = QWidget()
        record_page.setStyleSheet("background: transparent;")
        detail = QVBoxLayout(record_page)
        detail.setContentsMargins(*theme.DETAIL_MARGINS)
        detail.setSpacing(10)
        self._header = QFrame()
        self._header.setObjectName("uiCard")
        self._header.setStyleSheet(theme.CARD_QSS)
        header_lay = QVBoxLayout(self._header)
        header_lay.setContentsMargins(*theme.DETAIL_CARD_MARGINS)
        header_lay.setSpacing(5)

        self._name = QLabel()
        self._name.setWordWrap(True)
        self._name.setStyleSheet(theme.TITLE_QSS)
        header_lay.addWidget(self._name)

        self._meta = QLabel()
        self._meta.setStyleSheet(theme.SUBTLE_QSS)
        header_lay.addWidget(self._meta)

        self._result = QLabel()
        self._result.setWordWrap(True)
        self._result.setStyleSheet(
            "color: #3a3d44; font-size: 13px; font-weight: 600;"
            " background: transparent;"
        )
        header_lay.addWidget(self._result)
        detail.addWidget(self._header)

        options = QFrame()
        options.setObjectName("uiCard")
        options.setStyleSheet(theme.CARD_QSS)
        options_lay = QVBoxLayout(options)
        options_lay.setContentsMargins(*theme.DETAIL_CARD_MARGINS)
        options_lay.setSpacing(10)

        auto_row = QHBoxLayout()
        auto_row.setSpacing(10)
        self._auto_next = CapsuleCheckBox(tr("viewer_auto_next"))
        self._auto_next.setChecked(True)
        auto_row.addWidget(self._auto_next)
        auto_row.addStretch(1)

        self._interval_label = QLabel(tr("viewer_step_interval"))
        self._interval_label.setStyleSheet(
            f"QLabel {{ color: {theme.MUTED}; font-size: 12px;"
            " background: transparent; }"
            f" QLabel:disabled {{ color: {theme.FAINT}; }}"
        )
        auto_row.addWidget(self._interval_label)
        self._interval = FloatStepper(
            self._font_family, value=2.0, minimum=0.5, maximum=10.0,
            step=0.5, decimals=1, suffix=" s",
        )
        auto_row.addWidget(self._interval)
        options_lay.addLayout(auto_row)
        self._auto_next.toggled.connect(self._interval.setEnabled)
        self._auto_next.toggled.connect(self._interval_label.setEnabled)

        # 设置里的回放默认值（自动播放 / 间隔）
        cfg = load_config()
        auto_default = cfg.get("viewer_auto_next", True) is not False
        try:
            interval_default = float(cfg.get("viewer_interval", 2.0))
        except (TypeError, ValueError):
            interval_default = 2.0
        interval_default = min(10.0, max(0.5, interval_default))
        self._auto_next.setChecked(auto_default)
        self._interval.setValue(interval_default)
        self._interval.setEnabled(auto_default)
        self._interval_label.setEnabled(auto_default)

        self._record_local = CapsuleCheckBox(tr("viewer_record_local"))
        options_lay.addWidget(self._record_local, 0, Qt.AlignLeft)
        record_hint = QLabel(tr("viewer_record_local_hint"))
        record_hint.setWordWrap(True)
        record_hint.setStyleSheet("""
            QLabel {
                color: #7a7d85;
                font-size: 11px;
                background: #f7f8fa;
                border: 1px solid rgba(0, 0, 0, 10);
                border-radius: 8px;
                padding: 8px 10px;
            }
        """)
        options_lay.addWidget(record_hint)
        detail.addWidget(options)

        self._open_replay = QPushButton(tr("viewer_go"))
        self._open_replay.setCursor(Qt.PointingHandCursor)
        self._open_replay.setFixedSize(140, 40)
        self._open_replay.setStyleSheet(BTN_PRIMARY_QSS)
        self._open_replay.clicked.connect(self._open_selected_replay)
        detail.addWidget(self._open_replay, 0, Qt.AlignRight)
        detail.addStretch(1)
        self._detail_stack.addWidget(record_page)
        root.addWidget(self._detail_stack, 3)

        self._set_entry_visible(False)
        self._pages.addWidget(self._browse_page)
        self._replay_page = GameReplayPage(font_family, self)
        self._replay_page.back_requested.connect(self._return_to_browse)
        self._pages.addWidget(self._replay_page)
        self.set_logs(logs or [])

    def _set_entry_visible(self, visible):
        self._detail_stack.setCurrentIndex(1 if visible else 0)

    def _render_entry(self, entry):
        raw_players = entry.get("players")
        players = raw_players if isinstance(raw_players, list) else []
        self._name.setText(str(entry.get("name", "") or "—"))
        self._meta.setText(
            f"{entry.get('date', '') or tr('log_no_date')}  ·  "
            f"{entry.get('board_name', '') or tr('log_no_board')}  ·  "
            f"{tr('log_card_players', n=len(players))}"
        )
        result_text = str(entry.get("result", "") or tr("log_no_result"))
        self._result.setText(result_text)
        self._result.setStyleSheet(result_style(result_text))
        self._set_entry_visible(True)

    def _record_index(self, row):
        """列表行号 → self._logs 下标（被筛选隐藏时返回 None）"""
        if 0 <= row < len(self._visible_indices):
            return self._visible_indices[row]
        return None

    def _current_entry(self):
        real = self._record_index(self._records.currentRow())
        return self._logs[real] if real is not None else None

    def _on_record_selected(self, row):
        real = self._record_index(row)
        if real is not None:
            self._render_entry(self._logs[real])
        else:
            self._set_entry_visible(False)

    def _visible_record_indices(self):
        """按当前筛选/排序规则返回要显示的记录下标"""
        from .log_manager import _entry_total

        indices = list(range(len(self._logs)))
        if self._filter_boards:
            indices = [
                i for i in indices
                if (self._logs[i].get("board_name") or "") in self._filter_boards
            ]
        rule = self._sort_rule or {}
        field = rule.get("field")
        if field == "name":
            indices.sort(key=lambda i: str(self._logs[i].get("name") or ""))
        elif field == "date":
            indices.sort(key=lambda i: str(self._logs[i].get("date") or ""))
        elif field == "total":
            indices.sort(key=lambda i: _entry_total(self._logs[i]))
        if rule.get("reverse"):
            indices.reverse()
        return indices

    def _apply_view(self, current=None):
        """按筛选/排序重建记录列表，并尽量保持 current 这条记录的选中状态"""
        self._visible_indices = self._visible_record_indices()
        self._records.blockSignals(True)
        self._records.clear()
        for real in self._visible_indices:
            entry = self._logs[real]
            name = entry.get("name", "") or "—"
            meta = (
                f"{entry.get('date', '') or tr('log_no_date')}  ·  "
                f"{entry.get('board_name', '') or tr('log_no_board')}"
            )
            item = QListWidgetItem(f"{name}\n{meta}")
            item.setSizeHint(QSize(0, 58))
            self._records.addItem(item)

        selected = -1
        if current is not None:
            try:
                real = self._logs.index(current)
                selected = self._visible_indices.index(real)
            except ValueError:
                selected = -1
        if selected < 0 and self._visible_indices:
            selected = 0
        self._records.setCurrentRow(selected)
        self._records.blockSignals(False)
        self._count.setText(tr("log_count_summary", n=len(self._logs)))

        if self._visible_indices:
            self._list_stack.setCurrentIndex(0)
        else:
            self._empty_hint.setText(
                tr("list_no_match") if self._logs else tr("list_empty"))
            self._list_stack.setCurrentIndex(1)
        self._on_record_selected(selected)

    def set_logs(self, logs):
        current = self._current_entry()
        self._logs = [dict(entry) for entry in (logs or [])
                      if isinstance(entry, dict)]
        self._apply_view(current)

    def select_entry(self, entry):
        try:
            index = self._logs.index(entry)
        except ValueError:
            index = -1
        if index < 0:
            # 列表尚未同步到这条记录时，也走完整回放入口（应用自动/录制设置）
            entry = entry if isinstance(entry, dict) else {}
            self._open_replay_entry(entry)
            return
        if index not in self._visible_indices:
            # 被当前筛选隐藏：直接打开回放，不打扰当前筛选条件
            self._open_replay_entry(self._logs[index])
            return
        row = self._visible_indices.index(index)
        if self._records.currentRow() == row:
            self._render_entry(self._logs[index])
        else:
            self._records.setCurrentRow(row)
        self._open_selected_replay()

    @safe_slot
    def _on_filter(self):
        from .log_manager import LOG_SORT_FIELDS

        boards = sorted({
            (e.get("board_name") or "").strip()
            for e in self._logs if (e.get("board_name") or "").strip()
        })
        options = [(b, b) for b in boards]
        sort_fields = [
            {"id": f["id"], "label": tr(f["label_key"])}
            for f in LOG_SORT_FIELDS
        ]
        dlg = FilterSortDialog(
            self,
            tr("filter_sort_title"),
            options,
            sort_fields,
            checked_tags=self._filter_boards,
            sort_rule=self._sort_rule,
        )
        if dlg.exec() != QDialog.Accepted:
            return
        boards_checked, rule = dlg.get_result()
        self._filter_boards = set(boards_checked)
        self._sort_rule = rule
        self._apply_view(self._current_entry())
        log.info("回放记录筛选=%s, 排序=%s",
                 self._filter_boards, self._sort_rule)

    def _open_selected_replay(self):
        real = self._record_index(self._records.currentRow())
        if real is None:
            return
        self._open_replay_entry(self._logs[real])

    def _open_replay_entry(self, entry):
        video_path = None
        json_path = None
        auto_next = self._auto_next.isChecked()
        interval = self._interval.value()
        if self._record_local.isChecked():
            paths = self._choose_recording_paths(entry)
            if paths is None:
                return
            video_path, json_path = paths
            if not self._write_replay_json(
                    json_path, entry, auto_next, interval):
                return

        self._replay_page.load_entry(entry)
        self._pages.setCurrentWidget(self._replay_page)
        self._replay_page.begin_playback(
            auto_next, interval, video_path, json_path, entry,
        )

    def _choose_recording_paths(self, entry):
        raw_name = entry.get("name") if isinstance(entry, dict) else None
        name = re.sub(r'[<>:"/\\|?*]+', "_", str(raw_name or "replay"))
        name = name.strip(" .") or "replay"
        # 默认保存位置：优先使用设置里的录制目录，无效则回退系统「视频」文件夹
        cfg = load_config()
        base_dir = str(cfg.get("record_dir") or "").strip()
        if not base_dir or not os.path.isdir(base_dir):
            base_dir = (
                QStandardPaths.writableLocation(
                    QStandardPaths.MoviesLocation)
                or str(Path.home())
            )
        suggested = str(Path(base_dir) / f"{name}.mp4")
        video_path, _ = QFileDialog.getSaveFileName(
            self, tr("viewer_record_dialog_title"), suggested,
            tr("viewer_mp4_filter"),
        )
        if not video_path:
            return None
        video = Path(video_path)
        if video.suffix.lower() != ".mp4":
            video = video.with_suffix(".mp4")
        json_file = video.with_suffix(".json")

        if (video.exists() or json_file.exists()) and not ConfirmDialog.ask(
                self, tr("viewer_overwrite_title"),
                tr("viewer_overwrite_message", video=str(video),
                   data=str(json_file)),
                confirm_text=tr("viewer_overwrite_confirm"),
                danger=True):
            return None
        return str(video), str(json_file)

    def _write_replay_json(self, path, entry, auto_next, interval):
        data = {
            "logs": [entry],
            "playback": {
                "auto_next": bool(auto_next),
                "interval_seconds": interval,
                "recorded_at": datetime.now().isoformat(timespec="seconds"),
            },
        }
        try:
            with open(path, "w", encoding="utf-8") as file:
                json.dump(data, file, ensure_ascii=False, indent=2)
        except (OSError, TypeError, ValueError) as error:
            log.exception("写入回放 JSON 失败: %s", error)
            MessageDialog.show_warning(
                self, tr("viewer_record_error_title"), str(error))
            return False
        return True

    def _return_to_browse(self):
        self._pages.setCurrentWidget(self._browse_page)

    def hideEvent(self, event):
        # 切走 VIEW Tab（或收起 Kits）时停止回放/录制并回到记录列表，
        # 避免隐藏状态下继续自动播放或录制到过期的记录
        replay = getattr(self, "_replay_page", None)
        if replay is not None:
            replay.stop_playback()
        self._pages.setCurrentWidget(self._browse_page)
        super().hideEvent(event)


class _FfmpegWorker(QObject):
    """在独立线程中持有 QProcess 启动 FFmpeg。

    启动 ffmpeg 时（首次运行的杀毒扫描、PATH 查找等）CreateProcess 可能长时
    间阻塞；放在工作线程里不会卡住界面，也不会让用户误以为程序卡死而关掉。
    所有回调都带 session_id，界面层据此丢弃过期回放会话的结果。
    """

    started = Signal(int)
    failedToStart = Signal(int, str)
    finished = Signal(int, int, int)
    outputReady = Signal(int, str)
    bytesWritten = Signal(int, int)

    def __init__(self):
        super().__init__()
        self._process = None
        self._session_id = 0
        self._close_on_start = False

    @Slot(int, str, list)
    def start(self, session_id, program, arguments):
        self._drop_current()
        self._session_id = session_id
        self._close_on_start = False
        process = QProcess(self)
        process.setProcessChannelMode(
            QProcess.ProcessChannelMode.MergedChannels)
        process.readyReadStandardOutput.connect(self._on_stdout)
        process.started.connect(self._on_started)
        process.errorOccurred.connect(self._on_error)
        process.finished.connect(self._on_finished)
        process.bytesWritten.connect(self._on_bytes_written)
        self._process = process
        process.start(program, arguments)

    @Slot(int, bytes)
    def write_frame(self, session_id, frame):
        process = self._process
        if process is None or session_id != self._session_id:
            return
        if process.state() == QProcess.ProcessState.Running:
            process.write(frame)

    @Slot(int)
    def close_write(self, session_id):
        process = self._process
        if process is None or session_id != self._session_id:
            return
        state = process.state()
        if state == QProcess.ProcessState.Running:
            process.closeWriteChannel()
        elif state == QProcess.ProcessState.Starting:
            self._close_on_start = True

    @Slot()
    def shutdown(self):
        process = self._process
        self._process = None
        self._close_on_start = True
        if process is None:
            return
        try:
            if process.state() == QProcess.ProcessState.Running:
                process.closeWriteChannel()
                process.waitForFinished(1000)
            elif process.state() != QProcess.ProcessState.NotRunning:
                process.kill()
                process.waitForFinished(500)
        except RuntimeError:
            pass

    def _drop_current(self):
        process = self._process
        self._process = None
        if process is None:
            return
        try:
            if process.state() != QProcess.ProcessState.NotRunning:
                process.kill()
                process.waitForFinished(500)
        except RuntimeError:
            pass
        process.deleteLater()

    def _on_started(self):
        process = self.sender()
        if process is None or process is not self._process:
            return
        if self._close_on_start:
            # 启动完成前就已被要求停止（返回/切换会话），直接关闭管道
            self._close_on_start = False
            process.closeWriteChannel()
            return
        self.started.emit(self._session_id)

    def _on_bytes_written(self, count):
        if self.sender() is not self._process:
            return
        self.bytesWritten.emit(self._session_id, int(count))

    def _on_stdout(self):
        process = self._process
        if process is None:
            return
        text = bytes(process.readAllStandardOutput()).decode(
            "utf-8", errors="replace")
        if text:
            self.outputReady.emit(self._session_id, text)

    def _on_error(self, error):
        process = self.sender()
        if process is None or process is not self._process:
            return
        if error != QProcess.ProcessError.FailedToStart:
            return
        message = process.errorString()
        session_id = self._session_id
        self._process = None
        process.deleteLater()
        self.failedToStart.emit(session_id, message)

    def _on_finished(self, exit_code, exit_status):
        process = self.sender()
        if process is None or process is not self._process:
            return
        text = bytes(process.readAllStandardOutput()).decode(
            "utf-8", errors="replace")
        session_id = self._session_id
        self._process = None
        if text:
            self.outputReady.emit(session_id, text)
        process.deleteLater()
        status_value = getattr(exit_status, "value", 0)
        self.finished.emit(session_id, int(exit_code), int(status_value))


class GameReplayPage(QWidget):
    back_requested = Signal()
    _startRecorderRequested = Signal(int, str, list)
    _writeFrameRequested = Signal(int, bytes)
    _closeRecorderRequested = Signal(int)
    _shutdownRecorderRequested = Signal()

    def __init__(self, font_family, parent=None):
        super().__init__(parent)
        self._font_family = font_family
        self.setFont(QFont(font_family))
        self._steps = []
        self._step_index = -1
        self._players_by_seat = {}
        self._death_at_step = {}
        self._untracked_dead = set()
        self._rows = {}
        self._interval_ms = 2000
        # 会话编号：每次 stop_playback / begin_playback 自增，
        # 用来丢弃上一个回放会话遗留的 FFmpeg 进程回调
        self._session_id = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._show_next)
        self._short_playback_timer = QTimer(self)
        self._short_playback_timer.setSingleShot(True)
        self._short_playback_timer.timeout.connect(self._finish_playback)
        self._auto_next = False
        self._recording_start_pending = False
        self._recording_requested = False
        self._recording_failed = False
        self._show_record_notice = False
        self._pending_back = False
        self._video_path = None
        self._json_path = None
        self._ffmpeg_output = ""
        self._recorder_running = False
        self._recorder_bytes_queued = 0
        self._recording_frame_size = QSize()
        self._recording_frame_bytes = 0
        self._recording_error_shown = False
        self._skipped_recording_frames = 0
        # FFmpeg 进程放在独立线程里启动，避免首次启动耗时卡住界面
        self._ffmpeg_thread = QThread(self)
        self._ffmpeg_worker = _FfmpegWorker()
        self._ffmpeg_worker.moveToThread(self._ffmpeg_thread)
        self._startRecorderRequested.connect(self._ffmpeg_worker.start)
        self._writeFrameRequested.connect(self._ffmpeg_worker.write_frame)
        self._closeRecorderRequested.connect(self._ffmpeg_worker.close_write)
        self._shutdownRecorderRequested.connect(self._ffmpeg_worker.shutdown)
        self._ffmpeg_worker.started.connect(
            self._on_recording_process_started)
        self._ffmpeg_worker.failedToStart.connect(
            self._on_recording_process_error)
        self._ffmpeg_worker.finished.connect(
            self._on_recording_process_finished)
        self._ffmpeg_worker.outputReady.connect(self._on_recording_output)
        self._ffmpeg_worker.bytesWritten.connect(
            self._on_recording_bytes_written)
        self._ffmpeg_thread.start()
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._shutdown_recorder_thread)
        self._recording_frame_timer = QTimer(self)
        self._recording_frame_timer.setInterval(67)
        self._recording_frame_timer.timeout.connect(
            self._capture_recording_frame)
        self._recording_finish_timer = QTimer(self)
        self._recording_finish_timer.setSingleShot(True)
        self._recording_finish_timer.timeout.connect(
            self._stop_completed_recording)
        self.setStyleSheet("background: transparent;")

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        side = QWidget()
        side.setFixedWidth(SIDE_WIDTH)
        side.setStyleSheet("background: transparent;")
        side_lay = QVBoxLayout(side)
        side_lay.setContentsMargins(4, 4, 10, 4)
        side_lay.setSpacing(8)

        side_title = QLabel(tr("viewer_step_title"))
        side_title.setWordWrap(True)
        side_title.setStyleSheet(
            "color: #6a6d74; font-size: 12px; font-weight: bold;"
            " background: transparent;"
        )
        side_lay.addWidget(side_title)

        self._counter = QLabel()
        self._counter.setWordWrap(True)
        self._counter.setStyleSheet(
            "color: #1a1d24; font-size: 14px; font-weight: bold;"
            " background: transparent;"
        )
        side_lay.addWidget(self._counter)

        self._phase = QLabel()
        self._phase.setWordWrap(True)
        self._phase.setStyleSheet(
            "color: #6a6d74; font-size: 12px; background: transparent;"
        )
        side_lay.addWidget(self._phase)

        readonly_hint = QLabel(tr("viewer_read_only"))
        readonly_hint.setWordWrap(True)
        readonly_hint.setStyleSheet(
            "color: #909098; font-size: 11px; background: transparent;"
        )
        side_lay.addWidget(readonly_hint)
        side_lay.addStretch(1)

        self._back_button = QPushButton(tr("viewer_back_to_records"))
        self._back_button.setCursor(Qt.PointingHandCursor)
        self._back_button.setFixedHeight(34)
        self._back_button.setStyleSheet(BTN_SECONDARY_QSS)
        self._back_button.clicked.connect(self._request_back)
        side_lay.addWidget(self._back_button)
        root.addWidget(side)

        divider = QWidget()
        divider.setFixedWidth(1)
        divider.setStyleSheet("background: rgba(0, 0, 0, 30);")
        root.addWidget(divider)

        center = QWidget()
        center.setStyleSheet("background: transparent;")
        center_lay = QVBoxLayout(center)
        center_lay.setContentsMargins(8, 6, 8, 6)
        center_lay.setSpacing(0)

        self._seats_wrap = QWidget()
        self._seats_wrap.setStyleSheet("background: transparent;")
        self._seats_grid = QGridLayout(self._seats_wrap)
        self._seats_grid.setContentsMargins(0, 0, 0, 0)
        self._seats_grid.setHorizontalSpacing(10)
        self._seats_grid.setVerticalSpacing(6)
        self._seats_grid.setColumnStretch(0, 1)
        self._seats_grid.setColumnStretch(2, 1)
        self._seats_grid.setColumnMinimumWidth(1, 236)
        center_lay.addWidget(self._seats_wrap, 1)

        self._center_col = QWidget()
        self._center_col.setStyleSheet("background: transparent;")
        center_col_lay = QVBoxLayout(self._center_col)
        center_col_lay.setContentsMargins(4, 6, 4, 4)
        center_col_lay.setSpacing(8)

        self._name = QLabel()
        self._name.setAlignment(Qt.AlignCenter)
        self._name.setWordWrap(True)
        self._name.setStyleSheet(
            "color: #1a1d24; font-size: 16px; font-weight: bold;"
            " background: transparent;"
        )
        center_col_lay.addWidget(self._name)

        self._result = QLabel()
        self._result.setAlignment(Qt.AlignCenter)
        self._result.setWordWrap(True)
        self._result.setStyleSheet(
            "color: #6a6d74; font-size: 12px; background: transparent;"
        )
        center_col_lay.addWidget(self._result)

        center_col_lay.addStretch(1)

        self._action = QLabel()
        self._action.setAlignment(Qt.AlignCenter)
        self._action.setWordWrap(True)
        self._action.setStyleSheet(
            "color: #1a1d24; font-size: 16px; font-weight: 600;"
            " background: transparent;"
        )
        center_col_lay.addWidget(self._action)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        self._previous = QPushButton(tr("viewer_previous_step"))
        self._previous.setCursor(Qt.PointingHandCursor)
        self._previous.setFixedHeight(36)
        self._previous.setStyleSheet(BTN_SECONDARY_QSS)
        self._previous.clicked.connect(self._show_previous)
        controls.addWidget(self._previous)

        self._next = QPushButton(tr("viewer_next_step"))
        self._next.setCursor(Qt.PointingHandCursor)
        self._next.setFixedHeight(36)
        self._next.setStyleSheet(BTN_PRIMARY_QSS)
        self._next.clicked.connect(self._on_next_clicked)
        controls.addWidget(self._next)
        center_col_lay.addLayout(controls)

        self._seats_grid.addWidget(self._center_col, 0, 1, 6, 1)
        root.addWidget(center, 1)

    def load_entry(self, entry):
        self.stop_playback()
        entry = entry if isinstance(entry, dict) else {}
        raw_steps = entry.get("steps")
        if not isinstance(raw_steps, list):
            raw_steps = []
        self._steps = []
        for phase in parse_steps(
                raw_steps,
                general_phase=tr("log_phase_general"),
                night_fmt=tr("runner_night_title"),
                day_fmt=tr("runner_day_title")):
            self._steps.extend(
                (phase["phase"], str(line)) for line in phase["lines"]
            )
        self._step_index = 0 if self._steps else -1
        self._name.setText(str(entry.get("name", "") or "—"))
        result_text = str(entry.get("result", "") or tr("log_no_result"))
        self._result.setText(result_text)
        self._result.setStyleSheet(result_style(result_text))
        self._build_seats(entry.get("players") or [])
        self._render_step()

    def begin_playback(
        self, auto_next, interval_seconds, video_path=None, json_path=None,
        entry=None,
    ):
        self._session_id += 1
        self._auto_next = bool(auto_next)
        self._interval_ms = int(round(interval_seconds * 1000))
        self._video_path = video_path
        self._json_path = json_path
        self._entry = dict(entry or {})
        self._recording_failed = False
        self._show_record_notice = bool(video_path)
        self._pending_back = False
        self._recording_error_shown = False
        self._skipped_recording_frames = 0
        self._recording_requested = False
        self._recorder_running = False
        self._recorder_bytes_queued = 0
        if video_path:
            self._recording_start_pending = True
            QTimer.singleShot(300, self._start_local_recording)
        else:
            self._start_auto_playback()

    def _grab_frame_image(self):
        """抓取回放页画面并铺上与主界面一致的白色底。

        回放页自身样式是透明背景（白底由外层 KitsPage 绘制），直接 grab()
        得到的是透明像素，录进视频会变成全黑；这里把页面重绘到白色底图上，
        保证录像观感与界面一致。
        """
        ratio = self.devicePixelRatioF() or 1.0
        width = max(1, int(round(self.width() * ratio)))
        height = max(1, int(round(self.height() * ratio)))
        image = QImage(width, height, QImage.Format.Format_RGBA8888)
        image.setDevicePixelRatio(ratio)
        image.fill(QColor(255, 255, 255))
        painter = QPainter(image)
        self.render(painter, QPoint(0, 0))
        painter.end()
        return image

    def _start_local_recording(self):
        if not self._recording_start_pending:
            return
        self._recording_start_pending = False

        image = self._grab_frame_image()
        if image.isNull():
            self._report_recording_start_error(
                tr("viewer_recorder_not_started",
                   data=self._json_path or ""))
            return

        self._recording_frame_size = image.size()
        self._recording_frame_bytes = image.sizeInBytes()
        self._ffmpeg_output = ""
        self._recorder_running = False
        self._recorder_bytes_queued = 0
        width, height = image.width(), image.height()
        arguments = [
            "-y", "-hide_banner", "-loglevel", "error",
            "-f", "rawvideo", "-pixel_format", "rgba",
            "-video_size", f"{width}x{height}", "-framerate", "15",
            "-i", "pipe:0", "-an",
            "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            self._video_path,
        ]
        # FFmpeg 可执行文件：设置里指定了就用指定路径，否则用 PATH 中的 ffmpeg
        cfg = load_config()
        program = str(cfg.get("ffmpeg_path") or "").strip() or "ffmpeg"
        self._recording_requested = True
        log.info("开始录制 GAMEVIEWER 回放: %s（FFmpeg: %s）",
                 self._video_path, program)
        self._startRecorderRequested.emit(
            self._session_id, program, arguments)

    def _shutdown_recorder_thread(self):
        """应用退出时收尾录制线程，防止遗留 ffmpeg 进程或 QThread 告警"""
        try:
            self.stop_playback()
        except RuntimeError:
            pass
        try:
            if self._ffmpeg_thread.isRunning():
                QMetaObject.invokeMethod(
                    self._ffmpeg_worker, "shutdown",
                    Qt.ConnectionType.BlockingQueuedConnection,
                )
        except RuntimeError:
            pass
        self._ffmpeg_thread.quit()
        self._ffmpeg_thread.wait(2000)

    def _report_recording_start_error(self, message):
        self._recording_failed = True
        self._recording_requested = False
        self._recording_frame_timer.stop()
        self._recording_error_shown = True
        log.error("无法开始 GAMEVIEWER 回放录制: %s", message)
        MessageDialog.show_warning(
            self, tr("viewer_record_error_title"), message)
        if self._pending_back:
            self._pending_back = False
            self.back_requested.emit()
        else:
            self._start_auto_playback()

    def _on_recording_process_started(self, session_id):
        if session_id != self._session_id or not self._recording_requested:
            return
        self._recorder_running = True
        log.debug("FFmpeg 录制进程已启动（会话 %s）", session_id)
        self._recording_frame_timer.start()
        self._capture_recording_frame()
        self._start_auto_playback()

    def _on_recording_output(self, session_id, text):
        if session_id != self._session_id:
            return
        self._ffmpeg_output = (self._ffmpeg_output + text)[-4000:]

    def _on_recording_bytes_written(self, session_id, count):
        if session_id != self._session_id:
            return
        self._recorder_bytes_queued = max(
            0, self._recorder_bytes_queued - int(count))

    def _capture_recording_frame(self):
        if not self._recording_requested or not self._recorder_running:
            return
        if self._recorder_bytes_queued > self._recording_frame_bytes * 10:
            self._skipped_recording_frames += 1
            return

        image = self._grab_frame_image()
        if image.size() != self._recording_frame_size:
            image = image.scaled(
                self._recording_frame_size, Qt.IgnoreAspectRatio,
                Qt.SmoothTransformation,
            )
        frame = image.bits().tobytes()
        if len(frame) != self._recording_frame_bytes:
            self._report_recording_error(
                tr("viewer_recorder_not_started"))
            return
        self._recorder_bytes_queued += len(frame)
        self._writeFrameRequested.emit(self._session_id, frame)

    def _on_recording_process_error(self, session_id, error_string):
        """FFmpeg 进程启动失败（FailedToStart）"""
        if session_id != self._session_id:
            return
        self._recorder_running = False
        message = tr(
            "viewer_ffmpeg_start_failed",
            error=error_string,
            data=self._json_path or "",
        )
        self._report_recording_start_error(message)

    def _start_auto_playback(self):
        if self._auto_next and len(self._steps) > 1:
            self._timer.start(self._interval_ms)
        elif self._recording_requested and len(self._steps) <= 1:
            self._short_playback_timer.start(1200)

    def _report_recording_error(self, error_string):
        self._recording_failed = True
        self._recording_error_shown = True
        self._timer.stop()
        message = tr(
            "viewer_recording_failed",
            error=error_string or tr("viewer_recorder_not_started"),
            data=self._json_path or "",
        )
        log.error("GAMEVIEWER 录制失败: %s", message)
        MessageDialog.show_warning(
            self, tr("viewer_record_error_title"), message)
        self._stop_recording(show_notice=False)

    def _on_recording_process_finished(self, session_id, exit_code,
                                       _exit_status):
        if session_id != self._session_id:
            # 上一个回放会话遗留的录制结果，直接忽略
            if not self._recording_requested:
                self._recorder_running = False
                self._recorder_bytes_queued = 0
            return
        self._recorder_running = False
        self._recorder_bytes_queued = 0
        self._recording_frame_timer.stop()
        error = self._ffmpeg_output.strip()
        self._finish_recording(exit_code, error)

    def _stop_recording(self, show_notice):
        self._show_record_notice = bool(show_notice)
        if not self._recording_requested:
            return
        self._recording_frame_timer.stop()
        self._closeRecorderRequested.emit(self._session_id)

    def _finish_recording(self, exit_code, error):
        self._recording_requested = False
        self._recorder_running = False
        self._recorder_bytes_queued = 0

        video = Path(self._video_path)
        video_ready = False
        if exit_code == 0:
            try:
                video_ready = video.is_file() and video.stat().st_size > 0
            except OSError as error:
                log.error("检查 GAMEVIEWER 视频文件失败: %s", error)

        if exit_code != 0:
            self._recording_failed = True
            if not self._recording_error_shown:
                message = tr(
                    "viewer_recording_failed",
                    error=error or tr("viewer_recorder_not_started"),
                    data=self._json_path or "",
                )
                log.error("GAMEVIEWER 录制失败: %s", message)
                if self._show_record_notice:
                    MessageDialog.show_warning(
                        self, tr("viewer_record_error_title"), message)
        elif self._skipped_recording_frames:
            log.warning(
                "GAMEVIEWER 录制时跳过了 %s 帧",
                self._skipped_recording_frames,
            )

        if self._show_record_notice:
            if exit_code == 0 and not self._recording_failed and video_ready:
                MessageDialog.show_info(
                    self, tr("viewer_record_saved_title"),
                    tr("viewer_record_saved_message",
                       video=str(video), data=self._json_path or ""),
                )
            elif exit_code == 0 and not self._recording_failed:
                MessageDialog.show_warning(
                    self, tr("viewer_record_error_title"),
                    tr("viewer_video_missing", video=str(video)),
                )
        log.info("GAMEVIEWER 回放录制结束: %s", self._video_path)
        if self._pending_back:
            self._pending_back = False
            self.back_requested.emit()

    def _finish_playback(self):
        self._timer.stop()
        self._short_playback_timer.stop()
        if self._recording_requested:
            self._recording_finish_timer.start(1000)

    def _stop_completed_recording(self):
        self._stop_recording(show_notice=True)

    def stop_playback(self):
        # 结束当前回放会话，使上一个会话残留的 FFmpeg 回调全部失效
        self._session_id += 1
        self._timer.stop()
        self._short_playback_timer.stop()
        self._recording_finish_timer.stop()
        self._recording_start_pending = False
        self._pending_back = False
        if self._recording_requested:
            self._stop_recording(show_notice=False)
            self._recording_requested = False

    def _request_back(self):
        self._timer.stop()
        self._short_playback_timer.stop()
        self._recording_finish_timer.stop()
        self._recording_start_pending = False
        if self._recording_requested:
            self._pending_back = True
            self._stop_recording(show_notice=False)
        else:
            self.back_requested.emit()

    def hideEvent(self, event):
        self.stop_playback()
        super().hideEvent(event)

    def _build_seats(self, players):
        while self._seats_grid.count():
            item = self._seats_grid.takeAt(0)
            widget = item.widget()
            if widget is not None and widget is not self._center_col:
                widget.deleteLater()
        self._rows = {}
        self._players_by_seat = {}
        self._death_at_step = {}
        self._untracked_dead = set()

        if not isinstance(players, list):
            players = []
        for player in players:
            if not isinstance(player, dict):
                continue
            try:
                seat = int(player.get("seat", 0))
            except (TypeError, ValueError):
                continue
            if seat > 0:
                self._players_by_seat[seat] = player

        for index, (_, line) in enumerate(self._steps):
            match = re.match(r"^(?:(\d+)\s*号出局|Seat\s+(\d+)\s+is out)$",
                             line, re.IGNORECASE)
            if match:
                seat = int(match.group(1) or match.group(2))
                if seat in self._players_by_seat:
                    self._death_at_step.setdefault(seat, index)

        tracked_deaths = set(self._death_at_step)
        self._untracked_dead = {
            seat for seat, player in self._players_by_seat.items()
            if not player.get("alive", True) and seat not in tracked_deaths
        }

        max_seat = max(self._players_by_seat, default=0)
        capacity = (
            SEAT_SLOTS_SMALL if max_seat <= SEAT_SLOTS_SMALL
            else SEAT_SLOTS_LARGE
        )
        half = capacity // 2
        compact = capacity == SEAT_SLOTS_LARGE

        self._seats_grid.removeWidget(self._center_col)
        self._seats_grid.addWidget(self._center_col, 0, 1, half, 1)

        for seat in range(1, capacity + 1):
            mirror = seat > half
            cell = SeatCell(
                seat, mirror=mirror, compact=compact,
                parent=self._seats_wrap,
            )
            cell.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            if mirror:
                grid_col, grid_row = 2, seat - half - 1
            else:
                grid_col, grid_row = 0, seat - 1
            self._seats_grid.addWidget(cell, grid_row, grid_col)
            self._seats_grid.setRowStretch(grid_row, 1)

            player = self._players_by_seat.get(seat)
            if player is None:
                cell.set_empty()
            else:
                cell.set_state(
                    str(player.get("role") or "?"),
                    selectable=False, selected=False, acting=False,
                    alive=True,
                )
            self._rows[seat] = cell
        self._render_seats()

    def _render_seats(self):
        alive_seats = set(self._players_by_seat) - self._untracked_dead
        for seat, dead_at in self._death_at_step.items():
            if dead_at <= self._step_index:
                alive_seats.discard(seat)
        for seat, player in self._players_by_seat.items():
            if seat in self._rows:
                self._rows[seat].set_state(
                    str(player.get("role") or "?"),
                    selectable=False, selected=False, acting=False,
                    alive=seat in alive_seats,
                )

    def _render_step(self):
        total = len(self._steps)
        if self._step_index < 0:
            self._counter.setText(tr("viewer_step_counter", current=0, total=0))
            self._phase.setText("")
            self._action.setStyleSheet(
                "color: #1a1d24; font-size: 16px; font-weight: 600;"
                " background: transparent;"
            )
            self._action.setText(tr("viewer_no_steps"))
        else:
            phase, action = self._steps[self._step_index]
            self._counter.setText(tr(
                "viewer_step_counter",
                current=self._step_index + 1,
                total=total,
            ))
            self._phase.setText(phase)
            self._action.setText(action)
            # 与记录详情保持一致：涉及出局/击杀的步骤标红
            color = LOG_PLAYER_DEAD if is_death_event(action) else "#1a1d24"
            self._action.setStyleSheet(
                f"color: {color}; font-size: 16px; font-weight: 600;"
                " background: transparent;"
            )
        self._previous.setEnabled(self._step_index > 0)
        self._next.setEnabled(
            0 <= self._step_index < total - 1)
        self._render_seats()

    def _restart_auto_timer(self):
        """自动播放中手动翻页后重新计时，避免刚点完就被自动跳到下一步"""
        if (self._auto_next and self._timer.isActive()
                and self._step_index < len(self._steps) - 1):
            self._timer.start(self._interval_ms)

    def _on_next_clicked(self):
        self._show_next()
        self._restart_auto_timer()

    def _show_previous(self):
        if self._step_index > 0:
            self._recording_finish_timer.stop()
            self._step_index -= 1
            self._render_step()
            self._restart_auto_timer()

    def _show_next(self):
        if self._step_index < len(self._steps) - 1:
            self._step_index += 1
            self._render_step()
            if self._step_index == len(self._steps) - 1:
                self._finish_playback()
