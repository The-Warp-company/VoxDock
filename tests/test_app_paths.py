from __future__ import annotations

from whisper_widget.app_paths import app_data_dir, ensure_app_dirs, legacy_app_data_dirs, models_dir


def test_ensure_app_dirs_migrates_legacy_data(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    legacy = legacy_app_data_dirs()[0]
    legacy_models = legacy / "models" / "custom"
    legacy_models.mkdir(parents=True)
    (legacy / "settings.json").write_text('{"window": {"x": 12}}\n', encoding="utf-8")
    (legacy / "history.sqlite3").write_bytes(b"sqlite")
    (legacy_models / "model.bin").write_bytes(b"model")

    ensure_app_dirs()

    current = app_data_dir()
    assert current.name == "VoxDock"
    assert (current / "settings.json").read_text(encoding="utf-8") == '{"window": {"x": 12}}\n'
    assert (current / "history.sqlite3").read_bytes() == b"sqlite"
    assert (models_dir() / "custom" / "model.bin").read_bytes() == b"model"
