"""Every setting of both machines. Override with a SIXBOT_... variable or in `.env`."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SIXBOT_", env_file=".env", extra="ignore")

    # --- both machines
    token: str = ""                               # shared secret, the same on the robot and on the Mac
    language: Literal["ro", "en"] = "ro"          # fixed sentences such as "Ceva e în cale."
    robot_url: str = "http://127.0.0.1:8001"
    brain_url: str = "http://127.0.0.1:8000"

    # --- robot: network
    robot_host: str = "127.0.0.1"                 # 0.0.0.0 to be reachable from the Mac
    robot_port: int = 8001

    # --- robot: safety. The LLM cannot get past these.
    max_power: float = Field(0.6, gt=0, le=1)     # share of full motor power
    turn_power: float = Field(0.5, gt=0, le=1)
    stop_cm: float = 40                           # stop when something is closer, in the driving direction
    allow_blind_driving: bool = False             # True = drive even when a distance sensor gives no reading
    stop_on_link_loss: bool = True                # stop if the Mac disconnects during an action
    motor_timeout_s: float = 0.5                  # motors stop if the running function goes silent this long

    # --- robot: calibration, used when there is no IMU / no encoders
    seconds_per_turn_90: float = 1.5
    meters_per_second: float = 0.4                # at max_power
    camera_fov_deg: float = 66

    # --- robot: picking up. Measure these on the real robot.
    qr_size_cm: float = Field(8, gt=0)            # side of the printed QR code; its size in the picture gives the distance
    grab_cm: float = Field(20, gt=0)              # distance from the camera to the code at which the gripper can close
    creep_stop_cm: float = 8                      # replaces stop_cm for the last slow steps towards the object
    creep_power: float = Field(0.4, gt=0, le=1)   # share of max_power for those steps

    telemetry_every_s: float = 10
    piper_voice: str = ""                         # path of a Piper .onnx voice; empty = print only

    # --- brain: network and storage
    brain_host: str = "127.0.0.1"                 # 0.0.0.0 to be reachable from the robot
    brain_port: int = 8000
    data_dir: Path = Path("data")

    # --- brain: language model
    ollama_url: str = "http://127.0.0.1:11434"
    llm_model: str = "gemma4:e4b"
    llm_timeout_s: float = 60
    history_turns: int = 6

    # --- brain: the team's video recognition, see brain/vision.py
    vision_function: str = ""                     # "module:function", or empty if it reports to POST /detections
    vision_labels: str = ""                       # what it can recognise: "person, chair, red ball"; told to the LLM
    vision_min_confidence: float = 0.5
    vision_wait_s: float = 2                      # how long to wait for a report about a new frame

    # --- brain: reading QR codes, for pick_up; see QRLink in brain/vision.py
    qr_function: str = ""                         # "module:function"

    # --- brain: speech to text
    stt_backend: Literal["auto", "mlx", "faster-whisper"] = "auto"
    stt_model: str = ""                           # empty = a good default for the backend
    stt_language: str = "ro"                      # "ro", "en", or empty to detect it each time

    # --- microphone (`sixbot voice`)
    wake_word: str = "hey_jarvis"
    wake_threshold: float = 0.5
    mic_device: str | None = None
    silence_rms: float = 500
    max_record_s: float = 8


@lru_cache
def get_settings() -> Settings:
    return Settings()


def check_exposure(host: str, token: str) -> None:
    """A robot that anybody on the Wi-Fi can drive is not a default we want."""
    if host not in ("127.0.0.1", "localhost", "::1") and len(token) < 16:
        raise SystemExit(
            f"Refusing to listen on {host} without a token.\n"
            "Make one with:  python -m sixbot token\n"
            "and put the same SIXBOT_TOKEN=... in .env on the robot and on the Mac.")
