from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QCloseEvent, QIcon, QMouseEvent, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QStyle,
    QSystemTrayIcon,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from whisper_widget.audio.devices import AudioInputDevice, get_default_input_device, list_input_devices
from whisper_widget.audio.recorder import AudioRecorder
from whisper_widget.audio.vad import SpeechEvent
from whisper_widget.clipboard import copy_text
from whisper_widget.settings import SettingsStore
from whisper_widget.storage import HistoryStore
from whisper_widget.transcription.cuda import check_cuda_runtime
from whisper_widget.transcription.queue import TranscriptionQueue

from .clipboard_dialog import ClipboardDialog
from .icons import clear_all_icon, close_icon, copy_icon, full_icon, medium_icon, minimize_icon
from .microphone_dialog import MicrophoneDialog
from .settings_dialog import SettingsDialog
from .waveform import WaveformWidget


EXPANDED_WIDTH = 500
EXPANDED_HEIGHT = 670
MEDIUM_WIDTH = 620
MEDIUM_HEIGHT = 300
MINIMIZED_WIDTH = 650
MINIMIZED_HEIGHT = 52
WINDOW_MARGIN = 24
WINDOW_MODES = {"full", "medium", "minimized"}


class HeaderBar(QFrame):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("headerBar")
        self._drag_start_global: QPoint | None = None
        self._window_start: QPoint | None = None
        self.setCursor(Qt.CursorShape.SizeAllCursor)

    def add_drag_widget(self, widget: QWidget) -> None:
        widget.installEventFilter(self)
        widget.setCursor(Qt.CursorShape.SizeAllCursor)

    def eventFilter(self, watched: object, event: QEvent) -> bool:
        if event.type() == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
            return self._begin_drag(event)
        if event.type() == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
            return self._continue_drag(event)
        if event.type() == QEvent.Type.MouseButtonRelease and isinstance(event, QMouseEvent):
            return self._end_drag(event)
        return super().eventFilter(watched, event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._begin_drag(event):
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._continue_drag(event):
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._end_drag(event):
            return
        super().mouseReleaseEvent(event)

    def _begin_drag(self, event: QMouseEvent) -> bool:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start_global = event.globalPosition().toPoint()
            self._window_start = self.window().pos()
            event.accept()
            return True
        return False

    def _continue_drag(self, event: QMouseEvent) -> bool:
        if self._drag_start_global is not None and self._window_start is not None:
            delta = event.globalPosition().toPoint() - self._drag_start_global
            self.window().move(self._window_start + delta)
            event.accept()
            return True
        return False

    def _end_drag(self, event: QMouseEvent) -> bool:
        if self._drag_start_global is None:
            return False
        window = self.window()
        if hasattr(window, "save_window_position"):
            window.save_window_position()
        self._drag_start_global = None
        self._window_start = None
        event.accept()
        return True


class MainWindow(QWidget):
    status_message_changed = Signal(str)

    def __init__(self, settings_store: SettingsStore, history_store: HistoryStore) -> None:
        super().__init__()
        self.settings_store = settings_store
        self.settings = settings_store.load()
        self._apply_setting_migrations()
        self.history_store = history_store
        self.history_store.init_db()

        self._devices: list[AudioInputDevice] = []
        self._selected_device_id_value: int | None = None
        self._quitting = False
        self._window_mode = self._normalize_window_mode(self.settings["window"].get("mode", "full"))
        self._last_source_device: str | None = None
        self._last_duration_seconds: float | None = None
        self._queue_pending = 0
        self._queue_active = False
        self._syncing_transcript_edits = False

        audio = self.settings["audio"]
        self.recorder = AudioRecorder(
            sample_rate=int(audio.get("sample_rate", 16000)),
            silence_ms=int(audio.get("vad_silence_ms", 900)),
            max_segment_seconds=int(audio.get("max_segment_seconds", 30)),
            parent=self,
        )
        self.transcriber = TranscriptionQueue(self.settings, parent=self)

        self._apply_window_flags()
        self._build_ui()
        self._connect_signals()
        self._create_tray()
        self._load_history()
        self._populate_devices()
        self._apply_window_mode(self._window_mode, save=False)
        self._restore_position()

        self.transcriber.start()
        self.transcriber.preload()
        if bool(audio.get("auto_listen_on_launch", False)):
            QTimer.singleShot(500, self.start_dictation)

    def _apply_setting_migrations(self) -> None:
        changed = False
        window = self.settings["window"]
        if "mode" not in window:
            window["mode"] = "minimized" if bool(window.get("start_collapsed", False)) else "full"
            changed = True
        if window.get("mode") not in WINDOW_MODES:
            window["mode"] = "full"
            changed = True
        if (
            int(window.get("width", EXPANDED_WIDTH)) < EXPANDED_WIDTH
            or int(window.get("height", EXPANDED_HEIGHT)) < EXPANDED_HEIGHT
        ):
            window["width"] = EXPANDED_WIDTH
            window["height"] = EXPANDED_HEIGHT
            window["x"] = None
            window["y"] = None
            changed = True

        audio = self.settings["audio"]
        if int(audio.get("vad_silence_ms", 550)) >= 900:
            audio["vad_silence_ms"] = 550
            changed = True

        trans = self.settings["transcription"]
        trans.setdefault("beam_size", 1)
        english_model_map = {"base": "base.en", "small": "small.en", "medium": "medium.en"}
        if trans.get("model_size") in english_model_map:
            trans["model_size"] = english_model_map[str(trans.get("model_size"))]
            changed = True
        if trans.get("language") != "en":
            trans["language"] = "en"
            changed = True
        if trans.get("device") == "cuda" and not check_cuda_runtime().available:
            trans["device"] = "cpu"
            trans["compute_type"] = "int8"
            changed = True

        if changed:
            self.settings_store.save(self.settings)

    def _apply_window_flags(self) -> None:
        flags = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
        if bool(self.settings["window"].get("always_on_top", True)):
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def _build_ui(self) -> None:
        self.root = QFrame(self)
        self.root.setObjectName("rootPanel")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.root)

        self.root_layout = QVBoxLayout(self.root)
        self.root_layout.setContentsMargins(14, 14, 14, 14)
        self.root_layout.setSpacing(10)

        self.brand_bar = QWidget(self.root)
        self.brand_bar.setObjectName("brandBar")
        brand_layout = QHBoxLayout(self.brand_bar)
        brand_layout.setContentsMargins(18, 0, 16, 0)
        brand_layout.setSpacing(12)

        self.title_label = QLabel("VoxDock")
        self.title_label.setObjectName("appTitle")
        self.company_label = QLabel("by The WarP Company")
        self.company_label.setObjectName("companyTitle")
        self.company_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        brand_layout.addWidget(self.title_label)
        brand_layout.addStretch(1)
        brand_layout.addWidget(self.company_label)
        self.root_layout.addWidget(self.brand_bar)

        self.header = HeaderBar(self.root)
        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(10, 5, 8, 5)
        header_layout.setSpacing(8)

        self.status_dot = QLabel()
        self.status_dot.setObjectName("statusDot")
        self.status_label = QLabel("Ready")
        self.status_label.setObjectName("statusText")
        self.header.add_drag_widget(self.status_dot)
        self.header.add_drag_widget(self.status_label)

        self.compact_copy_button = QPushButton("")
        self.compact_copy_button.setObjectName("compactCopyButton")
        self.compact_copy_button.setIcon(copy_icon())
        self.compact_copy_button.setIconSize(QSize(22, 22))
        self.compact_copy_button.setToolTip("Copy current transcript")

        self.compact_clear_button = QPushButton("")
        self.compact_clear_button.setObjectName("compactClearButton")
        self.compact_clear_button.setIcon(clear_all_icon())
        self.compact_clear_button.setIconSize(QSize(20, 20))
        self.compact_clear_button.setToolTip("Clear current transcript")

        self.compact_listen_button = QPushButton("Rec")
        self.compact_listen_button.setObjectName("compactListenButton")
        self.compact_listen_button.setToolTip("Start dictation")
        self.compact_listen_button.setProperty("recording", False)

        self.compact_waveform = WaveformWidget(self.header, history_size=30)
        self.compact_waveform.setFixedWidth(150)
        self.compact_waveform.setMinimumHeight(28)
        self.compact_waveform.setMaximumHeight(28)
        self.compact_waveform.setToolTip("Microphone input level")

        self.minimize_button = QPushButton("")
        self.minimize_button.setObjectName("toolButton")
        self.minimize_button.setIcon(minimize_icon())
        self.minimize_button.setIconSize(QSize(18, 18))
        self.minimize_button.setToolTip("Minimized mode")

        self.medium_button = QPushButton("")
        self.medium_button.setObjectName("toolButton")
        self.medium_button.setIcon(medium_icon())
        self.medium_button.setIconSize(QSize(18, 18))
        self.medium_button.setToolTip("Medium mode")

        self.full_button = QPushButton("")
        self.full_button.setObjectName("toolButton")
        self.full_button.setIcon(full_icon())
        self.full_button.setIconSize(QSize(18, 18))
        self.full_button.setToolTip("Full mode")

        self.close_button = QPushButton("")
        self.close_button.setObjectName("toolButton")
        self.close_button.setProperty("danger", True)
        self.close_button.setIcon(close_icon())
        self.close_button.setIconSize(QSize(18, 18))
        self.close_button.setToolTip("Hide to tray")

        header_layout.addWidget(self.status_dot)
        header_layout.addWidget(self.status_label, 1)
        header_layout.addWidget(self.compact_waveform)
        header_layout.addWidget(self.compact_listen_button)
        header_layout.addWidget(self.compact_copy_button)
        header_layout.addWidget(self.compact_clear_button)
        header_layout.addWidget(self.minimize_button)
        header_layout.addWidget(self.medium_button)
        header_layout.addWidget(self.full_button)
        header_layout.addWidget(self.close_button)
        self.header.add_drag_widget(self.brand_bar)
        self.header.add_drag_widget(self.title_label)
        self.header.add_drag_widget(self.company_label)
        self.root_layout.addWidget(self.header)

        self.body = QWidget(self.root)
        body_layout = QVBoxLayout(self.body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(9)

        device_row = QHBoxLayout()
        device_label = QLabel("Microphone")
        device_label.setObjectName("fieldLabel")
        self.device_button = QPushButton("Select microphone")
        self.device_button.setObjectName("selectorButton")
        self.device_button.setToolTip("Open microphone selector")
        self.change_device_button = QPushButton("Change")
        self.change_device_button.setToolTip("Select another connected microphone")
        device_row.addWidget(device_label)
        device_row.addWidget(self.device_button, 1)
        device_row.addWidget(self.change_device_button)
        body_layout.addLayout(device_row)

        transcribe_grid = QGridLayout()
        transcribe_grid.setHorizontalSpacing(8)
        transcribe_grid.setVerticalSpacing(8)
        model_label = QLabel("Model")
        model_label.setObjectName("fieldLabel")
        self.model_combo = QComboBox()
        self.model_combo.setToolTip("Base is fastest. Small and Medium improve accuracy but add more delay.")
        self.model_combo.addItem("Low", "base.en")
        self.model_combo.addItem("Medium", "small.en")
        self.model_combo.addItem("High", "medium.en")
        self.language_combo = QComboBox()
        self.language_combo.addItem("English", "en")
        self.language_combo.setVisible(False)
        engine_label = QLabel("Device")
        engine_label.setObjectName("fieldLabel")
        self.engine_combo = QComboBox()
        self.engine_combo.setToolTip("CPU is safest. CUDA is faster only with a NVIDIA GPU and CUDA 12 runtime.")
        self.engine_combo.addItem("CPU", "cpu")
        self.engine_combo.addItem("NVIDIA GPU", "cuda")
        self._populate_transcription_controls()
        transcribe_grid.addWidget(model_label, 0, 0)
        transcribe_grid.addWidget(self.model_combo, 0, 1)
        transcribe_grid.addWidget(engine_label, 0, 2)
        transcribe_grid.addWidget(self.engine_combo, 0, 3)
        transcribe_grid.setColumnStretch(1, 1)
        transcribe_grid.setColumnStretch(3, 1)
        body_layout.addLayout(transcribe_grid)

        monitor_row = QHBoxLayout()
        self.waveform = WaveformWidget()
        self.queue_label = QLabel("Model loading")
        self.queue_label.setObjectName("queueLabel")
        monitor_row.addWidget(self.waveform, 1)
        monitor_row.addWidget(self.queue_label)
        body_layout.addLayout(monitor_row)

        transcript_label = QLabel("Current transcript")
        transcript_label.setObjectName("fieldLabel")
        body_layout.addWidget(transcript_label)

        self.transcript_edit = QTextEdit()
        self.transcript_edit.setPlaceholderText("Text appears here after speech ends.")
        self.transcript_edit.setMinimumHeight(118)
        body_layout.addWidget(self.transcript_edit)

        actions = QHBoxLayout()
        self.listen_button = QPushButton("Start Dictation")
        self.listen_button.setObjectName("primaryButton")
        self.copy_button = QPushButton("Copy Text")
        self.copy_button.setObjectName("copyButton")
        self.clear_button = QPushButton("Clear All")
        self.clear_button.setToolTip("Clear the current transcript")
        actions.addWidget(self.listen_button, 1)
        actions.addWidget(self.copy_button, 1)
        actions.addWidget(self.clear_button)
        body_layout.addLayout(actions)

        self.message_label = QLabel("No cloud transcription API. Audio stays local.")
        self.message_label.setObjectName("messageLabel")
        self.message_label.setWordWrap(True)
        body_layout.addWidget(self.message_label)

        divider = QFrame()
        divider.setObjectName("divider")
        body_layout.addWidget(divider)

        clipboard_row = QHBoxLayout()
        clipboard_title = QLabel("Clipboard")
        clipboard_title.setObjectName("sectionTitle")
        self.clipboard_summary = QLabel("No copied text yet.")
        self.clipboard_summary.setObjectName("messageLabel")
        self.clipboard_button = QPushButton("...")
        self.clipboard_button.setObjectName("toolButton")
        self.clipboard_button.setToolTip("Open clipboard")
        clipboard_row.addWidget(clipboard_title)
        clipboard_row.addWidget(self.clipboard_summary, 1)
        clipboard_row.addWidget(self.clipboard_button)
        body_layout.addLayout(clipboard_row)

        self.root_layout.addWidget(self.body, 1)

        self.medium_body = QWidget(self.root)
        medium_layout = QVBoxLayout(self.medium_body)
        medium_layout.setContentsMargins(0, 0, 0, 0)
        medium_layout.setSpacing(7)

        medium_label = QLabel("Current transcript")
        medium_label.setObjectName("fieldLabel")
        self.medium_transcript_edit = QTextEdit()
        self.medium_transcript_edit.setPlaceholderText("Text appears here after speech ends.")
        self.medium_transcript_edit.setMinimumHeight(120)
        medium_layout.addWidget(medium_label)
        medium_layout.addWidget(self.medium_transcript_edit, 1)

        self.root_layout.addWidget(self.medium_body, 1)

    def _connect_signals(self) -> None:
        self.listen_button.clicked.connect(self.toggle_listening)
        self.compact_listen_button.clicked.connect(self.toggle_listening)
        self.copy_button.clicked.connect(self.copy_current_transcript)
        self.compact_copy_button.clicked.connect(self.copy_current_transcript)
        self.compact_clear_button.clicked.connect(self.clear_current_transcript)
        self.clear_button.clicked.connect(self.clear_current_transcript)
        self.transcript_edit.textChanged.connect(lambda: self._sync_transcript_text(self.transcript_edit, self.medium_transcript_edit))
        self.medium_transcript_edit.textChanged.connect(lambda: self._sync_transcript_text(self.medium_transcript_edit, self.transcript_edit))
        self.device_button.clicked.connect(self.open_microphone_dialog)
        self.change_device_button.clicked.connect(self.open_microphone_dialog)
        self.model_combo.currentIndexChanged.connect(self._save_transcription_settings)
        self.language_combo.currentIndexChanged.connect(self._save_transcription_settings)
        self.engine_combo.currentIndexChanged.connect(self._save_transcription_settings)
        self.minimize_button.clicked.connect(lambda: self._apply_window_mode("minimized"))
        self.medium_button.clicked.connect(lambda: self._apply_window_mode("medium"))
        self.full_button.clicked.connect(lambda: self._apply_window_mode("full"))
        self.close_button.clicked.connect(self.hide_to_tray)
        self.clipboard_button.clicked.connect(self.open_clipboard_dialog)

        self.recorder.status_changed.connect(self.set_status)
        self.recorder.warning.connect(self.set_message)
        self.recorder.error.connect(self._on_error)
        self.recorder.stopped.connect(self._on_recorder_stopped)
        self.recorder.recording_finished.connect(self._on_recording_finished)
        self.recorder.level_changed.connect(self._on_audio_level)

        self.transcriber.loading_model.connect(lambda: self.set_status("Loading model..."))
        self.transcriber.loading_model.connect(lambda: self._set_queue_state("Loading model", True))
        self.transcriber.model_ready.connect(self._on_model_ready)
        self.transcriber.transcription_started.connect(lambda: self.set_status("Transcribing..."))
        self.transcriber.transcription_started.connect(lambda: self._set_queue_state("Processing", True))
        self.transcriber.transcription_finished.connect(self._on_transcription_finished)
        self.transcriber.queue_changed.connect(self._on_queue_changed)
        self.transcriber.warning.connect(self.set_message)
        self.transcriber.error.connect(self._on_error)

    def _create_tray(self) -> None:
        self.tray = QSystemTrayIcon(self)
        icon = self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
        self.tray.setIcon(icon)
        self.setWindowIcon(icon)

        menu = QMenu()
        show_action = QAction("Show widget", self)
        show_action.triggered.connect(self.show_widget)
        self.listen_action = QAction("Start dictation", self)
        self.listen_action.triggered.connect(self.toggle_listening)
        minimized_action = QAction("Minimized mode", self)
        minimized_action.triggered.connect(lambda: self._apply_window_mode("minimized"))
        medium_action = QAction("Medium mode", self)
        medium_action.triggered.connect(lambda: self._apply_window_mode("medium"))
        full_action = QAction("Full mode", self)
        full_action.triggered.connect(lambda: self._apply_window_mode("full"))
        clipboard_action = QAction("Clipboard", self)
        clipboard_action.triggered.connect(self.open_clipboard_dialog)
        settings_action = QAction("Settings", self)
        settings_action.triggered.connect(self.open_settings)
        reset_action = QAction("Reset position", self)
        reset_action.triggered.connect(self.reset_position)
        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(self.quit_app)

        menu.addAction(show_action)
        menu.addAction(self.listen_action)
        menu.addAction(minimized_action)
        menu.addAction(medium_action)
        menu.addAction(full_action)
        menu.addSeparator()
        menu.addAction(clipboard_action)
        menu.addAction(settings_action)
        menu.addAction(reset_action)
        menu.addSeparator()
        menu.addAction(quit_action)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _populate_devices(self) -> None:
        selected = self.settings["audio"].get("input_device_id")
        self._devices = list_input_devices()

        if not self._devices:
            self.device_button.setText("No microphone found")
            self.device_button.setEnabled(False)
            self.change_device_button.setEnabled(False)
            self.listen_button.setEnabled(False)
            self.compact_listen_button.setEnabled(False)
            self.set_message("No microphone found. Connect or enable an input device in Windows Sound Settings.")
            return

        self.device_button.setEnabled(True)
        self.change_device_button.setEnabled(True)
        self.listen_button.setEnabled(True)
        self.compact_listen_button.setEnabled(True)
        default_device = get_default_input_device()
        selected_id = selected if selected is not None else (default_device.id if default_device else None)
        matched = False
        for device in self._devices:
            if device.id == selected_id:
                self._selected_device_id_value = device.id
                matched = True
                break

        if not matched:
            self._selected_device_id_value = self._devices[0].id
            if selected is not None:
                self.set_message("Selected microphone is unavailable. Using the default input device.")

        self._update_device_button()
        self._save_selected_device()

    def toggle_listening(self) -> None:
        if self.recorder.is_running:
            self.finish_dictation()
        else:
            self.start_dictation()

    def start_dictation(self) -> None:
        if not self.device_button.isEnabled():
            self.set_message("No microphone found. Connect or enable an input device in Windows Sound Settings.")
            return
        if not self.transcriber.can_accept():
            self.set_message("Wait for the current transcription to finish before recording again.")
            return

        self._save_selected_device()
        audio = self.settings["audio"]
        self.recorder.configure(
            sample_rate=int(audio.get("sample_rate", 16000)),
            silence_ms=int(audio.get("vad_silence_ms", 900)),
            max_segment_seconds=int(audio.get("max_segment_seconds", 30)),
        )
        self.recorder.start(self._selected_device_id())
        self._set_recording_buttons(True)
        self.set_status("Starting...")
        self._set_queue_state("Recording", False)
        if self._selected_device_may_interrupt_media():
            self.set_message(
                "Bluetooth headset microphones can pause or lower media playback in Windows hands-free mode."
            )

    def finish_dictation(self) -> None:
        self.recorder.stop()
        self._on_audio_level(0.0)
        self._set_recording_buttons(False)
        self.set_status("Finishing...")

    def cancel_dictation(self) -> None:
        self.recorder.stop(discard=True)
        self._on_audio_level(0.0)
        self._set_recording_buttons(False)
        self.set_status("Ready")
        self._set_queue_state("Ready", False)

    def copy_current_transcript(self) -> None:
        text = self.transcript_edit.toPlainText().strip()
        if not text:
            self.set_message("Nothing to copy yet.")
            return

        copy_text(text)
        self.history_store.add_history_item(
            text=text,
            source_device=self._last_source_device or self._selected_device_name(),
            model=self.transcriber.engine_label or self._settings_model_label(),
            duration_seconds=self._last_duration_seconds,
        )
        self.history_store.trim_history(int(self.settings["history"].get("max_items", 200)))
        self._load_history()
        self.set_message("Copied.")
        self._show_compact_copy_feedback()

    def clear_current_transcript(self) -> None:
        if not self.transcript_edit.toPlainText().strip() and not self.medium_transcript_edit.toPlainText().strip():
            self.set_message("Current transcript is already empty.")
            return
        self.transcript_edit.clear()
        self.medium_transcript_edit.clear()
        self.set_message("Current transcript cleared.")

    def open_settings(self) -> None:
        dialog = SettingsDialog(self.settings, self)
        dialog.clear_history_requested.connect(self._clear_history_without_prompt)
        if dialog.exec() != SettingsDialog.DialogCode.Accepted:
            return

        self.settings = dialog.settings
        self.settings_store.save(self.settings)
        self.transcriber.update_settings(self.settings)
        self._populate_transcription_controls()
        self._apply_window_flags()
        self.show()
        self.recorder.configure(
            sample_rate=int(self.settings["audio"].get("sample_rate", 16000)),
            silence_ms=int(self.settings["audio"].get("vad_silence_ms", 900)),
            max_segment_seconds=int(self.settings["audio"].get("max_segment_seconds", 30)),
        )
        self.set_message("Settings saved.")

    def open_microphone_dialog(self) -> None:
        dialog = MicrophoneDialog(self._selected_device_id_value, self)
        if dialog.exec() != MicrophoneDialog.DialogCode.Accepted:
            self._populate_devices()
            return
        self._selected_device_id_value = dialog.selected_device_id
        self._devices = dialog.devices
        self._update_device_button()
        self._save_selected_device()
        self.set_message("Microphone selected.")

    def open_clipboard_dialog(self) -> None:
        dialog = ClipboardDialog(self.history_store, self)
        dialog.changed.connect(self._load_history)
        dialog.exec()
        self._load_history()

    def show_widget(self) -> None:
        self.show()
        self._ensure_on_screen()
        self.raise_()
        self.activateWindow()

    def hide_to_tray(self) -> None:
        self.save_window_position()
        self.hide()

    def reset_position(self) -> None:
        self._move_bottom_right()
        self.save_window_position()

    def quit_app(self) -> None:
        self._quitting = True
        self.recorder.stop(discard=True)
        self.transcriber.stop()
        self.save_window_position()
        self.tray.hide()
        QApplication.quit()

    def set_status(self, text: str) -> None:
        self.status_label.setText(text)

    def set_message(self, text: str) -> None:
        self.message_label.setObjectName("messageLabel")
        self.message_label.setText(text)
        self.message_label.style().unpolish(self.message_label)
        self.message_label.style().polish(self.message_label)

    def save_window_position(self) -> None:
        if self.isVisible():
            self.settings["window"]["x"] = int(self.x())
            self.settings["window"]["y"] = int(self.y())
        self.settings_store.save(self.settings)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._quitting:
            event.accept()
            return
        self.save_window_position()
        self.hide()
        event.ignore()

    def moveEvent(self, event: Any) -> None:
        super().moveEvent(event)

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.show_widget()

    def _on_error(self, message: str) -> None:
        self.message_label.setObjectName("errorLabel")
        self.message_label.setText(message)
        self.message_label.style().unpolish(self.message_label)
        self.message_label.style().polish(self.message_label)
        self.set_status("Error")
        if not self.recorder.is_running:
            self._set_recording_buttons(False)

    def _on_recorder_stopped(self) -> None:
        self._set_recording_buttons(False)
        self._on_audio_level(0.0)
        if self.status_label.text() not in {"Error", "Transcribing...", "Loading model..."}:
            self.set_status("Ready")

    def _on_recording_finished(self, event: SpeechEvent) -> None:
        self._last_source_device = self._selected_device_name()
        if not self.transcriber.submit(event, self._last_source_device):
            self.set_message("Recording was not queued because transcription is still running.")
            return
        self._last_duration_seconds = event.duration_seconds
        self.set_message("Recording captured. Transcribing when the model is ready.")

    def _on_audio_level(self, level: float) -> None:
        self.waveform.set_level(level)
        self.compact_waveform.set_level(level)

    def _on_model_ready(self, label: str) -> None:
        if not self.recorder.is_running and not self._queue_active:
            self.set_status("Ready")
        self._set_queue_state("Model ready", False)
        self.set_message(f"Model ready: {label}")

    def _on_queue_changed(self, pending_count: int, active: bool) -> None:
        self._queue_pending = pending_count
        self._queue_active = active
        if active and pending_count:
            text = f"Processing + {pending_count} waiting"
        elif active:
            text = "Processing"
        elif pending_count:
            text = f"{pending_count} waiting"
        else:
            text = "Ready"
        self._set_queue_state(text, active or pending_count > 0)

    def _set_queue_state(self, text: str, busy: bool) -> None:
        self.queue_label.setText(text)
        self.queue_label.setProperty("busy", busy)
        self.queue_label.style().unpolish(self.queue_label)
        self.queue_label.style().polish(self.queue_label)

    def _on_transcription_finished(self, text: str, duration_seconds: float, source_device: object) -> None:
        self._last_duration_seconds = duration_seconds
        self._last_source_device = str(source_device) if source_device else self._selected_device_name()

        if not text:
            self.set_status("Ready")
            self.set_message("No speech text detected.")
            return

        existing = self.transcript_edit.toPlainText().strip()
        combined = f"{existing}\n{text}" if existing else text
        self.transcript_edit.setPlainText(combined)
        self.transcript_edit.moveCursor(QTextCursor.MoveOperation.End)
        self.set_status("Text ready")
        self.set_message("Text ready.")

    def _load_history(self) -> None:
        items = self.history_store.list_history(int(self.settings["history"].get("max_items", 200)))
        if not hasattr(self, "clipboard_summary"):
            return
        if not items:
            self.clipboard_summary.setText("No copied text yet.")
            return
        suffix = "item" if len(items) == 1 else "items"
        self.clipboard_summary.setText(f"{len(items)} {suffix}. Latest: {items[0].text[:42]}")

    def _clear_history_without_prompt(self) -> None:
        self.history_store.clear_history()
        self._load_history()
        self.set_message("History cleared.")

    def _save_selected_device(self) -> None:
        if not hasattr(self, "device_button"):
            return
        device_id = self._selected_device_id()
        self.settings["audio"]["input_device_id"] = device_id
        self.settings_store.save(self.settings)

    def _save_transcription_settings(self) -> None:
        if not all(hasattr(self, name) for name in ["model_combo", "language_combo", "engine_combo"]):
            return
        device = self.engine_combo.currentData() or "cpu"
        cuda_status = check_cuda_runtime()
        if device == "cuda" and not cuda_status.available:
            self._set_combo_data(self.engine_combo, "cpu")
            device = "cpu"
            self.set_message(cuda_status.message)
        elif device == "cuda" and not cuda_status.runtime_detected:
            self.set_message(cuda_status.message)

        trans = self.settings["transcription"]
        trans["model_size"] = self.model_combo.currentData() or "base.en"
        trans["language"] = self.language_combo.currentData() or "en"
        trans["device"] = device
        trans["compute_type"] = "float16" if device == "cuda" else "int8"
        trans["beam_size"] = 1
        self.settings_store.save(self.settings)
        self.transcriber.update_settings(self.settings)

    def _selected_device_id(self) -> int | None:
        return self._selected_device_id_value

    def _selected_device_name(self) -> str | None:
        device_id = self._selected_device_id()
        for device in self._devices:
            if device.id == device_id:
                return device.display_name
        return None

    def _selected_device_may_interrupt_media(self) -> bool:
        name = (self._selected_device_name() or "").lower()
        return "wh-" in name or ("bluetooth" in name and ("headset" in name or "headphones" in name))

    def _update_device_button(self) -> None:
        name = self._selected_device_name()
        if name:
            self.device_button.setText(name)
            for device in self._devices:
                if device.id == self._selected_device_id_value:
                    self.device_button.setToolTip(device.detail_name)
                    break
        else:
            self.device_button.setText("Select microphone")
            self.device_button.setToolTip("Open microphone selector")

    def _populate_transcription_controls(self) -> None:
        if not all(hasattr(self, name) for name in ["model_combo", "language_combo", "engine_combo"]):
            return
        trans = self.settings["transcription"]
        self.model_combo.blockSignals(True)
        self.language_combo.blockSignals(True)
        self.engine_combo.blockSignals(True)

        self._set_combo_data(self.model_combo, str(trans.get("model_size", "base.en")))
        self._set_combo_data(self.language_combo, str(trans.get("language", "en")))

        cuda_status = check_cuda_runtime()
        cuda_index = self.engine_combo.findData("cuda")
        if cuda_index >= 0:
            self.engine_combo.model().item(cuda_index).setEnabled(cuda_status.available)
            self.engine_combo.setItemData(cuda_index, cuda_status.message, Qt.ItemDataRole.ToolTipRole)
        selected_device = str(trans.get("device", "cpu"))
        if selected_device == "cuda" and not cuda_status.available:
            selected_device = "cpu"
            trans["device"] = "cpu"
            trans["compute_type"] = "int8"
            self.settings_store.save(self.settings)
            self.set_message(cuda_status.message)
        self._set_combo_data(self.engine_combo, selected_device)

        self.model_combo.blockSignals(False)
        self.language_combo.blockSignals(False)
        self.engine_combo.blockSignals(False)

    @staticmethod
    def _set_combo_data(combo: QComboBox, value: str) -> None:
        index = combo.findData(value)
        if index < 0:
            index = 0
        item = combo.model().item(index)
        if item is not None and not item.isEnabled():
            index = 0
        combo.setCurrentIndex(index)

    def _settings_model_label(self) -> str:
        trans = self.settings["transcription"]
        return f"{trans.get('model_size', 'base.en')}/{trans.get('device', 'cpu')}/{trans.get('compute_type', 'int8')}"

    def _sync_transcript_text(self, source: QTextEdit, target: QTextEdit) -> None:
        if self._syncing_transcript_edits or not hasattr(self, "medium_transcript_edit"):
            return
        text = source.toPlainText()
        if target.toPlainText() == text:
            return
        self._syncing_transcript_edits = True
        try:
            cursor_at_end = target.textCursor().atEnd()
            target.setPlainText(text)
            if cursor_at_end:
                target.moveCursor(QTextCursor.MoveOperation.End)
        finally:
            self._syncing_transcript_edits = False

    def _set_recording_buttons(self, recording: bool) -> None:
        self.listen_button.setText("Finish Dictation" if recording else "Start Dictation")
        self.listen_action.setText("Finish dictation" if recording else "Start dictation")
        self.compact_listen_button.setText("Stop" if recording else "Rec")
        self.compact_listen_button.setToolTip("Finish dictation" if recording else "Start dictation")
        self.compact_listen_button.setProperty("recording", recording)
        self.compact_listen_button.style().unpolish(self.compact_listen_button)
        self.compact_listen_button.style().polish(self.compact_listen_button)

    def _show_compact_copy_feedback(self) -> None:
        if self._window_mode == "full":
            return
        self.compact_copy_button.setIcon(QIcon())
        self.compact_copy_button.setText("Copied")
        self.compact_copy_button.setProperty("copied", True)
        self.compact_copy_button.style().unpolish(self.compact_copy_button)
        self.compact_copy_button.style().polish(self.compact_copy_button)
        QTimer.singleShot(4500, self._restore_compact_copy_button)

    def _restore_compact_copy_button(self) -> None:
        self.compact_copy_button.setText("")
        self.compact_copy_button.setIcon(copy_icon())
        self.compact_copy_button.setProperty("copied", False)
        self.compact_copy_button.style().unpolish(self.compact_copy_button)
        self.compact_copy_button.style().polish(self.compact_copy_button)

    def _normalize_window_mode(self, mode: object) -> str:
        value = str(mode)
        return value if value in WINDOW_MODES else "full"

    def _apply_window_mode(self, mode: str, save: bool = True) -> None:
        mode = self._normalize_window_mode(mode)
        previous_position = self.pos()
        self._window_mode = mode

        full = mode == "full"
        medium = mode == "medium"
        minimized = mode == "minimized"
        self.brand_bar.setVisible(full)
        self.body.setVisible(full)
        self.medium_body.setVisible(medium)
        self.compact_listen_button.setVisible(not full)
        self.compact_copy_button.setVisible(not full)
        self.compact_clear_button.setVisible(not full)
        self.compact_waveform.setVisible(not full)
        self._set_compact_root(minimized)

        if full:
            width = int(self.settings["window"].get("width", EXPANDED_WIDTH))
            height = int(self.settings["window"].get("height", EXPANDED_HEIGHT))
        elif medium:
            width = MEDIUM_WIDTH
            height = MEDIUM_HEIGHT
        else:
            width = MINIMIZED_WIDTH
            height = MINIMIZED_HEIGHT

        self.setFixedSize(width, height)
        self._update_mode_button_state()

        if self.isVisible():
            self.move(self._clamped_position(previous_position, width, height))

        self.settings["window"]["mode"] = mode
        if save:
            self.save_window_position()

    def _restore_position(self) -> None:
        width = self.width() or EXPANDED_WIDTH
        height = self.height() or EXPANDED_HEIGHT
        x = self.settings["window"].get("x")
        y = self.settings["window"].get("y")
        if isinstance(x, int) and isinstance(y, int) and self._rect_on_screen(QRect(x, y, width, height)):
            self.move(self._clamped_position(QPoint(x, y), width, height))
            return
        self._move_bottom_right()

    def _ensure_on_screen(self) -> None:
        if not self._rect_on_screen(QRect(self.x(), self.y(), self.width(), self.height())):
            self.move(self._clamped_position(self.pos(), self.width(), self.height()))

    def _move_bottom_right(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        x = available.x() + available.width() - self.width() - WINDOW_MARGIN
        y = available.y() + available.height() - self.height() - WINDOW_MARGIN
        self.move(max(available.x(), x), max(available.y(), y))

    def _clamped_position(self, position: QPoint, width: int, height: int) -> QPoint:
        screen = QApplication.screenAt(position) or QApplication.primaryScreen()
        if screen is None:
            return position
        available = screen.availableGeometry()
        x = min(max(position.x(), available.left()), available.right() - width + 1)
        y = min(max(position.y(), available.top()), available.bottom() - height + 1)
        return QPoint(max(available.left(), x), max(available.top(), y))

    def _rect_on_screen(self, rect: QRect) -> bool:
        screen = QApplication.primaryScreen()
        if screen is None:
            return True
        return screen.availableGeometry().intersects(rect)

    def _update_mode_button_state(self) -> None:
        self.minimize_button.setEnabled(self._window_mode != "minimized")
        self.medium_button.setEnabled(self._window_mode != "medium")
        self.full_button.setEnabled(self._window_mode != "full")

    def _set_compact_root(self, compact: bool) -> None:
        self.root.setProperty("compact", compact)
        self.root.style().unpolish(self.root)
        self.root.style().polish(self.root)
        if compact:
            self.root_layout.setContentsMargins(0, 0, 0, 0)
            self.root_layout.setSpacing(0)
            self.header.setFixedHeight(MINIMIZED_HEIGHT)
            return
        self.root_layout.setContentsMargins(14, 14, 14, 14)
        self.root_layout.setSpacing(10)
        self.header.setMinimumHeight(0)
        self.header.setMaximumHeight(16777215)
