"""Speech to text on the Mac: mlx-whisper on Apple silicon, faster-whisper elsewhere."""

from __future__ import annotations

import io
import platform
import threading
import wave

import numpy as np

from ..config import Settings

RATE = 16000
HINTS = {
    "ro": "Comenzi pentru robot: mergi înainte, mergi înapoi, stânga, dreapta, stop, caută în jur, aprinde luminile.",
    "en": "Robot commands: move forward, go back, turn left, turn right, stop, search around, lights on.",
}


class BadAudio(ValueError):
    pass


def read_wav(data: bytes) -> np.ndarray:
    try:
        with wave.open(io.BytesIO(data)) as wav:
            rate, width, channels = wav.getframerate(), wav.getsampwidth(), wav.getnchannels()
            frames = wav.readframes(wav.getnframes())
    except (wave.Error, EOFError) as error:
        raise BadAudio(f"not a WAV file: {error}") from error
    if (rate, width) != (RATE, 2):
        raise BadAudio(f"expected 16 kHz, 16 bit; got {rate} Hz, {width * 8} bit")
    samples = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768
    return samples.reshape(-1, channels).mean(axis=1)


class SpeechToText:
    def __init__(self, settings: Settings):
        self.language = settings.stt_language or None
        self._hint = HINTS.get(settings.stt_language, "")
        self._lock = threading.Lock()  # one recording at a time
        backend = settings.stt_backend
        if backend == "auto":
            apple = platform.system() == "Darwin" and platform.machine() == "arm64"
            backend = "mlx" if apple else "faster-whisper"
        if backend == "mlx":
            self._transcribe = self._mlx(settings.stt_model or "mlx-community/whisper-large-v3-turbo")
        else:
            self._transcribe = self._faster(settings.stt_model or "small")

    def _mlx(self, model: str):
        import mlx_whisper

        def run(samples):
            return mlx_whisper.transcribe(samples, path_or_hf_repo=model, language=self.language,
                                          initial_prompt=self._hint, condition_on_previous_text=False)["text"]

        # mlx_whisper loads the model (and downloads it, 1.6 GB) at the first transcription. Do that now, not while
        # somebody waits: the first command would be too old by the time it is understood.
        run(np.zeros(RATE, np.float32))
        return run

    def _faster(self, model: str):
        from faster_whisper import WhisperModel

        whisper = WhisperModel(model, device="cpu", compute_type="int8")

        def run(samples):
            segments, _ = whisper.transcribe(samples, language=self.language, beam_size=1,
                                             vad_filter=True, initial_prompt=self._hint)
            return " ".join(segment.text.strip() for segment in segments)
        return run

    def transcribe(self, wav: bytes) -> str:
        samples = read_wav(wav)
        # Whisper invents sentences on silence. Do not even ask.
        if len(samples) < RATE * 0.2 or float(np.sqrt(np.mean(samples ** 2))) < 0.002:
            return ""
        with self._lock:
            return self._transcribe(samples).strip()
