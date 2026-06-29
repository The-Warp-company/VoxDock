from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


APP_NAME = "VoxDock"
LEGACY_APP_NAMES = ("LocalWhisperWidget",)


def app_data_dir() -> Path:
    return _app_data_dir(APP_NAME)


def legacy_app_data_dirs() -> list[Path]:
    return [_app_data_dir(name) for name in LEGACY_APP_NAMES]


def _app_data_dir(app_name: str) -> Path:
    base = os.environ.get("APPDATA")
    if base:
        return Path(base) / app_name
    return Path.home() / "AppData" / "Roaming" / app_name


def settings_path() -> Path:
    return app_data_dir() / "settings.json"


def history_db_path() -> Path:
    return app_data_dir() / "history.sqlite3"


def logs_dir() -> Path:
    return app_data_dir() / "logs"


def models_dir() -> Path:
    return app_data_dir() / "models"


def bundled_models_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent)) / "models"
    return Path(__file__).resolve().parents[2] / "models"


def bundled_model_path(model_size: str) -> Path | None:
    candidate = bundled_models_dir() / model_size
    if candidate.exists():
        return candidate
    return None


def ensure_app_dirs() -> None:
    _migrate_legacy_app_data()
    app_data_dir().mkdir(parents=True, exist_ok=True)
    logs_dir().mkdir(parents=True, exist_ok=True)
    models_dir().mkdir(parents=True, exist_ok=True)


def _migrate_legacy_app_data() -> None:
    current = app_data_dir()
    for legacy in legacy_app_data_dirs():
        if not legacy.exists() or legacy.resolve() == current.resolve():
            continue
        if not current.exists():
            try:
                shutil.copytree(legacy, current)
                return
            except OSError:
                current.mkdir(parents=True, exist_ok=True)
        for name in ["settings.json", "history.sqlite3"]:
            source = legacy / name
            target = current / name
            if source.exists() and not target.exists():
                try:
                    shutil.copy2(source, target)
                except OSError:
                    pass
        source_models = legacy / "models"
        target_models = current / "models"
        if source_models.exists() and not target_models.exists():
            try:
                shutil.copytree(source_models, target_models)
            except OSError:
                pass
