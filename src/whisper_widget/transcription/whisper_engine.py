from __future__ import annotations

import os
import tempfile
import wave
from pathlib import Path

import numpy as np

from whisper_widget.app_paths import bundled_model_path, models_dir


class WhisperEngine:
    def __init__(
        self,
        model_size: str = "base.en",
        device: str = "cpu",
        compute_type: str = "int8",
        language: str | None = "en",
        beam_size: int = 1,
    ) -> None:
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.language = language if language and language.lower() != "auto" else None
        self.beam_size = beam_size
        self._model = None

    @property
    def model_label(self) -> str:
        return f"{self.model_size}/{self.device}/{self.compute_type}"

    def load(self) -> None:
        if self._model is not None:
            return

        if self.device.lower() == "cuda":
            from whisper_widget.transcription.cuda import check_cuda_runtime

            cuda_status = check_cuda_runtime()
            if not cuda_status.available:
                raise RuntimeError(cuda_status.message)

        try:
            from faster_whisper import WhisperModel
        except Exception as exc:
            raise RuntimeError("faster-whisper is not installed. Run pip install -r requirements.txt.") from exc

        model_path = bundled_model_path(self.model_size)
        model_name_or_path = str(model_path) if model_path is not None else self.model_size
        cache_dir = models_dir()
        cache_dir.mkdir(parents=True, exist_ok=True)
        self._model = WhisperModel(
            model_name_or_path,
            device=self.device,
            compute_type=self.compute_type,
            download_root=str(cache_dir),
        )

    def transcribe_array(self, audio: np.ndarray, sample_rate: int) -> str:
        if self._model is None:
            self.load()

        clean_audio = np.asarray(audio, dtype=np.float32).reshape(-1)
        if len(clean_audio) == 0:
            return ""

        wav_path = self._write_temp_wav(clean_audio, sample_rate)
        try:
            segments, _info = self._model.transcribe(
                str(wav_path),
                language=self.language,
                beam_size=self.beam_size,
            )
            return " ".join(segment.text.strip() for segment in segments if segment.text.strip()).strip()
        finally:
            try:
                wav_path.unlink(missing_ok=True)
            except OSError:
                pass

    def _write_temp_wav(self, audio: np.ndarray, sample_rate: int) -> Path:
        clamped = np.clip(audio, -1.0, 1.0)
        pcm = (clamped * 32767).astype(np.int16)

        fd, path = tempfile.mkstemp(prefix="voxdock_", suffix=".wav")
        os.close(fd)
        wav_path = Path(path)

        with wave.open(str(wav_path), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(sample_rate)
            handle.writeframes(pcm.tobytes())

        return wav_path
