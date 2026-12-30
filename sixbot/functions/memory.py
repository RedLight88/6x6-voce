"""Answers from the database. These run on the Mac and return the sentence to say.

Their `ctx` is a `BrainContext`: ctx.db, ctx.language, ctx.text(...).
"""

from __future__ import annotations

import time
from typing import Annotated

from ..registry import Text, robot_function


@robot_function(
    "Tell when the robot last saw something. Use it for 'where is / have you seen' questions about the past.",
    category="memory", runs_on="brain",
    spoken={"ro": "îmi amintesc ce am văzut", "en": "remember what I have seen"})
def last_seen(ctx, target: Annotated[str, Text("Short noun, in English: person, red ball.", 60)]):
    sighting = ctx.db.last_seen(target)
    if sighting is None:
        return ctx.text("never_seen", target=target)
    seconds = time.time() - sighting["at"]
    unit, size = next((u, s) for u, s in (("hours", 3600), ("minutes", 60), ("seconds", 1)) if seconds >= s or s == 1)
    return ctx.text("last_seen", target=target, ago=ctx.text(unit, n=max(1, round(seconds / size))))


@robot_function(
    "List what the robot can do. Use it when the user asks what it can do or for help.",
    category="memory", runs_on="brain",
    spoken={"ro": "spun ce pot face", "en": "tell you what I can do"},
    phrases={"ce poți să faci": {}, "ce poți face": {}, "ce știi să faci": {}, "ajutor": {},
             "what can you do": {}, "help": {}})
def list_abilities(ctx):
    things = [f["spoken"][ctx.language] for f in ctx.db.functions(usable_only=True)
              if f["name"] != "list_abilities"]
    return ctx.text("i_can", things=", ".join(things)) if things else ctx.text("i_can_nothing")
