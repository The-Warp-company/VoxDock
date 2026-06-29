from __future__ import annotations

import sys
import time
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from whisper_widget.app_paths import ensure_app_dirs
from whisper_widget.settings import SettingsStore
from whisper_widget.single_instance import SingleInstanceGuard
from whisper_widget.storage import HistoryStore
from whisper_widget.ui.main_window import MainWindow


def main() -> int:
    if "--cuda-smoke-test" in sys.argv:
        return _cuda_smoke_test()

    ensure_app_dirs()
    smoke_test = "--smoke-test" in sys.argv
    app = QApplication(sys.argv)
    app.setApplicationName("VoxDock")
    app.setQuitOnLastWindowClosed(False)

    single_instance = None
    if not smoke_test:
        single_instance = SingleInstanceGuard()
        if not single_instance.acquire():
            return 0

    stylesheet = Path(__file__).resolve().parent / "ui" / "styles.qss"
    if stylesheet.exists():
        app.setStyleSheet(stylesheet.read_text(encoding="utf-8"))

    settings_store = SettingsStore()
    history_store = HistoryStore()
    window = MainWindow(settings_store, history_store)
    if single_instance is not None:
        single_instance.activated.connect(window.show_widget)
    window.show()
    if smoke_test:
        QTimer.singleShot(300, window.quit_app)
    return int(app.exec())


def _cuda_smoke_test() -> int:
    lines: list[str] = []

    def log(message: str) -> None:
        lines.append(message)
        print(message)

    log_path = _arg_value("--smoke-log")
    started = time.perf_counter()
    try:
        import numpy as np

        from whisper_widget.transcription.cuda import check_cuda_runtime
        from whisper_widget.transcription.whisper_engine import WhisperEngine

        cuda_status = check_cuda_runtime()
        log(str(cuda_status))
        if not cuda_status.available:
            return 2

        engine = WhisperEngine(
            model_size="base.en",
            device="cuda",
            compute_type="float16",
            language="en",
            beam_size=1,
        )
        engine.load()
        log(f"loaded {engine.model_label} in {time.perf_counter() - started:.2f}s")
        text = engine.transcribe_array(np.zeros(16000, dtype=np.float32), 16000)
        log(f"transcribed {text!r}")
        return 0
    except Exception as exc:
        log(f"error {type(exc).__name__}: {exc}")
        return 1
    finally:
        if log_path:
            Path(log_path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def _arg_value(prefix: str) -> str | None:
    marker = prefix + "="
    for arg in sys.argv:
        if arg.startswith(marker):
            return arg[len(marker) :]
    return None
