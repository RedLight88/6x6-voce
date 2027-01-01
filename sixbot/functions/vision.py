"""Seeing. The team's video recognition does it, connected in brain/vision.py."""

from __future__ import annotations

import math
import time
from typing import Annotated, Iterator

from ..registry import Num, Only, Text, robot_function
from ..robot import hardware
from ..robot.context import Context

Target = Annotated[str, Text("What to look for, as a short noun in English: person, red ball, chair.", 60)]
Camera = Annotated[hardware.Camera, Only(hardware.CAMERAS, "no_rear_camera")]
OVERLAP = 0.25  # neighbouring frames share at least this part, so nothing is cut in half by both edges


def step_deg(fov_deg: float) -> float:
    """How far to turn between two frames, so that whole steps make a full circle."""
    return 360 / math.ceil(360 / (fov_deg * (1 - OVERLAP)))


def full_circle(ctx: Context) -> Iterator[None]:
    """Turns once around, stopping for every frame."""
    step = step_deg(ctx.settings.camera_fov_deg)
    for frame in range(round(360 / step)):
        if frame:
            ctx.turn_by(step)
            ctx.sleep(0.3)  # let the picture settle
        yield


@robot_function(
    "Look through the camera and say which objects are there. Does not move.",
    category="vision", needs=("camera_jpeg",), max_seconds=20,
    spoken={"ro": "mă uit și spun ce văd", "en": "look and say what I see"},
    phrases={"ce vezi": {}, "uită-te": {}, "ce e în fața ta": {}, "ce e în spatele tău": {"camera": "rear"},
             "what do you see": {}, "look": {}, "what is behind you": {"camera": "rear"}})
def look(ctx: Context, camera: Camera = "front"):
    return _tell(ctx, [found["label"] for found in ctx.see(camera)])


def _tell(ctx: Context, labels: list[str]) -> str:
    ctx.say(ctx.text("i_see", things=ctx.names(labels)) if labels else ctx.text("i_see_nothing"))
    return "saw " + (", ".join(dict.fromkeys(labels)) or "nothing")


@robot_function(
    "Turn in a full circle and look around. With a target it stops when it sees it, facing it. "
    "Without a target it tells what is in the room.",
    category="vision", moves=True, needs=("camera_jpeg", "turn_clearance_cm"), max_seconds=180,
    spoken={"ro": "caut în jur", "en": "search around"},
    phrases={"caută în jur": {}, "uită-te în jur": {}, "search around": {}, "look around": {}})
def search_around(ctx: Context, target: Target = ""):
    labels = []
    for _ in full_circle(ctx):
        if not target:
            labels += [found["label"] for found in ctx.see()]
            continue
        found = ctx.detect(target)
        if found:
            face(ctx, found)
            ctx.say(ctx.text("found", target=target))
            return f"found {target}"
    if not target:
        return _tell(ctx, labels)
    ctx.say(ctx.text("not_found", target=target))
    return f"{target} not found"


def face(ctx: Context, found: dict, tolerance_deg: float = 8) -> bool:
    """Turn towards something the camera sees. False if it was already straight ahead."""
    half = ctx.settings.camera_fov_deg / 2
    off = math.degrees(math.atan(found["x"] * math.tan(math.radians(half))))
    if abs(off) <= tolerance_deg:
        return False
    ctx.turn_by(off)
    return True


@robot_function(
    "Drive up to something the camera can see and stop in front of it.",
    category="vision", moves=True, needs=("camera_jpeg", "distance_cm"), max_seconds=120,
    spoken={"ro": "merg până la ceva ce văd", "en": "drive up to something I see"},
    phrases={"vino la mine": {"target": "person"}, "vino aici": {"target": "person"},
             "come to me": {"target": "person"}, "come here": {"target": "person"}})
def approach(ctx: Context, target: Target):
    misses = 0
    while True:
        found = ctx.detect(target)
        if found is None:
            misses += 1
            if misses == 2:  # one bad frame is not a loss
                ctx.say(ctx.text("lost", target=target))
                return f"{target} lost"
            continue
        misses = 0
        face(ctx, found)
        if ctx.drive_distance(0.5, 0.5) == "obstacle":
            # Close to something while facing the target: that is the target.
            ctx.say(ctx.text("arrived", target=target))
            return f"next to {target}"


@robot_function(
    "Follow a person or an object that moves, keeping a distance.",
    category="vision", moves=True, needs=("camera_jpeg", "distance_cm"), max_seconds=310,
    spoken={"ro": "urmăresc pe cineva", "en": "follow somebody"},
    phrases={"urmărește-mă": {"target": "person"}, "vino după mine": {"target": "person"},
             "follow me": {"target": "person"}})
def follow(ctx: Context, target: Target = "person", seconds: Annotated[float, Num(5, 300)] = 60):
    end, misses = time.monotonic() + seconds, 0
    while time.monotonic() < end:
        found = ctx.detect(target)
        if found is None:
            misses += 1
            if misses == 5:
                ctx.say(ctx.text("lost", target=target))
                return f"{target} lost"
            ctx.sleep(0.2)
            continue
        misses = 0
        face(ctx, found)
        ctx.drive_distance(0.4, 0.6)  # an obstacle here is usually the target: wait for it to move


@robot_function(
    "Take a photo and save it.",
    category="vision", needs=("camera_jpeg",), max_seconds=20,
    spoken={"ro": "fac poze", "en": "take photos"},
    phrases={"fă o poză": {}, "take a photo": {}, "take a picture": {}})
def take_photo(ctx: Context, camera: Camera = "front"):
    path = ctx.save_photo(camera)
    ctx.say(ctx.text("photo_saved"))
    return path
