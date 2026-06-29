from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class SpeechEvent:
    audio: np.ndarray
    sample_rate: int
    duration_seconds: float


class EnergyVad:
    def __init__(
        self,
        sample_rate: int,
        silence_ms: int = 550,
        max_segment_seconds: int = 30,
        pre_roll_ms: int = 300,
        min_segment_ms: int = 400,
        calibration_seconds: float = 0.5,
        speech_start_frames: int = 2,
    ) -> None:
        self.sample_rate = sample_rate
        self.silence_samples_limit = int(sample_rate * silence_ms / 1000)
        self.max_segment_samples = int(sample_rate * max_segment_seconds)
        self.pre_roll_samples = int(sample_rate * pre_roll_ms / 1000)
        self.min_segment_samples = int(sample_rate * min_segment_ms / 1000)
        self.calibration_samples_needed = int(sample_rate * calibration_seconds)
        self.speech_start_frames = max(1, speech_start_frames)

        self.speech_threshold = 0.01
        self.calibrated = False

        self._calibration_frames: list[np.ndarray] = []
        self._calibration_samples = 0
        self._pre_roll: deque[np.ndarray] = deque()
        self._pre_roll_count = 0
        self._speech_frames: list[np.ndarray] = []
        self._in_speech = False
        self._above_threshold_frames = 0
        self._silence_samples = 0

    def calibrate(self, frames: list[np.ndarray]) -> None:
        clean_frames = [self._normalize_frame(frame) for frame in frames if len(frame) > 0]
        if not clean_frames:
            self.speech_threshold = 0.01
            self.calibrated = True
            return

        audio = np.concatenate(clean_frames)
        ambient_rms = self._rms(audio)
        self.speech_threshold = max(ambient_rms * 2.5, 0.01)
        self.calibrated = True
        self._calibration_frames.clear()
        self._calibration_samples = 0

    def process_frame(self, frame: np.ndarray) -> SpeechEvent | None:
        clean_frame = self._normalize_frame(frame)
        if len(clean_frame) == 0:
            return None

        if not self.calibrated:
            self._calibration_frames.append(clean_frame)
            self._calibration_samples += len(clean_frame)
            if self._calibration_samples >= self.calibration_samples_needed:
                self.calibrate(self._calibration_frames)
            return None

        rms = self._rms(clean_frame)
        is_speech = rms >= self.speech_threshold

        if not self._in_speech:
            self._append_pre_roll(clean_frame)
            if is_speech:
                self._above_threshold_frames += 1
            else:
                self._above_threshold_frames = 0

            if self._above_threshold_frames >= self.speech_start_frames:
                self._in_speech = True
                self._speech_frames = list(self._pre_roll)
                self._silence_samples = 0
                self._above_threshold_frames = 0
            return None

        self._speech_frames.append(clean_frame)
        if is_speech:
            self._silence_samples = 0
        else:
            self._silence_samples += len(clean_frame)

        total_samples = sum(len(item) for item in self._speech_frames)
        should_finish = (
            self._silence_samples >= self.silence_samples_limit
            or total_samples >= self.max_segment_samples
        )
        if not should_finish:
            return None

        audio = np.concatenate(self._speech_frames) if self._speech_frames else np.array([], dtype=np.float32)
        self._reset_segment_state()
        if len(audio) < self.min_segment_samples:
            return None

        return SpeechEvent(
            audio=audio.astype(np.float32, copy=False),
            sample_rate=self.sample_rate,
            duration_seconds=len(audio) / self.sample_rate,
        )

    def _append_pre_roll(self, frame: np.ndarray) -> None:
        self._pre_roll.append(frame)
        self._pre_roll_count += len(frame)
        while self._pre_roll_count > self.pre_roll_samples and self._pre_roll:
            removed = self._pre_roll.popleft()
            self._pre_roll_count -= len(removed)

    def _reset_segment_state(self) -> None:
        self._pre_roll.clear()
        self._pre_roll_count = 0
        self._speech_frames = []
        self._in_speech = False
        self._above_threshold_frames = 0
        self._silence_samples = 0

    @staticmethod
    def _normalize_frame(frame: np.ndarray) -> np.ndarray:
        array = np.asarray(frame, dtype=np.float32)
        if array.ndim > 1:
            array = array.reshape(-1)
        return array

    @staticmethod
    def _rms(frame: np.ndarray) -> float:
        if len(frame) == 0:
            return 0.0
        return float(np.sqrt(np.mean(np.square(frame, dtype=np.float32))))
