from __future__ import annotations

import numpy as np

from whisper_widget.audio.vad import SpeechEvent
from whisper_widget.settings import DEFAULT_SETTINGS
from whisper_widget.transcription.queue import TranscriptionQueue


def test_transcription_queue_rejects_when_pending():
    transcriber = TranscriptionQueue(DEFAULT_SETTINGS)
    event = SpeechEvent(audio=np.zeros(1600, dtype=np.float32), sample_rate=16000, duration_seconds=0.1)

    assert transcriber.submit(event, "mic") is True
    assert transcriber.pending_count == 1
    assert transcriber.can_accept() is False
    assert transcriber.submit(event, "mic") is False
    assert transcriber.pending_count == 1
