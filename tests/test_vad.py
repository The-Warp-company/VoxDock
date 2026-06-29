from __future__ import annotations

import numpy as np

from whisper_widget.audio.vad import EnergyVad, SpeechEvent


def test_energy_vad_emits_speech_after_silence():
    sample_rate = 1000
    frame = 100
    vad = EnergyVad(
        sample_rate=sample_rate,
        silence_ms=300,
        max_segment_seconds=5,
        pre_roll_ms=100,
        min_segment_ms=300,
        calibration_seconds=1.0,
        speech_start_frames=2,
    )

    silence = np.zeros(frame, dtype=np.float32)
    speech = np.ones(frame, dtype=np.float32) * 0.08

    for _ in range(10):
        assert vad.process_frame(silence) is None

    assert vad.calibrated
    emitted = None
    for current in [speech, speech, speech, speech, speech, silence, silence, silence]:
        result = vad.process_frame(current)
        if result is not None:
            emitted = result

    assert isinstance(emitted, SpeechEvent)
    assert emitted.sample_rate == sample_rate
    assert emitted.duration_seconds >= 0.3


def test_energy_vad_ignores_short_segments():
    sample_rate = 1000
    frame = 100
    vad = EnergyVad(
        sample_rate=sample_rate,
        silence_ms=200,
        max_segment_seconds=5,
        pre_roll_ms=0,
        min_segment_ms=600,
        calibration_seconds=0.2,
        speech_start_frames=1,
    )

    silence = np.zeros(frame, dtype=np.float32)
    speech = np.ones(frame, dtype=np.float32) * 0.08

    vad.process_frame(silence)
    vad.process_frame(silence)

    emitted = None
    for current in [speech, silence, silence]:
        result = vad.process_frame(current)
        if result is not None:
            emitted = result

    assert emitted is None
