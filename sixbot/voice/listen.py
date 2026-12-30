"""The microphone: wake word, one recorded command, then the Mac does the rest.

Runs next to the robot server on the Raspberry Pi, or on the Mac with its own microphone.
Needs: pip install ".[voice]"
"""

from __future__ import annotations

import io
import os
import wave

import httpx
import numpy as np

from ..auth import HEADER
from ..config import Settings

RATE = 16000
FRAME = 1280  # 80 ms
QUIET_END = 10  # frames of silence that end a command: 0.8 s
QUIET_GIVE_UP = 38  # nobody spoke for 3 s


def to_wav(samples: np.ndarray) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        wav.writeframes(samples.astype(np.int16).tobytes())
    return buffer.getvalue()


def record(next_frame, silence_rms: float, max_seconds: float) -> bytes | None:
    """Record until the speaker is done. None if nobody spoke."""
    frames, quiet, spoke = [], 0, False
    for _ in range(int(max_seconds * RATE / FRAME)):
        frame = next_frame()
        frames.append(frame)
        loud = float(np.sqrt(np.mean(frame.astype(np.float32) ** 2))) > silence_rms
        spoke, quiet = spoke or loud, 0 if loud else quiet + 1
        if quiet >= (QUIET_END if spoke else QUIET_GIVE_UP):
            break
    return to_wav(np.concatenate(frames)) if spoke else None


class Ears:
    def __init__(self, settings: Settings, wake: bool = True):
        import sounddevice

        self._threshold = settings.wake_threshold
        self._wake = self._load_wake_word(settings.wake_word) if wake else None
        self.loudest = 0.0  # since the last flush, to help choose SIXBOT_SILENCE_RMS
        device = settings.mic_device
        self._stream = sounddevice.InputStream(
            samplerate=RATE, channels=1, dtype="int16", blocksize=FRAME,
            device=int(device) if device and device.isdigit() else device)
        self._stream.start()

    @staticmethod
    def _load_wake_word(word: str):
        from openwakeword.model import Model
        from openwakeword.utils import download_models

        if not os.path.isfile(word):  # one of the ready-made words; downloaded only the first time
            download_models([word])
        return Model(wakeword_models=[word], inference_framework="onnx")

    def frame(self) -> np.ndarray:
        samples = self._stream.read(FRAME)[0][:, 0]
        self.loudest = max(self.loudest, float(np.sqrt(np.mean(samples.astype(np.float32) ** 2))))
        return samples

    def flush(self) -> None:
        self.loudest = 0.0
        if self._stream.read_available:
            self._stream.read(self._stream.read_available)

    def wait_for_wake_word(self) -> None:
        self.flush()
        self._wake.reset()
        while max(self._wake.predict(self.frame()).values()) < self._threshold:
            pass


def _stop(settings: Settings, http: httpx.Client) -> None:
    """The wake word always stops the robot: the robot first, then the Mac,
    so that a command it is still thinking about is dropped too."""
    for url in (settings.robot_url, settings.brain_url):
        try:
            http.post(url + "/stop", timeout=2)
        except httpx.HTTPError as error:
            print(f"stop did not reach {url}: {error}")


def run(settings: Settings, press_enter: bool = False) -> None:
    http = httpx.Client(headers={HEADER: settings.token})
    ears = Ears(settings, wake=not press_enter)
    if not press_enter:
        print(f"Listening. Say: {settings.wake_word.replace('_', ' ')}")
    while True:
        if press_enter:
            try:
                input("Press Enter, then speak. ")
            except (EOFError, KeyboardInterrupt):
                return
        else:
            ears.wait_for_wake_word()
        _stop(settings, http)
        ears.flush()
        print("\aListening...", flush=True)
        wav = record(ears.frame, settings.silence_rms, settings.max_record_s)
        if wav is None:
            print(f"Heard nobody. Loudest: {ears.loudest:.0f}, SIXBOT_SILENCE_RMS: {settings.silence_rms:.0f}")
            continue
        try:
            reply = http.post(settings.brain_url + "/voice", files={"audio": ("command.wav", wav, "audio/wav")},
                              timeout=settings.llm_timeout_s + 30)
            reply.raise_for_status()
            print(f"{reply.json()['heard']!r} -> {reply.json()['say']}")  # the robot itself says it out loud
        except httpx.HTTPError as error:
            print(f"the Mac did not answer: {error}")
            _tell(settings, http)


def _tell(settings: Settings, http: httpx.Client) -> None:
    from ..texts import text

    try:
        http.post(settings.robot_url + "/actions", json={"say": text("brain_down", settings.language)}, timeout=2)
    except httpx.HTTPError:
        pass
