from __future__ import annotations

import numpy as np

from whisper_widget.audio.recorder import AudioRecorder
from whisper_widget.audio.vad import SpeechEvent


def test_audio_recorder_emits_single_finished_recording():
    recorder = AudioRecorder(sample_rate=16000)
    recorder._stream_sample_rate = 16000
    recorder._recorded_frames = [
        np.ones(160, dtype=np.float32) * 0.1,
        np.ones(160, dtype=np.float32) * 0.2,
    ]
    emitted: list[SpeechEvent] = []
    recorder.recording_finished.connect(emitted.append)

    recorder._finish_recording(discard=False)

    assert len(emitted) == 1
    assert emitted[0].sample_rate == 16000
    assert emitted[0].duration_seconds == 0.02
    assert emitted[0].audio.shape == (320,)
    assert recorder._recorded_frames == []


def test_audio_recorder_discards_recording():
    recorder = AudioRecorder(sample_rate=16000)
    recorder._recorded_frames = [np.ones(160, dtype=np.float32)]
    emitted: list[SpeechEvent] = []
    recorder.recording_finished.connect(emitted.append)

    recorder._finish_recording(discard=True)

    assert emitted == []
    assert recorder._recorded_frames == []
