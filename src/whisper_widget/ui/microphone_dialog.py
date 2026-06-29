from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from whisper_widget.audio.devices import AudioInputDevice, list_input_devices


class MicrophoneDialog(QDialog):
    selected = Signal(int)

    def __init__(self, selected_device_id: int | None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Select Microphone")
        self.setModal(True)
        self.selected_device_id = selected_device_id
        self.devices: list[AudioInputDevice] = []

        title = QLabel("Connected microphones")
        title.setObjectName("dialogTitle")

        self.list_widget = QListWidget()
        self.list_widget.itemDoubleClicked.connect(self._accept_current)

        self.status_label = QLabel("")
        self.status_label.setObjectName("messageLabel")
        self.status_label.setWordWrap(True)

        refresh_button = QPushButton("Refresh")
        refresh_button.clicked.connect(self.refresh)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.select_button = buttons.addButton("Select", QDialogButtonBox.ButtonRole.AcceptRole)
        self.select_button.clicked.connect(self._accept_current)
        buttons.rejected.connect(self.reject)

        footer = QHBoxLayout()
        footer.addWidget(refresh_button)
        footer.addStretch(1)
        footer.addWidget(buttons)

        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addWidget(self.list_widget, 1)
        layout.addWidget(self.status_label)
        layout.addLayout(footer)
        self.resize(520, 420)
        self.refresh()

    def refresh(self) -> None:
        self.devices = list_input_devices()
        self.list_widget.clear()
        self.select_button.setEnabled(bool(self.devices))

        if not self.devices:
            self.status_label.setText("No connected microphone was found.")
            return

        self.status_label.setText("Only usable connected Windows microphone inputs are shown.")
        selected_row = 0
        for index, device in enumerate(self.devices):
            item = QListWidgetItem(device.display_name)
            item.setData(Qt.ItemDataRole.UserRole, device.id)
            item.setToolTip(device.detail_name)
            self.list_widget.addItem(item)
            if device.id == self.selected_device_id:
                selected_row = index
        self.list_widget.setCurrentRow(selected_row)

    def _accept_current(self) -> None:
        item = self.list_widget.currentItem()
        if item is None:
            return
        self.selected_device_id = int(item.data(Qt.ItemDataRole.UserRole))
        self.selected.emit(self.selected_device_id)
        self.accept()
