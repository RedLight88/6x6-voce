"""Text to speech on the robot, with Piper."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import wave
from pathlib import Path


def make_speaker(voice: str):
    """Returns a function that says a sentence and waits until it is finished."""
    if not voice:
        return lambda sentence: print(f"[robot says] {sentence}", flush=True)
    if not Path(voice).is_file():
        raise SystemExit(f"SIXBOT_PIPER_VOICE: no such file: {voice}")
    player = shutil.which("aplay") or shutil.which("afplay")  # Linux, macOS
    if player is None:
        raise SystemExit("SIXBOT_PIPER_VOICE is set, but there is no aplay to play the sound with")
    from piper_tts import PiperVoice

    model = PiperVoice.load(voice)  # stays loaded: the next sentences start at once
    path = str(Path(tempfile.mkdtemp(prefix="sixbot-")) / "say.wav")

    def speak(sentence: str) -> None:
        with wave.open(path, "wb") as wav:
            model.synthesize_wav(sentence, wav)
        subprocess.run([player, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=120)

    return speak
