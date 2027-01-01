"""Picking up objects that carry a QR code.

Switched off on the real robot: it has no gripper, so the GRIPPER methods do not exist there.
From the height of its camera it also could not see a code on the floor from `grab_cm`."""

from __future__ import annotations

from typing import Annotated

from ..db import normalize
from ..registry import Text, robot_function
from ..robot.context import Blocked, Context, Failed
from .vision import face, full_circle

GRIPPER = ("gripper_move", "gripper_state", "gripper_stop")
AIM_DEG = 4


@robot_function(
    "Pick up an object that has a QR code on it. Finds the code, drives up to it and lifts the object, all by itself.",
    category="gripper", moves=True, needs=("camera_jpeg", "distance_cm", "turn_clearance_cm", *GRIPPER), max_seconds=240,
    spoken={"ro": "ridic obiecte cu cod QR", "en": "pick up objects with a QR code"},
    phrases={"ridică obiectul": {}, "ia obiectul": {}, "ridică-l": {}, "pick up the object": {}, "pick it up": {}})
def pick_up(ctx: Context, target: Annotated[str, Text(
        "Name of the object as listed in the situation. Leave it out to take the nearest one.", 60)] = ""):
    if ctx.hw.gripper_state() == "holding":
        raise Failed(ctx.text("already_holding"))
    found = _search(ctx, target)
    if found is None:
        raise Failed(ctx.text("code_not_found", name=target or ctx.text("the_object")))
    code, name = found["code"], found["name"] or ctx.text("the_object")
    if not _drive_up(ctx, found):
        raise Failed(ctx.text("code_not_found", name=name))
    if ctx.grip("grab") != "holding":
        raise Failed(ctx.text("pick_failed", name=name))
    ctx.say(ctx.text("picked_up", name=name))
    return f"holding {code}"


def _search(ctx: Context, target: str) -> dict | None:
    for _ in full_circle(ctx):
        for found in ctx.see_codes():
            if not target or normalize(target) in (normalize(found["name"] or ""), normalize(found["code"])):
                return found
    return None


def _drive_up(ctx: Context, found: dict) -> bool:
    """Until the gripper can reach the code. Measures again after every short step. False if the code is lost."""
    code, near, misses = found["code"], ctx.settings.stop_cm / 100, 0
    while True:
        left = found["meters"] - ctx.settings.grab_cm / 100
        if not face(ctx, found, AIM_DEG):
            if left <= 0.02:
                return True
            if found["meters"] > near + 0.15:
                outcome = ctx.drive_distance(min(0.5, found["meters"] - near), 0.5)
                # The object itself is not that near yet, so something else is in between.
                if outcome == "obstacle" and found["meters"] > near + 0.65:
                    raise Blocked(ctx.text("obstacle"))
            elif ctx.creep(left) == "obstacle":
                return True  # it touches the object: as near as it gets
        ctx.sleep(0.3)
        while (again := next((c for c in ctx.see_codes() if c["code"] == code), None)) is None:
            misses += 1
            if misses == 5:
                return False
            ctx.sleep(0.2)
        found, misses = again, 0


@robot_function(
    "Put down the object the robot is holding.",
    category="gripper", needs=GRIPPER, max_seconds=30,
    spoken={"ro": "las jos ce țin", "en": "put down what I hold"},
    phrases={"lasă obiectul": {}, "lasă-l jos": {}, "pune-l jos": {}, "lasă jos": {}, "put it down": {}})
def put_down(ctx: Context):
    if ctx.hw.gripper_state() != "holding":
        raise Failed(ctx.text("holding_nothing"))
    if ctx.grip("release") == "holding":
        raise RuntimeError("the gripper opened but still holds the object")
    ctx.say(ctx.text("put_down"))
