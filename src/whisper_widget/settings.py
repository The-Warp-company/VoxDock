from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from .app_paths import settings_path


DEFAULT_SETTINGS: dict[str, Any] = {
    "window": {
        "x": None,
        "y": None,
        "width": 500,
        "height": 630,
        "always_on_top": True,
        "mode": "full",
        "start_collapsed": False,
    },
    "audio": {
        "input_device_id": None,
        "sample_rate": 16000,
        "auto_listen_on_launch": False,
        "vad_silence_ms": 550,
        "max_segment_seconds": 30,
    },
    "transcription": {
        "engine": "faster-whisper",
        "model_size": "base.en",
        "device": "cpu",
        "compute_type": "int8",
        "language": "en",
        "beam_size": 1,
    },
    "history": {
        "max_items": 200,
    },
    "privacy": {
        "save_audio_debug_files": False,
    },
}


def _merge_defaults(defaults: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(defaults)
    for key, value in current.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_defaults(merged[key], value)
        else:
            merged[key] = value
    return merged


class SettingsStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or settings_path()

    def load(self) -> dict[str, Any]:
        if not self.path.exists():
            settings = copy.deepcopy(DEFAULT_SETTINGS)
            self.save(settings)
            return settings

        try:
            with self.path.open("r", encoding="utf-8") as handle:
                loaded = json.load(handle)
        except (OSError, json.JSONDecodeError):
            loaded = {}

        if not isinstance(loaded, dict):
            loaded = {}

        settings = _merge_defaults(DEFAULT_SETTINGS, loaded)
        self.save(settings)
        return settings

    def save(self, settings: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("w", encoding="utf-8") as handle:
            json.dump(settings, handle, indent=2, sort_keys=True)
            handle.write("\n")
