from __future__ import annotations

from whisper_widget.storage import HistoryStore


def test_history_store_add_list_delete_and_clear(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    store.init_db()

    first_id = store.add_history_item("first")
    second_id = store.add_history_item("second", source_device="mic", model="base.en", duration_seconds=1.25)

    items = store.list_history()
    assert [item.text for item in items] == ["second", "first"]
    assert items[0].source_device == "mic"
    assert items[0].duration_seconds == 1.25

    store.delete_history_item(first_id)
    assert [item.id for item in store.list_history()] == [second_id]

    store.clear_history()
    assert store.list_history() == []


def test_history_store_trims_oldest_items(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    store.init_db()
    for value in ["one", "two", "three"]:
        store.add_history_item(value)

    store.trim_history(2)

    assert [item.text for item in store.list_history()] == ["three", "two"]


def test_history_store_folders(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    store.init_db()
    item_id = store.add_history_item("foldered text")
    folder_id = store.add_folder("Work")

    store.assign_history_item_folder(item_id, folder_id)
    item = store.list_history()[0]

    assert item.folder_id == folder_id
    assert item.folder_name == "Work"
    assert [folder.name for folder in store.list_folders()] == ["Work"]

    store.rename_folder(folder_id, "Projects")
    assert store.list_folders()[0].name == "Projects"

    store.delete_folder(folder_id)
    item = store.list_history()[0]
    assert item.folder_id is None
    assert item.folder_name is None


def test_history_store_tags(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    store.init_db()
    item_id = store.add_history_item("tagged text")
    tag_id = store.add_tag("Client")

    store.assign_history_item_tag(item_id, tag_id)
    item = store.list_history()[0]

    assert item.tag_ids == (tag_id,)
    assert item.tags == ("Client",)

    store.remove_history_item_tag(item_id, tag_id)
    assert store.list_history()[0].tags == ()


def test_history_store_replaces_item_tag(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    store.init_db()
    item_id = store.add_history_item("movable text")
    first_tag = store.add_tag("First")
    second_tag = store.add_tag("Second")

    store.assign_history_item_tag(item_id, first_tag)
    store.assign_history_item_tag(item_id, second_tag)

    item = store.list_history()[0]
    assert item.tag_ids == (second_tag,)
    assert item.tags == ("Second",)


def test_history_store_bulk_moves_clears_and_deletes_items(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    store.init_db()
    first_id = store.add_history_item("first selected")
    second_id = store.add_history_item("second selected")
    tag_id = store.add_tag("Project")

    store.assign_history_items_tag([first_id, second_id], tag_id)
    assert {item.id: item.tags for item in store.list_history()} == {
        second_id: ("Project",),
        first_id: ("Project",),
    }

    store.clear_history_items_tag([first_id])
    items = {item.id: item.tags for item in store.list_history()}
    assert items[first_id] == ()
    assert items[second_id] == ("Project",)

    store.delete_history_items([first_id, second_id])
    assert store.list_history() == []


def test_history_store_renames_tag(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    store.init_db()
    tag_id = store.add_tag("Old Name")

    store.rename_tag(tag_id, "New Name")

    assert store.list_tags()[0].name == "New Name"


def test_history_store_migrates_folders_to_tags(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    store.init_db()
    item_id = store.add_history_item("legacy folder text")
    folder_id = store.add_folder("Legacy")
    store.assign_history_item_folder(item_id, folder_id)

    reopened = HistoryStore(tmp_path / "history.sqlite3")
    reopened.init_db()
    item = reopened.list_history()[0]

    assert item.tags == ("Legacy",)
    assert [tag.name for tag in reopened.list_tags()] == ["Legacy"]
