from __future__ import annotations

import threading
import time
from typing import Any

import numpy as np
from PySide6.QtCore import QObject, Signal

from .vad import SpeechEvent


class AudioRecorder(QObject):
    recording_finished = Signal(object)
    level_changed = Signal(float)
    status_changed = Signal(str)
    warning = Signal(str)
    error = Signal(str)
    stopped = Signal()

    def __init__(
        self,
        sample_rate: int = 16000,
        silence_ms: int = 900,
        max_segment_seconds: int = 30,
        frame_ms: int = 30,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.sample_rate = sample_rate
        self.silence_ms = silence_ms
        self.max_segment_seconds = max_segment_seconds
        self.frame_ms = frame_ms
        self.blocksize = int(sample_rate * frame_ms / 1000)
        self._running = threading.Event()
        self._discard_on_stop = False
        self._frames_lock = threading.Lock()
        self._recorded_frames: list[np.ndarray] = []
        self._stream_sample_rate = sample_rate
        self._thread: threading.Thread | None = None
        self._stream: Any | None = None

    @property
    def is_running(self) -> bool:
        return self._running.is_set()

    def configure(self, sample_rate: int, silence_ms: int, max_segment_seconds: int) -> None:
        self.sample_rate = sample_rate
        self.silence_ms = silence_ms
        self.max_segment_seconds = max_segment_seconds
        self.blocksize = int(sample_rate * self.frame_ms / 1000)

    def start(self, device_id: int | None = None) -> None:
        if self.is_running:
            return

        with self._frames_lock:
            self._recorded_frames = []
        self._stream_sample_rate = self.sample_rate
        self._discard_on_stop = False
        self._running.set()
        self._thread = threading.Thread(target=self._run, args=(device_id,), daemon=True)
        self._thread.start()

    def stop(self, discard: bool = False) -> None:
        if not self.is_running:
            return

        self._discard_on_stop = discard
        self._running.clear()
        stream = self._stream
        if stream is not None:
            try:
                stream.abort()
            except Exception:
                pass

        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)

    def _run(self, device_id: int | None) -> None:
        try:
            import sounddevice as sd
        except Exception:
            self.error.emit("sounddevice is not installed. Run pip install -r requirements.txt.")
            self._running.clear()
            self.stopped.emit()
            return

        self.status_changed.emit("Opening microphone...")
        had_error = False
        try:
            stream_sample_rate = self._resolve_sample_rate(sd, device_id)
            self._stream_sample_rate = stream_sample_rate
            with sd.InputStream(
                samplerate=stream_sample_rate,
                blocksize=max(1, int(stream_sample_rate * self.frame_ms / 1000)),
                channels=1,
                dtype="float32",
                device=device_id,
                extra_settings=_input_extra_settings(sd, device_id),
                callback=self._audio_callback,
            ) as stream:
                self._stream = stream
                self.status_changed.emit("Recording...")
                while self._running.is_set():
                    time.sleep(0.05)
        except Exception as exc:
            had_error = True
            self.error.emit(f"Microphone capture failed: {exc}")
        finally:
            self._stream = None
            self._running.clear()
            self._finish_recording(discard=self._discard_on_stop or had_error)
            self.stopped.emit()

    def _resolve_sample_rate(self, sd: Any, device_id: int | None) -> int:
        try:
            sd.check_input_settings(
                device=device_id,
                channels=1,
                samplerate=self.sample_rate,
                dtype="float32",
            )
            return self.sample_rate
        except Exception:
            pass

        try:
            device = sd.query_devices(device_id, "input")
            fallback_rate = int(float(device.get("default_samplerate", self.sample_rate)))
            sd.check_input_settings(
                device=device_id,
                channels=1,
                samplerate=fallback_rate,
                dtype="float32",
            )
        except Exception:
            raise

        self.warning.emit(
            f"Selected microphone does not accept {self.sample_rate} Hz. Capturing at {fallback_rate} Hz."
        )
        return fallback_rate

    def _audio_callback(self, indata: np.ndarray, frames: int, time_info: Any, status: Any) -> None:
        if status:
            self.warning.emit(str(status))

        frame = np.asarray(indata, dtype=np.float32).reshape(-1).copy()
        self.level_changed.emit(_rms(frame))
        with self._frames_lock:
            self._recorded_frames.append(frame)

    def _finish_recording(self, discard: bool) -> None:
        with self._frames_lock:
            frames = self._recorded_frames
            self._recorded_frames = []

        self.level_changed.emit(0.0)
        if discard or not frames:
            return

        audio = np.concatenate(frames).astype(np.float32, copy=False)
        if len(audio) == 0:
            return

        self.recording_finished.emit(
            SpeechEvent(
                audio=audio,
                sample_rate=self._stream_sample_rate,
                duration_seconds=len(audio) / self._stream_sample_rate,
            )
        )


def _rms(frame: np.ndarray) -> float:
    if len(frame) == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(frame, dtype=np.float32))))


def _input_extra_settings(sd: Any, device_id: int | None) -> Any | None:
    try:
        device = sd.query_devices(device_id, "input")
        hostapi_index = int(device.get("hostapi", -1))
        hostapi = sd.query_hostapis(hostapi_index)
        hostapi_name = str(hostapi.get("name", ""))
    except Exception:
        return None

    if "WASAPI" not in hostapi_name.upper() or not hasattr(sd, "WasapiSettings"):
        return None

    try:
        return sd.WasapiSettings(exclusive=False)
    except Exception:
        return None
