"""Driving."""

from __future__ import annotations

from typing import Annotated, Literal

from ..registry import Num, robot_function
from ..robot.context import Blocked, Context

Speed = Annotated[int, Num(10, 100, "Percent of the allowed speed. Slow is 25, fast is 100.")]


# "Move back a little", in every form: a phrase has to match the whole sentence, and gemma4:e4b sometimes only talks
# about it. "dăte" is there because speech to text may write "dă-te" as one word. One second is about 25 cm
# while max_speed_mps is 0.5.
BACK_A_LITTLE = {
    f"{verb} {how.format(back)}".strip(): {"direction": "backward", "seconds": 1}
    for verb in ("dă-te", "dăte", "du-te", "mergi", "dă", "")
    for how in ("puțin mai {}", "puțin {}", "un pic mai {}", "un pic {}", "mai {}",
                "mai {} puțin", "mai {} un pic", "{} puțin", "{} un pic")
    for back in ("în spate", "înapoi")
}


def _or_blocked(ctx: Context, outcome: str) -> None:
    if outcome == "obstacle":
        raise Blocked(ctx.text("obstacle"))


@robot_function(
    "Drive straight forward or backward for a number of seconds.",
    category="motion", moves=True, needs=("distance_cm",), max_seconds=15,
    spoken={"ro": "merg înainte și înapoi", "en": "drive forward and backward"},
    phrases={
        "mergi înainte": {"direction": "forward"}, "mergi în față": {"direction": "forward"},
        "du-te înainte": {"direction": "forward"}, "înainte": {"direction": "forward"},
        "mergi înapoi": {"direction": "backward"}, "mergi în spate": {"direction": "backward"},
        "dă înapoi": {"direction": "backward"}, "înapoi": {"direction": "backward"},
        "dă-te înapoi": {"direction": "backward"}, "dăte înapoi": {"direction": "backward"},
        "dă-te în spate": {"direction": "backward"}, "dăte în spate": {"direction": "backward"},
        **BACK_A_LITTLE,
        "move forward": {"direction": "forward"}, "go forward": {"direction": "forward"},
        "forward": {"direction": "forward"},
        "move backward": {"direction": "backward"}, "go back": {"direction": "backward"},
        "backward": {"direction": "backward"},
    })
def move(ctx: Context, direction: Literal["forward", "backward"],
         seconds: Annotated[float, Num(0.2, 10)] = 2, speed: Speed = 50):
    power = speed / 100 * (1 if direction == "forward" else -1)
    _or_blocked(ctx, ctx.drive_for(power, power, seconds))


@robot_function(
    "Drive straight for a distance in metres. Use it when the user gives a distance and not a time.",
    category="motion", moves=True, needs=("distance_cm",), max_seconds=90,
    spoken={"ro": "merg o distanță anume", "en": "drive an exact distance"})
def move_distance(ctx: Context, direction: Literal["forward", "backward"],
                  meters: Annotated[float, Num(0.1, 5)], speed: Speed = 50):
    _or_blocked(ctx, ctx.drive_distance(meters if direction == "forward" else -meters, speed / 100))


@robot_function(
    "Turn on the spot.",
    category="motion", moves=True, needs=("turn_clearance_cm",), max_seconds=30,
    spoken={"ro": "mă întorc la stânga și la dreapta", "en": "turn left and right"},
    phrases={
        "stânga": {"direction": "left"}, "la stânga": {"direction": "left"},
        "ia-o la stânga": {"direction": "left"}, "întoarce-te la stânga": {"direction": "left"},
        "dreapta": {"direction": "right"}, "la dreapta": {"direction": "right"},
        "ia-o la dreapta": {"direction": "right"}, "întoarce-te la dreapta": {"direction": "right"},
        "întoarce-te": {"direction": "left", "degrees": 180},
        "left": {"direction": "left"}, "turn left": {"direction": "left"},
        "right": {"direction": "right"}, "turn right": {"direction": "right"},
        "turn around": {"direction": "left", "degrees": 180},
    })
def turn(ctx: Context, direction: Literal["left", "right"], degrees: Annotated[float, Num(1, 360)] = 90):
    ctx.turn_by(degrees if direction == "right" else -degrees)


@robot_function(
    "Stop the wheels and drop everything that is still planned.",
    category="motion",
    spoken={"ro": "mă opresc", "en": "stop"})
def stop(ctx: Context):
    # The brain sends "stop" straight to POST /stop. This runs only when the LLM
    # puts a stop inside a list; the executor then drops what comes after it.
    ctx.halt()
    ctx.cancel_navigation()


@robot_function(
    "Stand still for a while. Only useful between two other actions.",
    category="motion", max_seconds=65,
    spoken={"ro": "aștept", "en": "wait"})
def wait(ctx: Context, seconds: Annotated[float, Num(0.1, 60)] = 2):
    ctx.sleep(seconds)


@robot_function(
    "Wander around the room by itself, avoiding obstacles.",
    category="motion", moves=True, needs=("distance_cm", "explore_room"), max_seconds=130,
    spoken={"ro": "explorez camera", "en": "explore the room"},
    phrases={"explorează": {}, "explorează camera": {}, "plimbă-te": {}, "explore": {}, "explore the room": {}})
def explore(ctx: Context, seconds: Annotated[float, Num(5, 120)] = 30, speed: Speed = 40):
    ctx.hw.explore_room(ctx, seconds, speed / 100)
