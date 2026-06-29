from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from whisper_widget.clipboard import copy_text
from whisper_widget.storage import ClipboardTag, HistoryItem, HistoryStore

from .icons import copy_icon, delete_icon, tag_icon


@dataclass(frozen=True)
class FolderEntry:
    key: str
    label: str
    count: int


class ClipboardItemRow(QFrame):
    clicked = Signal(int)

    def __init__(self, item_id: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.item_id = item_id
        self.setObjectName("clipboardItem")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(52)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.item_id)
            event.accept()
            return
        super().mousePressEvent(event)


class ClipboardFolderRow(QFrame):
    clicked = Signal(str)

    def __init__(self, folder_key: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.folder_key = folder_key
        self.setObjectName("clipboardFolder")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(58)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.folder_key)
            event.accept()
            return
        super().mousePressEvent(event)


class TagManagerDialog(QDialog):
    changed = Signal()

    def __init__(self, history_store: HistoryStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.history_store = history_store
        self.tags: list[ClipboardTag] = []
        self.setWindowTitle("Tag Manager")
        self.setModal(True)
        self._build_ui()
        self.refresh_tags()

    def _build_ui(self) -> None:
        title = QLabel("Tag Manager")
        title.setObjectName("dialogTitle")

        self.tag_list = QListWidget()
        self.tag_list.setObjectName("folderList")
        self.tag_list.currentItemChanged.connect(self._update_buttons)

        self.new_button = QPushButton("New")
        self.new_button.clicked.connect(self.create_tag)

        self.rename_button = QPushButton("Rename")
        self.rename_button.clicked.connect(self.rename_selected)

        self.delete_button = QPushButton("Delete")
        self.delete_button.setObjectName("dangerButton")
        self.delete_button.clicked.connect(self.delete_selected)

        close_button = QPushButton("Close")
        close_button.clicked.connect(self.accept)

        actions = QHBoxLayout()
        actions.addWidget(self.new_button)
        actions.addWidget(self.rename_button)
        actions.addWidget(self.delete_button)
        actions.addStretch(1)
        actions.addWidget(close_button)

        root = QVBoxLayout(self)
        root.addWidget(title)
        root.addWidget(self.tag_list, 1)
        root.addLayout(actions)
        self.resize(380, 420)

    def refresh_tags(self) -> None:
        self.tags = self.history_store.list_tags()
        current_id = self._selected_tag_id()
        self.tag_list.blockSignals(True)
        self.tag_list.clear()
        for tag in self.tags:
            item = QListWidgetItem(tag.name)
            item.setData(Qt.ItemDataRole.UserRole, tag.id)
            self.tag_list.addItem(item)
            if tag.id == current_id:
                self.tag_list.setCurrentItem(item)
        if current_id is None and self.tag_list.count() > 0:
            self.tag_list.setCurrentRow(0)
        self.tag_list.blockSignals(False)
        self._update_buttons()

    def create_tag(self) -> None:
        name, ok = QInputDialog.getText(self, "New Tag", "Tag name")
        if not ok or not name.strip():
            return
        try:
            self.history_store.add_tag(name)
        except Exception as exc:
            QMessageBox.warning(self, "New Tag", str(exc))
            return
        self.changed.emit()
        self.refresh_tags()

    def rename_selected(self) -> None:
        tag_id = self._selected_tag_id()
        current_name = self._selected_tag_name()
        if tag_id is None or current_name is None:
            return
        name, ok = QInputDialog.getText(self, "Rename Tag", "Tag name", text=current_name)
        if not ok or not name.strip():
            return
        try:
            self.history_store.rename_tag(tag_id, name)
        except Exception as exc:
            QMessageBox.warning(self, "Rename Tag", str(exc))
            return
        self.changed.emit()
        self.refresh_tags()

    def delete_selected(self) -> None:
        tag_id = self._selected_tag_id()
        tag_name = self._selected_tag_name()
        if tag_id is None or tag_name is None:
            return
        result = QMessageBox.question(
            self,
            "Delete Tag",
            f"Delete '{tag_name}' and move its clipboard items to Untagged?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if result != QMessageBox.StandardButton.Yes:
            return
        self.history_store.delete_tag(tag_id)
        self.changed.emit()
        self.refresh_tags()

    def _selected_tag_id(self) -> int | None:
        item = self.tag_list.currentItem()
        if item is None:
            return None
        return int(item.data(Qt.ItemDataRole.UserRole))

    def _selected_tag_name(self) -> str | None:
        item = self.tag_list.currentItem()
        return item.text() if item is not None else None

    def _update_buttons(self) -> None:
        has_tag = self._selected_tag_id() is not None
        self.rename_button.setEnabled(has_tag)
        self.delete_button.setEnabled(has_tag)


class ClipboardDialog(QDialog):
    changed = Signal()

    def __init__(self, history_store: HistoryStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Clipboard")
        self.setModal(True)
        self.history_store = history_store
        self.items: list[HistoryItem] = []
        self.tags: list[ClipboardTag] = []
        self.folder_entries: list[FolderEntry] = []
        self.visible_items: list[HistoryItem] = []
        self.selected_item_ids: set[int] = set()
        self.current_folder_key: str | None = None

        self._build_ui()
        self.refresh_all()

    def _build_ui(self) -> None:
        self.group_combo = QComboBox()
        self.group_combo.addItem("Tags", "tag")
        self.group_combo.addItem("Dates", "date")
        self.group_combo.addItem("Last 7 days", "7")
        self.group_combo.addItem("Last 30 days", "30")
        self.group_combo.addItem("Last 60 days", "60")
        self.group_combo.addItem("All items", "none")
        self.group_combo.currentIndexChanged.connect(self._group_changed)

        title = QLabel("Clipboard")
        title.setObjectName("dialogTitle")

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search copied text or tag")
        self.search_input.textChanged.connect(self.refresh_items)

        self.sort_combo = QComboBox()
        self.sort_combo.addItem("Newest", "newest")
        self.sort_combo.addItem("Oldest", "oldest")
        self.sort_combo.addItem("A-Z", "az")
        self.sort_combo.addItem("Z-A", "za")
        self.sort_combo.currentIndexChanged.connect(self.refresh_items)

        self.tag_manager_button = QPushButton("Tag Manager")
        self.tag_manager_button.setIcon(tag_icon())
        self.tag_manager_button.clicked.connect(self.open_tag_manager)

        controls = QHBoxLayout()
        controls.addWidget(self.search_input, 1)
        controls.addWidget(self.group_combo)
        controls.addWidget(self.sort_combo)
        controls.addWidget(self.tag_manager_button)

        self.count_label = QLabel("")
        self.count_label.setObjectName("messageLabel")
        self.selection_label = QLabel("")
        self.selection_label.setObjectName("messageLabel")

        self.back_button = QPushButton("Back")
        self.back_button.clicked.connect(self._show_folder_root)
        self.path_label = QLabel("")
        self.path_label.setObjectName("messageLabel")
        path_row = QHBoxLayout()
        path_row.addWidget(self.back_button)
        path_row.addWidget(self.path_label, 1)

        status_row = QHBoxLayout()
        status_row.addWidget(self.count_label)
        status_row.addStretch(1)
        status_row.addWidget(self.selection_label)

        self.items_container = QWidget()
        self.items_layout = QVBoxLayout(self.items_container)
        self.items_layout.setContentsMargins(0, 0, 0, 0)
        self.items_layout.setSpacing(7)

        self.items_scroll = QScrollArea()
        self.items_scroll.setWidgetResizable(True)
        self.items_scroll.setWidget(self.items_container)

        preview_label = QLabel("Selected text")
        preview_label.setObjectName("fieldLabel")
        self.preview = QTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setMinimumHeight(82)
        self.preview.setMaximumHeight(130)

        self.copy_button = QPushButton("Copy")
        self.copy_button.setIcon(copy_icon())
        self.copy_button.clicked.connect(self.copy_selected)

        self.delete_button = QPushButton("Delete")
        self.delete_button.setObjectName("dangerButton")
        self.delete_button.setIcon(delete_icon())
        self.delete_button.clicked.connect(self.delete_selected)

        self.tag_combo = QComboBox()
        self.move_button = QPushButton("Move")
        self.move_button.setIcon(tag_icon())
        self.move_button.clicked.connect(self.move_selected)

        clear_button = QPushButton("Clear Clipboard")
        clear_button.setObjectName("dangerButton")
        clear_button.clicked.connect(self.clear_all)

        close_button = QPushButton("Close")
        close_button.clicked.connect(self.accept)

        actions = QHBoxLayout()
        actions.addWidget(self.copy_button)
        actions.addWidget(self.delete_button)
        actions.addSpacing(12)
        actions.addWidget(QLabel("Move to"))
        actions.addWidget(self.tag_combo)
        actions.addWidget(self.move_button)
        actions.addStretch(1)
        actions.addWidget(clear_button)
        actions.addWidget(close_button)

        main = QFrame()
        main.setObjectName("clipboardMain")
        layout = QVBoxLayout(main)
        layout.addWidget(title)
        layout.addLayout(controls)
        layout.addLayout(path_row)
        layout.addLayout(status_row)
        layout.addWidget(self.items_scroll, 1)
        layout.addWidget(preview_label)
        layout.addWidget(self.preview)
        layout.addLayout(actions)

        root = QVBoxLayout(self)
        root.addWidget(main, 1)
        self.resize(940, 640)

    def refresh_all(self) -> None:
        self.items = self.history_store.list_history(1000)
        self.tags = self.history_store.list_tags()
        self._populate_tag_combo()
        self.refresh_items()

    def refresh_items(self) -> None:
        self.items = self.history_store.list_history(1000)
        base_items = self._search_filtered_items(self.items)
        self.folder_entries = self._folder_entries(base_items)
        grouped = self._group_mode() != "none"
        valid_folder_keys = {entry.key for entry in self.folder_entries}
        if not grouped:
            self.current_folder_key = None
            self.visible_items = self._sort_items(base_items)
        elif self.current_folder_key not in valid_folder_keys:
            self.current_folder_key = None
            self.visible_items = []
        elif self.current_folder_key is None:
            self.visible_items = []
        else:
            self.visible_items = self._sort_items(self._items_for_current_folder(base_items))

        visible_ids = {item.id for item in self.visible_items}
        self.selected_item_ids.intersection_update(visible_ids)
        self._render_items()
        self._update_preview()

        self._update_path_state()
        if grouped and self.current_folder_key is None:
            folder_word = "folder" if len(self.folder_entries) == 1 else "folders"
            self.count_label.setText(f"{len(self.folder_entries)} {folder_word}")
        else:
            item_word = "item" if len(self.visible_items) == 1 else "items"
            self.count_label.setText(f"{len(self.visible_items)} {item_word}")

    def open_tag_manager(self) -> None:
        dialog = TagManagerDialog(self.history_store, self)
        dialog.changed.connect(self.refresh_all)
        dialog.exec()
        self.refresh_all()

    def copy_selected(self) -> None:
        items = self._selected_history_items()
        if not items:
            return
        copy_text("\n\n".join(item.text for item in items))

    def delete_selected(self) -> None:
        items = self._selected_history_items()
        if not items:
            return
        if len(items) > 1:
            result = QMessageBox.question(
                self,
                "Delete Clipboard Items",
                f"Delete {len(items)} selected clipboard items?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if result != QMessageBox.StandardButton.Yes:
                return
        self.history_store.delete_history_items([item.id for item in items])
        self.selected_item_ids.clear()
        self.changed.emit()
        self.refresh_all()

    def move_selected(self) -> None:
        items = self._selected_history_items()
        if not items:
            return
        tag_id = int(self.tag_combo.currentData())
        item_ids = [item.id for item in items]
        if tag_id == -1:
            self.history_store.clear_history_items_tag(item_ids)
        else:
            self.history_store.assign_history_items_tag(item_ids, tag_id)
        self.selected_item_ids.clear()
        self.changed.emit()
        self.refresh_all()

    def clear_all(self) -> None:
        result = QMessageBox.question(
            self,
            "Clear Clipboard",
            "Delete all copied text history from local SQLite storage?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if result != QMessageBox.StandardButton.Yes:
            return
        self.history_store.clear_history()
        self.selected_item_ids.clear()
        self.changed.emit()
        self.refresh_all()

    def _populate_tag_combo(self) -> None:
        current = self.tag_combo.currentData() if hasattr(self, "tag_combo") else -1
        self.tag_combo.blockSignals(True)
        self.tag_combo.clear()
        self.tag_combo.addItem("Untagged", -1)
        for tag in self.tags:
            self.tag_combo.addItem(tag.name, tag.id)
        index = self.tag_combo.findData(current)
        self.tag_combo.setCurrentIndex(index if index >= 0 else 0)
        self.tag_combo.blockSignals(False)

    def _search_filtered_items(self, items: list[HistoryItem]) -> list[HistoryItem]:
        query = self.search_input.text().strip().lower()
        if not query:
            return items
        return [
            item
            for item in items
            if query in item.text.lower() or any(query in tag.lower() for tag in item.tags)
        ]

    def _group_mode(self) -> str:
        return str(self.group_combo.currentData() or "tag")

    def _folder_entries(self, items: list[HistoryItem]) -> list[FolderEntry]:
        mode = self._group_mode()
        entries = [FolderEntry("all", "All Clipboard", len(items))]

        if mode == "none":
            return entries

        if mode == "tag":
            untagged_count = sum(1 for item in items if _item_tag_id(item) is None)
            entries.append(FolderEntry("tag:none", "Untagged", untagged_count))
            counts = {tag.id: 0 for tag in self.tags}
            for item in items:
                tag_id = _item_tag_id(item)
                if tag_id in counts:
                    counts[tag_id] += 1
            entries.extend(FolderEntry(f"tag:{tag.id}", tag.name, counts[tag.id]) for tag in self.tags)
            return entries

        if mode == "date":
            counts: dict[str, int] = {}
            labels: dict[str, str] = {}
            for item in items:
                parsed = _parse_timestamp(item.created_at)
                key = parsed.strftime("%Y-%m-%d")
                labels[key] = parsed.strftime("%b %d, %Y").replace(" 0", " ")
                counts[key] = counts.get(key, 0) + 1
            for key in sorted(counts, reverse=True):
                entries.append(FolderEntry(f"date:{key}", labels[key], counts[key]))
            return entries

        days = int(mode)
        counts = {bucket: 0 for bucket in _bucket_order(days)}
        for item in items:
            counts[_age_bucket(item.created_at, days)] += 1
        entries.extend(FolderEntry(f"bucket:{bucket}", bucket, count) for bucket, count in counts.items() if count)
        return entries

    def _items_for_current_folder(self, items: list[HistoryItem]) -> list[HistoryItem]:
        key = self.current_folder_key
        if key == "all":
            return items
        if key == "tag:none":
            return [item for item in items if _item_tag_id(item) is None]
        if key.startswith("tag:"):
            tag_id = int(key.split(":", 1)[1])
            return [item for item in items if _item_tag_id(item) == tag_id]
        if key.startswith("date:"):
            day_key = key.split(":", 1)[1]
            return [item for item in items if _parse_timestamp(item.created_at).strftime("%Y-%m-%d") == day_key]
        if key.startswith("bucket:"):
            days = int(self.group_combo.currentData())
            bucket = key.split(":", 1)[1]
            return [item for item in items if _age_bucket(item.created_at, days) == bucket]
        return items

    def _sort_items(self, items: list[HistoryItem]) -> list[HistoryItem]:
        sort_mode = self.sort_combo.currentData()
        if sort_mode == "az":
            return sorted(items, key=lambda item: _one_line_text(item.text).lower())
        if sort_mode == "za":
            return sorted(items, key=lambda item: _one_line_text(item.text).lower(), reverse=True)
        reverse = sort_mode != "oldest"
        return sorted(items, key=lambda item: _parse_timestamp(item.created_at), reverse=reverse)

    def _render_items(self) -> None:
        while self.items_layout.count():
            child = self.items_layout.takeAt(0)
            widget = child.widget()
            if widget is not None:
                widget.deleteLater()

        if self._group_mode() != "none" and self.current_folder_key is None:
            if not self.folder_entries:
                empty = QLabel("No clipboard folders match this view.")
                empty.setObjectName("emptyHistory")
                empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self.items_layout.addWidget(empty, 1)
                return
            for entry in self.folder_entries:
                self.items_layout.addWidget(self._build_folder_row(entry))
            self.items_layout.addStretch(1)
            return

        if not self.visible_items:
            empty = QLabel("No clipboard items match this folder.")
            empty.setObjectName("emptyHistory")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.items_layout.addWidget(empty, 1)
            return

        for item in self.visible_items:
            self.items_layout.addWidget(self._build_item_row(item))
        self.items_layout.addStretch(1)

    def _build_folder_row(self, entry: FolderEntry) -> ClipboardFolderRow:
        row = ClipboardFolderRow(entry.key)
        row.clicked.connect(self._open_folder)

        layout = QHBoxLayout(row)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(10)

        icon = QLabel("")
        icon.setObjectName("folderIcon")
        icon.setPixmap(tag_icon(18).pixmap(18, 18))
        icon.setFixedWidth(34)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(icon)

        label_stack = QVBoxLayout()
        label_stack.setSpacing(2)
        name = QLabel(entry.label)
        name.setObjectName("folderName")
        name.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        meta = QLabel(self._folder_meta(entry))
        meta.setObjectName("messageLabel")
        meta.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        label_stack.addWidget(name)
        label_stack.addWidget(meta)
        layout.addLayout(label_stack, 1)

        count = QLabel(str(entry.count))
        count.setObjectName("folderCount")
        count.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        count.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(count)

        chevron = QLabel(">")
        chevron.setObjectName("messageLabel")
        chevron.setFixedWidth(16)
        chevron.setAlignment(Qt.AlignmentFlag.AlignCenter)
        chevron.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(chevron)

        return row

    def _build_item_row(self, item: HistoryItem) -> ClipboardItemRow:
        row = ClipboardItemRow(item.id)
        row.setProperty("selected", item.id in self.selected_item_ids)
        row.clicked.connect(self._toggle_item_selection)

        layout = QHBoxLayout(row)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(10)

        selected = QCheckBox()
        selected.setToolTip("Select")
        selected.setChecked(item.id in self.selected_item_ids)
        selected.toggled.connect(partial(self._set_item_selected, item.id))
        layout.addWidget(selected)

        date = QLabel(_format_timestamp(item.created_at))
        date.setObjectName("historyTimestamp")
        date.setFixedWidth(140)
        date.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(date)

        tag_text = _item_tag_name(item) or "Untagged"
        tag = QLabel(_one_line_text(tag_text, 18))
        tag.setObjectName("tagPill")
        tag.setFixedWidth(116)
        tag.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(tag)

        text = QLabel(_one_line_text(item.text))
        text.setObjectName("clipboardRowText")
        text.setWordWrap(False)
        text.setToolTip(item.text)
        text.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        text.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(text, 1)

        copy_button = QPushButton("")
        copy_button.setObjectName("historyIconButton")
        copy_button.setIcon(copy_icon())
        copy_button.setToolTip("Copy")
        copy_button.clicked.connect(partial(self._copy_item, item))
        layout.addWidget(copy_button)

        delete_button = QPushButton("")
        delete_button.setObjectName("historyIconButton")
        delete_button.setProperty("danger", True)
        delete_button.setIcon(delete_icon())
        delete_button.setToolTip("Delete")
        delete_button.clicked.connect(partial(self._delete_item, item))
        layout.addWidget(delete_button)

        return row

    def _group_changed(self) -> None:
        self.current_folder_key = None
        self.selected_item_ids.clear()
        self.refresh_items()

    def _open_folder(self, folder_key: str) -> None:
        self.current_folder_key = folder_key
        self.selected_item_ids.clear()
        self.refresh_items()

    def _show_folder_root(self) -> None:
        self.current_folder_key = None
        self.selected_item_ids.clear()
        self.refresh_items()

    def _update_path_state(self) -> None:
        grouped = self._group_mode() != "none"
        in_folder = grouped and self.current_folder_key is not None
        self.back_button.setVisible(in_folder)
        if not grouped:
            self.path_label.setText("All items")
            return
        if not in_folder:
            self.path_label.setText("Folders")
            return
        self.path_label.setText(f"Folders > {self._current_folder_label()}")

    def _current_folder_label(self) -> str:
        for entry in self.folder_entries:
            if entry.key == self.current_folder_key:
                return entry.label
        return "Selected folder"

    def _folder_meta(self, entry: FolderEntry) -> str:
        item_word = "item" if entry.count == 1 else "items"
        if entry.key == "all":
            return f"Everything in clipboard, {entry.count} {item_word}"
        if entry.key == "tag:none":
            return f"Untagged notes, {entry.count} {item_word}"
        if entry.key.startswith("tag:"):
            return f"Tag folder, {entry.count} {item_word}"
        if entry.key.startswith("date:"):
            return f"Date folder, {entry.count} {item_word}"
        if entry.key.startswith("bucket:"):
            return f"Date range, {entry.count} {item_word}"
        return f"{entry.count} {item_word}"

    def _toggle_item_selection(self, item_id: int) -> None:
        self._set_item_selected(item_id, item_id not in self.selected_item_ids)

    def _set_item_selected(self, item_id: int, selected: bool) -> None:
        if selected:
            self.selected_item_ids.add(item_id)
        else:
            self.selected_item_ids.discard(item_id)
        self._render_items()
        self._update_preview()

    def _copy_item(self, item: HistoryItem) -> None:
        copy_text(item.text)

    def _delete_item(self, item: HistoryItem) -> None:
        self.history_store.delete_history_item(item.id)
        self.selected_item_ids.discard(item.id)
        self.changed.emit()
        self.refresh_all()

    def _update_preview(self) -> None:
        items = self._selected_history_items()
        if not items:
            self.preview.setPlainText("")
            self.selection_label.setText("No selection")
        elif len(items) == 1:
            self.preview.setPlainText(items[0].text)
            self.selection_label.setText("1 selected")
        else:
            self.preview.setPlainText("\n\n".join(item.text for item in items))
            self.selection_label.setText(f"{len(items)} selected")
        self._update_buttons()

    def _update_buttons(self) -> None:
        has_selection = bool(self.selected_item_ids)
        self.copy_button.setEnabled(has_selection)
        self.delete_button.setEnabled(has_selection)
        self.move_button.setEnabled(has_selection)
        self.tag_combo.setEnabled(has_selection)

    def _selected_history_items(self) -> list[HistoryItem]:
        return [item for item in self.visible_items if item.id in self.selected_item_ids]


def _item_tag_id(item: HistoryItem) -> int | None:
    return item.tag_ids[0] if item.tag_ids else None


def _item_tag_name(item: HistoryItem) -> str | None:
    return item.tags[0] if item.tags else None


def _one_line_text(value: str, max_chars: int = 180) -> str:
    text = " ".join(value.split())
    if len(text) <= max_chars:
        return text
    return f"{text[: max_chars - 3]}..."


def _parse_timestamp(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value).astimezone()
    except Exception:
        return datetime.min.replace(tzinfo=datetime.now().astimezone().tzinfo)


def _format_timestamp(value: str) -> str:
    parsed = _parse_timestamp(value)
    return parsed.strftime("%b %d, %Y %I:%M %p").replace(" 0", " ")


def _bucket_order(days: int) -> list[str]:
    if days <= 7:
        return ["Last 7 days", "Older"]
    if days <= 30:
        return ["Last 7 days", "8-30 days", "Older"]
    return ["Last 7 days", "8-30 days", "31-60 days", "Older"]


def _age_bucket(created_at: str, days: int) -> str:
    created = _parse_timestamp(created_at)
    now = datetime.now().astimezone()
    age = now - created
    if age <= timedelta(days=7):
        return "Last 7 days"
    if days >= 30 and age <= timedelta(days=30):
        return "8-30 days"
    if days >= 60 and age <= timedelta(days=60):
        return "31-60 days"
    return "Older"
