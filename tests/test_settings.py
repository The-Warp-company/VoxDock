from __future__ import annotations

import json

from whisper_widget.settings import DEFAULT_SETTINGS, SettingsStore


def test_settings_store_creates_defaults(tmp_path):
    path = tmp_path / "settings.json"
    store = SettingsStore(path)

    settings = store.load()

    assert settings["transcription"]["model_size"] == DEFAULT_SETTINGS["transcription"]["model_size"]
    assert path.exists()


def test_settings_store_merges_missing_defaults(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"window": {"x": 10}, "audio": {"sample_rate": 8000}}), encoding="utf-8")
    store = SettingsStore(path)

    settings = store.load()

    assert settings["window"]["x"] == 10
    assert settings["audio"]["sample_rate"] == 8000
    assert settings["audio"]["vad_silence_ms"] == DEFAULT_SETTINGS["audio"]["vad_silence_ms"]
    assert settings["history"]["max_items"] == DEFAULT_SETTINGS["history"]["max_items"]
