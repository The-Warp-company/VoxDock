from __future__ import annotations

import queue
import threading
from dataclasses import dataclass
from typing import Any

import numpy as np
from PySide6.QtCore import QObject, Signal

from whisper_widget.audio.vad import SpeechEvent
from whisper_widget.transcription.cuda import check_cuda_runtime
from whisper_widget.transcription.whisper_engine import WhisperEngine


@dataclass(frozen=True)
class TranscriptionJob:
    audio: np.ndarray
    sample_rate: int
    duration_seconds: float
    source_device: str | None


class TranscriptionQueue(QObject):
    loading_model = Signal()
    model_ready = Signal(str)
    transcription_started = Signal()
    transcription_finished = Signal(str, float, object)
    queue_changed = Signal(int, bool)
    warning = Signal(str)
    error = Signal(str)

    def __init__(self, settings: dict[str, Any], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self._queue: queue.Queue[TranscriptionJob] = queue.Queue(maxsize=1)
        self._stop = threading.Event()
        self._preload_requested = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._engine: WhisperEngine | None = None
        self._engine_label: str | None = None
        self._active = False

    @property
    def engine_label(self) -> str | None:
        return self._engine_label

    @property
    def pending_count(self) -> int:
        return self._queue.qsize()

    @property
    def is_busy(self) -> bool:
        with self._lock:
            return self._active or self._queue.qsize() > 0

    def can_accept(self) -> bool:
        return not self.is_busy

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._preload_requested.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def update_settings(self, settings: dict[str, Any]) -> None:
        self.settings = settings
        self._engine = None
        self._engine_label = None
        self.preload()

    def preload(self) -> None:
        self._preload_requested.set()

    def submit(self, event: SpeechEvent, source_device: str | None = None) -> bool:
        job = TranscriptionJob(
            audio=event.audio.copy(),
            sample_rate=event.sample_rate,
            duration_seconds=event.duration_seconds,
            source_device=source_device,
        )
        with self._lock:
            if self._active or self._queue.full():
                self.warning.emit("Still transcribing the previous speech. Wait for the queue to clear.")
                self._emit_queue_changed_locked()
                return False

            self._queue.put_nowait(job)
            self._emit_queue_changed_locked()
            return True

    def _run(self) -> None:
        while not self._stop.is_set():
            if self._preload_requested.is_set() and self._engine is None:
                self._preload_requested.clear()
                self._preload_engine()
                continue

            try:
                job = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue

            with self._lock:
                self._active = True
                self._emit_queue_changed_locked()
            self.transcription_started.emit()
            try:
                if self._engine is None:
                    self.loading_model.emit()
                    self._engine = self._build_engine()
                    self._engine_label = self._engine.model_label
                    self.model_ready.emit(self._engine_label)

                text = self._engine.transcribe_array(job.audio, job.sample_rate)
                self.transcription_finished.emit(text, job.duration_seconds, job.source_device)
            except Exception as exc:
                self.error.emit(str(exc))
            finally:
                with self._lock:
                    self._active = False
                    self._emit_queue_changed_locked()
                self._queue.task_done()

    def _preload_engine(self) -> None:
        try:
            self.loading_model.emit()
            self._engine = self._build_engine()
            self._engine_label = self._engine.model_label
            self.model_ready.emit(self._engine_label)
        except Exception as exc:
            self.error.emit(str(exc))

    def _build_engine(self) -> WhisperEngine:
        transcription = self.settings.get("transcription", {})
        model_size = str(transcription.get("model_size", "base.en"))
        device = str(transcription.get("device", "cpu"))
        compute_type = str(transcription.get("compute_type", "int8"))
        language = transcription.get("language", "en")
        beam_size = int(transcription.get("beam_size", 1))

        if device.lower() == "cuda":
            cuda_status = check_cuda_runtime()
            if not cuda_status.available:
                self.warning.emit(cuda_status.message)
                device = "cpu"
                compute_type = "int8"

        engine = WhisperEngine(
            model_size=model_size,
            device=device,
            compute_type=compute_type,
            language=language,
            beam_size=beam_size,
        )
        try:
            engine.load()
            return engine
        except Exception as exc:
            if model_size.lower() != "base.en" and _looks_like_model_file_error(exc):
                self.warning.emit(
                    "Selected model is not installed or is incomplete. Using Low."
                )
                model_size = "base.en"
                fallback_model = WhisperEngine(
                    model_size=model_size,
                    device=device,
                    compute_type=compute_type,
                    language=language,
                    beam_size=beam_size,
                )
                try:
                    fallback_model.load()
                    return fallback_model
                except Exception as fallback_exc:
                    if device.lower() != "cuda":
                        raise fallback_exc

            if device.lower() != "cuda":
                raise exc

        self.warning.emit("GPU mode failed. Falling back to CPU mode.")
        fallback = WhisperEngine(
            model_size=model_size,
            device="cpu",
            compute_type="int8",
            language=language,
            beam_size=beam_size,
        )
        fallback.load()
        return fallback

    def _emit_queue_changed_locked(self) -> None:
        self.queue_changed.emit(self._queue.qsize(), self._active)


def _looks_like_model_file_error(exc: Exception) -> bool:
    message = str(exc).lower()
    return "model.bin" in message or "unable to open file" in message or "no such file" in message
