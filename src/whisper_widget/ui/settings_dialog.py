from __future__ import annotations

import copy
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from whisper_widget.transcription.cuda import check_cuda_runtime


class SettingsDialog(QDialog):
    clear_history_requested = Signal()

    def __init__(self, settings: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setModal(True)
        self.settings = copy.deepcopy(settings)

        self.always_on_top = QCheckBox("Keep widget above normal windows")
        self.always_on_top.setChecked(bool(self.settings["window"].get("always_on_top", True)))

        self.auto_listen = QCheckBox("Start dictation on launch")
        self.auto_listen.setChecked(bool(self.settings["audio"].get("auto_listen_on_launch", False)))

        self.silence_ms = QSpinBox()
        self.silence_ms.setRange(300, 2500)
        self.silence_ms.setSingleStep(100)
        self.silence_ms.setSuffix(" ms")
        self.silence_ms.setValue(int(self.settings["audio"].get("vad_silence_ms", 900)))

        self.model_size = QComboBox()
        for label, value in [
            ("Low", "base.en"),
            ("Medium", "small.en"),
            ("High", "medium.en"),
        ]:
            self.model_size.addItem(label, value)
        self.model_size.setToolTip("Base is fastest. Small and Medium improve accuracy but add more delay.")
        self._set_combo_data(self.model_size, str(self.settings["transcription"].get("model_size", "base.en")))

        self.whisper_device = QComboBox()
        self.whisper_device.addItem("CPU", "cpu")
        cuda_status = check_cuda_runtime()
        self.whisper_device.addItem("NVIDIA GPU", "cuda")
        self.whisper_device.setToolTip("CPU is safest. CUDA is faster only with a NVIDIA GPU and CUDA 12 runtime.")
        if not cuda_status.available:
            cuda_index = self.whisper_device.findData("cuda")
            self.whisper_device.model().item(cuda_index).setEnabled(False)
            self.whisper_device.setItemData(cuda_index, cuda_status.message, Qt.ItemDataRole.ToolTipRole)
        self._set_combo_data(self.whisper_device, str(self.settings["transcription"].get("device", "cpu")))

        self.save_audio = QCheckBox("Save local audio debug files")
        self.save_audio.setChecked(bool(self.settings["privacy"].get("save_audio_debug_files", False)))
        self.save_audio.setEnabled(False)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.addRow("", self.always_on_top)
        form.addRow("", self.auto_listen)
        form.addRow("Speech silence", self.silence_ms)
        form.addRow("Whisper model", self.model_size)
        form.addRow("Whisper device", self.whisper_device)
        form.addRow("", self.save_audio)

        privacy_text = "All transcription runs locally on this machine. Audio is not sent to a cloud API."
        if not cuda_status.runtime_detected:
            privacy_text += "\n" + cuda_status.message
        privacy = QLabel(privacy_text)
        privacy.setObjectName("privacyNote")
        privacy.setWordWrap(True)

        clear_button = QPushButton("Clear History")
        clear_button.setObjectName("dangerButton")
        clear_button.clicked.connect(self._confirm_clear_history)

        button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        button_box.accepted.connect(self._apply)
        button_box.rejected.connect(self.reject)

        footer = QHBoxLayout()
        footer.addWidget(clear_button)
        footer.addStretch(1)
        footer.addWidget(button_box)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(privacy)
        layout.addLayout(footer)
        self.resize(430, 320)

    def _apply(self) -> None:
        self.settings["window"]["always_on_top"] = self.always_on_top.isChecked()
        self.settings["audio"]["auto_listen_on_launch"] = self.auto_listen.isChecked()
        self.settings["audio"]["vad_silence_ms"] = int(self.silence_ms.value())
        self.settings["transcription"]["model_size"] = self.model_size.currentData() or "base.en"
        device = self.whisper_device.currentData() or "cpu"
        self.settings["transcription"]["device"] = device
        self.settings["transcription"]["compute_type"] = "float16" if device == "cuda" else "int8"
        self.settings["transcription"]["language"] = "en"
        self.settings["privacy"]["save_audio_debug_files"] = False
        self.accept()

    def _confirm_clear_history(self) -> None:
        result = QMessageBox.question(
            self,
            "Clear History",
            "Delete all copied text history from local SQLite storage?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if result == QMessageBox.StandardButton.Yes:
            self.clear_history_requested.emit()

    @staticmethod
    def _set_combo_data(combo: QComboBox, value: str) -> None:
        index = combo.findData(value)
        if index < 0:
            index = 0
        if combo.model().item(index).isEnabled():
            combo.setCurrentIndex(index)
        else:
            combo.setCurrentIndex(0)
