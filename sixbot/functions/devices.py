"""Lights, voice, status."""

from __future__ import annotations

from typing import Annotated

from ..registry import Text, robot_function
from ..robot.context import Context


@robot_function(
    "Switch the lights on or off.",
    category="devices", needs=("set_lights",), max_seconds=5,
    spoken={"ro": "aprind și sting luminile", "en": "switch the lights on and off"},
    phrases={"aprinde luminile": {"on": True}, "aprinde lumina": {"on": True},
             "stinge luminile": {"on": False}, "stinge lumina": {"on": False},
             "lights on": {"on": True}, "turn on the lights": {"on": True},
             "lights off": {"on": False}, "turn off the lights": {"on": False}})
def lights(ctx: Context, on: bool = True):
    ctx.hw.set_lights(on)  # a request: the vision module decides if the LEDs really light up


@robot_function(
    "Say a sentence out loud, when the user asks the robot to say something at a certain point. "
    "Never use it for ordinary answers.",
    category="devices", max_seconds=5,
    spoken={"ro": "spun ce îmi ceri", "en": "say what you ask me to"})
def say(ctx: Context, sentence: Annotated[str, Text("In the user's language.")]):
    ctx.say(sentence)


@robot_function(
    "Read out all sensors: battery, distances, heading. For a question about a single reading, "
    "answer from the sensor readings instead.",
    category="devices", max_seconds=5,
    spoken={"ro": "spun starea bateriei și a senzorilor", "en": "report battery and sensors"},
    phrases={"raportează starea": {}, "care e starea ta": {}, "status": {}, "status report": {}})
def report_status(ctx: Context):
    names = {
        "front_cm": {"ro": "în față {} centimetri", "en": "{} centimetres in front"},
        "rear_cm": {"ro": "în spate {} centimetri", "en": "{} centimetres behind"},
        "battery_volts": {"ro": "bateria {} volți", "en": "battery {} volts"},
        "motion_blocked_by": {"ro": "mișcare blocată: {}", "en": "motion blocked: {}"},
    }
    readings = ctx.snapshot()
    items = [names[key][ctx.settings.language].format(round(value) if key.endswith("_cm") else value)
             for key, value in readings.items() if key in names]
    ctx.say(ctx.text("status", items=", ".join(items) or "-"))
    return readings
