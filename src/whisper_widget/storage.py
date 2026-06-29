from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable, Iterator
from pathlib import Path

from .app_paths import history_db_path


@dataclass(frozen=True)
class HistoryItem:
    id: int
    text: str
    created_at: str
    source_device: str | None
    model: str | None
    duration_seconds: float | None
    folder_id: int | None = None
    folder_name: str | None = None
    tag_ids: tuple[int, ...] = ()
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class ClipboardFolder:
    id: int
    name: str
    created_at: str


@dataclass(frozen=True)
class ClipboardTag:
    id: int
    name: str
    created_at: str


class HistoryStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or history_db_path()

    def init_db(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS clipboard_folders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS copy_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    source_device TEXT,
                    model TEXT,
                    duration_seconds REAL,
                    folder_id INTEGER REFERENCES clipboard_folders(id) ON DELETE SET NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS clipboard_tags (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS copy_history_tags (
                    history_id INTEGER NOT NULL REFERENCES copy_history(id) ON DELETE CASCADE,
                    tag_id INTEGER NOT NULL REFERENCES clipboard_tags(id) ON DELETE CASCADE,
                    PRIMARY KEY (history_id, tag_id)
                )
                """
            )
            self._ensure_history_columns(conn)
            self._migrate_folders_to_tags(conn)
            self._dedupe_history_tags(conn)
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_copy_history_created_at
                ON copy_history(created_at DESC)
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_copy_history_folder_id
                ON copy_history(folder_id)
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_copy_history_tags_tag_id
                ON copy_history_tags(tag_id)
                """
            )

    def add_history_item(
        self,
        text: str,
        source_device: str | None = None,
        model: str | None = None,
        duration_seconds: float | None = None,
    ) -> int:
        clean_text = text.strip()
        if not clean_text:
            raise ValueError("History text cannot be empty.")

        created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO copy_history (text, created_at, source_device, model, duration_seconds, folder_id)
                VALUES (?, ?, ?, ?, ?, NULL)
                """,
                (clean_text, created_at, source_device, model, duration_seconds),
            )
            return int(cursor.lastrowid)

    def list_history(self, limit: int = 200) -> list[HistoryItem]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT h.id, h.text, h.created_at, h.source_device, h.model, h.duration_seconds,
                       h.folder_id, f.name AS folder_name
                FROM copy_history h
                LEFT JOIN clipboard_folders f ON f.id = h.folder_id
                ORDER BY h.created_at DESC, h.id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        tag_map = self._history_tags_for_ids([int(row["id"]) for row in rows])
        return [
            HistoryItem(
                id=int(row["id"]),
                text=str(row["text"]),
                created_at=str(row["created_at"]),
                source_device=row["source_device"],
                model=row["model"],
                duration_seconds=row["duration_seconds"],
                folder_id=row["folder_id"],
                folder_name=row["folder_name"],
                tag_ids=tuple(tag_id for tag_id, _name in tag_map.get(int(row["id"]), [])),
                tags=tuple(name for _tag_id, name in tag_map.get(int(row["id"]), [])),
            )
            for row in rows
        ]

    def list_folders(self) -> list[ClipboardFolder]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, name, created_at
                FROM clipboard_folders
                ORDER BY name COLLATE NOCASE
                """
            ).fetchall()
        return [
            ClipboardFolder(id=int(row["id"]), name=str(row["name"]), created_at=str(row["created_at"]))
            for row in rows
        ]

    def add_folder(self, name: str) -> int:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Folder name cannot be empty.")
        created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO clipboard_folders (name, created_at)
                VALUES (?, ?)
                """,
                (clean_name, created_at),
            )
            return int(cursor.lastrowid)

    def list_tags(self) -> list[ClipboardTag]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, name, created_at
                FROM clipboard_tags
                ORDER BY name COLLATE NOCASE
                """
            ).fetchall()
        return [ClipboardTag(id=int(row["id"]), name=str(row["name"]), created_at=str(row["created_at"])) for row in rows]

    def add_tag(self, name: str) -> int:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Tag name cannot be empty.")
        created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO clipboard_tags (name, created_at)
                VALUES (?, ?)
                """,
                (clean_name, created_at),
            )
            return int(cursor.lastrowid)

    def delete_tag(self, tag_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM copy_history_tags WHERE tag_id = ?", (tag_id,))
            conn.execute("DELETE FROM clipboard_tags WHERE id = ?", (tag_id,))

    def rename_tag(self, tag_id: int, name: str) -> None:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Tag name cannot be empty.")
        with self._connect() as conn:
            conn.execute("UPDATE clipboard_tags SET name = ? WHERE id = ?", (clean_name, tag_id))

    def assign_history_item_tag(self, item_id: int, tag_id: int) -> None:
        self.assign_history_items_tag([item_id], tag_id)

    def assign_history_items_tag(self, item_ids: Iterable[int], tag_id: int) -> None:
        clean_ids = [int(item_id) for item_id in item_ids]
        if not clean_ids:
            return
        with self._connect() as conn:
            conn.executemany("DELETE FROM copy_history_tags WHERE history_id = ?", [(item_id,) for item_id in clean_ids])
            conn.executemany(
                """
                INSERT OR REPLACE INTO copy_history_tags (history_id, tag_id)
                VALUES (?, ?)
                """,
                [(item_id, int(tag_id)) for item_id in clean_ids],
            )

    def clear_history_items_tag(self, item_ids: Iterable[int]) -> None:
        clean_ids = [int(item_id) for item_id in item_ids]
        if not clean_ids:
            return
        placeholders = ",".join("?" for _item_id in clean_ids)
        with self._connect() as conn:
            conn.execute(f"DELETE FROM copy_history_tags WHERE history_id IN ({placeholders})", clean_ids)

    def remove_history_item_tag(self, item_id: int, tag_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM copy_history_tags WHERE history_id = ? AND tag_id = ?",
                (item_id, tag_id),
            )

    def rename_folder(self, folder_id: int, name: str) -> None:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Folder name cannot be empty.")
        with self._connect() as conn:
            conn.execute("UPDATE clipboard_folders SET name = ? WHERE id = ?", (clean_name, folder_id))

    def delete_folder(self, folder_id: int) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE copy_history SET folder_id = NULL WHERE folder_id = ?", (folder_id,))
            conn.execute("DELETE FROM clipboard_folders WHERE id = ?", (folder_id,))

    def assign_history_item_folder(self, item_id: int, folder_id: int | None) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE copy_history SET folder_id = ? WHERE id = ?", (folder_id, item_id))

    def delete_history_item(self, item_id: int) -> None:
        self.delete_history_items([item_id])

    def delete_history_items(self, item_ids: Iterable[int]) -> None:
        clean_ids = [int(item_id) for item_id in item_ids]
        if not clean_ids:
            return
        placeholders = ",".join("?" for _item_id in clean_ids)
        with self._connect() as conn:
            conn.execute(f"DELETE FROM copy_history_tags WHERE history_id IN ({placeholders})", clean_ids)
            conn.execute(f"DELETE FROM copy_history WHERE id IN ({placeholders})", clean_ids)

    def clear_history(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM copy_history_tags")
            conn.execute("DELETE FROM copy_history")

    def trim_history(self, max_items: int) -> None:
        if max_items < 1:
            self.clear_history()
            return

        with self._connect() as conn:
            keep_rows = conn.execute(
                """
                SELECT id
                FROM copy_history
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (max_items,),
            ).fetchall()
            keep_ids = [int(row["id"]) for row in keep_rows]
            if keep_ids:
                placeholders = ",".join("?" for _item_id in keep_ids)
                conn.execute(f"DELETE FROM copy_history_tags WHERE history_id NOT IN ({placeholders})", keep_ids)
            else:
                conn.execute("DELETE FROM copy_history_tags")
            conn.execute(
                """
                DELETE FROM copy_history
                WHERE id NOT IN (
                    SELECT id
                    FROM copy_history
                    ORDER BY created_at DESC, id DESC
                    LIMIT ?
                )
                """,
                (max_items,),
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def _ensure_history_columns(conn: sqlite3.Connection) -> None:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(copy_history)").fetchall()}
        if "folder_id" not in columns:
            conn.execute("ALTER TABLE copy_history ADD COLUMN folder_id INTEGER REFERENCES clipboard_folders(id) ON DELETE SET NULL")

    def _history_tags_for_ids(self, history_ids: list[int]) -> dict[int, list[tuple[int, str]]]:
        if not history_ids:
            return {}
        placeholders = ",".join("?" for _item_id in history_ids)
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT ht.history_id, t.id, t.name
                FROM copy_history_tags ht
                JOIN clipboard_tags t ON t.id = ht.tag_id
                WHERE ht.history_id IN ({placeholders})
                ORDER BY t.name COLLATE NOCASE
                """,
                history_ids,
            ).fetchall()
        result: dict[int, list[tuple[int, str]]] = {}
        for row in rows:
            result.setdefault(int(row["history_id"]), []).append((int(row["id"]), str(row["name"])))
        return result

    @staticmethod
    def _migrate_folders_to_tags(conn: sqlite3.Connection) -> None:
        folders = conn.execute("SELECT id, name, created_at FROM clipboard_folders").fetchall()
        for folder in folders:
            conn.execute(
                """
                INSERT OR IGNORE INTO clipboard_tags (name, created_at)
                VALUES (?, ?)
                """,
                (folder["name"], folder["created_at"]),
            )
            row = conn.execute("SELECT id FROM clipboard_tags WHERE name = ?", (folder["name"],)).fetchone()
            if row is None:
                continue
            tag_id = int(row["id"])
            history_rows = conn.execute("SELECT id FROM copy_history WHERE folder_id = ?", (folder["id"],)).fetchall()
            for history in history_rows:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO copy_history_tags (history_id, tag_id)
                    VALUES (?, ?)
                    """,
                    (history["id"], tag_id),
                )

    @staticmethod
    def _dedupe_history_tags(conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            DELETE FROM copy_history_tags
            WHERE EXISTS (
                SELECT 1
                FROM copy_history_tags earlier
                WHERE earlier.history_id = copy_history_tags.history_id
                  AND earlier.tag_id < copy_history_tags.tag_id
            )
            """
        )


def init_db() -> None:
    HistoryStore().init_db()


def add_history_item(
    text: str,
    source_device: str | None = None,
    model: str | None = None,
    duration_seconds: float | None = None,
) -> int:
    return HistoryStore().add_history_item(text, source_device, model, duration_seconds)


def list_history(limit: int = 200) -> list[HistoryItem]:
    return HistoryStore().list_history(limit)


def delete_history_item(item_id: int) -> None:
    HistoryStore().delete_history_item(item_id)


def delete_history_items(item_ids: Iterable[int]) -> None:
    HistoryStore().delete_history_items(item_ids)


def clear_history() -> None:
    HistoryStore().clear_history()


def trim_history(max_items: int) -> None:
    HistoryStore().trim_history(max_items)


def list_folders() -> list[ClipboardFolder]:
    return HistoryStore().list_folders()


def add_folder(name: str) -> int:
    return HistoryStore().add_folder(name)


def rename_folder(folder_id: int, name: str) -> None:
    HistoryStore().rename_folder(folder_id, name)


def delete_folder(folder_id: int) -> None:
    HistoryStore().delete_folder(folder_id)


def assign_history_item_folder(item_id: int, folder_id: int | None) -> None:
    HistoryStore().assign_history_item_folder(item_id, folder_id)


def list_tags() -> list[ClipboardTag]:
    return HistoryStore().list_tags()


def add_tag(name: str) -> int:
    return HistoryStore().add_tag(name)


def delete_tag(tag_id: int) -> None:
    HistoryStore().delete_tag(tag_id)


def rename_tag(tag_id: int, name: str) -> None:
    HistoryStore().rename_tag(tag_id, name)


def assign_history_item_tag(item_id: int, tag_id: int) -> None:
    HistoryStore().assign_history_item_tag(item_id, tag_id)


def assign_history_items_tag(item_ids: Iterable[int], tag_id: int) -> None:
    HistoryStore().assign_history_items_tag(item_ids, tag_id)


def clear_history_items_tag(item_ids: Iterable[int]) -> None:
    HistoryStore().clear_history_items_tag(item_ids)


def remove_history_item_tag(item_id: int, tag_id: int) -> None:
    HistoryStore().remove_history_item_tag(item_id, tag_id)
