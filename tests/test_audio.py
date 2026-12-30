import numpy as np
import pytest

from sixbot.brain.stt import BadAudio, read_wav
from sixbot.voice.listen import FRAME, record, to_wav

QUIET, LOUD = np.zeros(FRAME, np.int16), np.full(FRAME, 8000, np.int16)


def frames(*parts):
    queue = [frame for frame, count in parts for _ in range(count)]
    return lambda: queue.pop(0) if queue else QUIET


def test_recording_ends_after_the_speaker_does():
    wav = record(frames((QUIET, 5), (LOUD, 12), (QUIET, 100)), silence_rms=500, max_seconds=8)
    samples = read_wav(wav)
    assert len(samples) == (5 + 12 + 10) * FRAME
    assert samples.max() == pytest.approx(8000 / 32768)


def test_a_pause_does_not_cut_the_sentence():
    wav = record(frames((LOUD, 5), (QUIET, 8), (LOUD, 5)), silence_rms=500, max_seconds=8)
    assert len(read_wav(wav)) == (5 + 8 + 5 + 10) * FRAME


def test_silence_is_not_sent():
    assert record(frames(), silence_rms=500, max_seconds=8) is None


def test_other_audio_is_refused():
    with pytest.raises(BadAudio):
        read_wav(b"not a wav")
    slow = bytearray(to_wav(LOUD))
    slow[24:28] = (8000).to_bytes(4, "little")
    with pytest.raises(BadAudio):
        read_wav(bytes(slow))
