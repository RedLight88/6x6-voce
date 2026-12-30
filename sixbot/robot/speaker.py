"""Text to speech on the robot, with Piper."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path


def make_speaker(voice: str):
    """Returns a function that says a sentence and waits until it is finished."""
    if not voice:
        return lambda sentence: print(f"[robot says] {sentence}", flush=True)
    if not Path(voice).is_file():
        raise SystemExit(f"SIXBOT_PIPER_VOICE: no such file: {voice}")
    wav = str(Path(tempfile.mkdtemp(prefix="sixbot-")) / "say.wav")

    def speak(sentence: str) -> None:
        subprocess.run([sys.executable, "-m", "piper", "--model", voice, "--output_file", wav],
                       input=sentence.encode(), stderr=subprocess.PIPE, check=True, timeout=30)
        subprocess.run(["aplay", "-q", wav], check=True, timeout=120)

    return speak
