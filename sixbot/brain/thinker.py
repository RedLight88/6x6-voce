"""From a sentence to an answer and a list of actions."""

from __future__ import annotations

import logging
import re
import threading
import time
from collections import deque
from dataclasses import dataclass

from ..config import Settings
from ..db import Database, new_id, normalize
from ..registry import ArgumentError, NotAvailable, all_functions
from ..texts import text
from .llm import LLM, LLMError, conversation
from .robot_link import RobotLink

log = logging.getLogger("sixbot.brain")

STOP_WORDS = {"stop", "stai", "opreste", "halt", "freeze"}


def is_stop(sentence: str) -> bool:
    """A short sentence with a stop word in it. Stopping too often is the safe mistake."""
    words = normalize(sentence).split()
    return 0 < len(words) <= 4 and not STOP_WORDS.isdisjoint(words)


# After normalize(). "ia" is not here: "ia-o la stânga" is a turn. Nor are "ridică-te", "ridică viteza", "adu-ți aminte".
FETCH = re.compile(r"\b(adu|aduci|aduceti|aduca|ridica|ridici|ridicati|bring|fetch|lift|pick (\w+ ){0,3}up)\b"
                   r"(?! (te|ti|va|viteza|volumul)\b)")


def is_fetch(sentence: str) -> bool:
    """Asks to lift or bring something."""
    return FETCH.search(normalize(sentence)) is not None


# Hardware method that is still missing -> the sentence that says why a function is off.
WHY_OFF = {"gripper_move": "no_gripper", "turn_clearance_cm": "cannot_turn"}


@dataclass
class BrainContext:
    """What functions with runs_on="brain" get as `ctx`."""

    db: Database
    language: str

    def text(self, key: str, **values) -> str:
        return text(key, self.language, **values)


class Thinker:
    def __init__(self, settings: Settings, db: Database, robot: RobotLink, llm: LLM):
        self._language, self._db, self._robot, self._llm = settings.language, db, robot, llm
        self._functions = all_functions()
        self._labels = settings.vision_labels.strip()
        self._max_age = settings.max_command_age_s
        self._history: deque[list[dict]] = deque(maxlen=settings.history_turns)
        self._one_at_a_time = threading.Lock()
        self._stops = 0  # counts stops, to notice one that came while the LLM was thinking

    def _text(self, key: str, **values) -> str:
        return text(key, self._language, **values)

    def stop(self) -> bool:
        self._stops += 1
        return self._robot.stop()

    def handle(self, heard: str, source: str = "text", stt_ms: int | None = None) -> dict:
        started, heard = time.perf_counter(), heard.strip()
        if is_stop(heard):  # never waits for a sentence that is still being worked on
            say = self._text("stopped" if self.stop() else "robot_down")
            return self._record(heard, source, stt_ms, started, say, "stop", [], {})
        with self._one_at_a_time:
            stops = self._stops
            say, via, calls, state = self._decide(heard)
            say, actions = self._check(say, calls)
            if not say:
                say = self._text("ok" if actions else "no_answer")
            say = self._drop_if_late(say, actions, time.perf_counter() - started + (stt_ms or 0) / 1000)
            for_robot = [a for a in actions if a["status"] == "queued"]
            if stops != self._stops:
                for action in for_robot:
                    action["status"] = "cancelled"
                for_robot = []
            reply = self._record(heard, source, stt_ms, started, say, via, actions, state)

            sent = self._robot.send(say, [{k: a[k] for k in ("id", "name", "args")} for a in for_robot])
            if stops != self._stops:
                self._robot.stop()  # the stop overtook the actions we were sending
            if for_robot and not sent:
                for action in for_robot:
                    self._db.finish_action(action["id"], "failed", time.time(), error="robot not reachable")
                reply["say"] = self._text("robot_down")
            return reply

    def _drop_if_late(self, say: str, actions: list[dict], age_s: float) -> str:
        """Nobody expects the robot to start long after they spoke. Drops the first move and everything after it.

        Measured with the Mac's clock only, from the moment the sentence arrived, so the two clocks need not agree.
        """
        late = False
        for action in actions if age_s > self._max_age else ():
            if action["status"] != "queued":
                continue
            if late:
                action["status"] = "cancelled"
            elif self._functions[action["name"]].moves:
                late = True
                action.update(status="rejected", error=f"the command was {age_s:.1f} s old")
        if late:
            log.warning("dropped a command that was %.1f s old", age_s)
        return self._text("too_late") if late else say

    # ----------------------------------------------------------- deciding

    def _decide(self, heard: str) -> tuple[str, str, list[dict], dict]:
        """Returns (say, via, calls, sensor state)."""
        if not normalize(heard):
            return self._text("not_heard"), "empty", [], {}
        if is_fetch(heard) and self._why_off("pick_up") == "no_gripper":
            return self._text("no_gripper"), "fixed", [], {}  # a small model drives to the object instead of saying so
        phrase = self._db.find_phrase(heard)
        if phrase:
            return "", "phrase", [{"name": phrase["function"], "args": phrase["args"]}], {}

        state = self._robot.state()
        usable = {f["name"] for f in self._db.functions(usable_only=True)}
        # Turning stays in the model's list while it is only switched off for lack of turn_clearance_cm, and _check
        # refuses it. Without a turn in its list, gemma4:e4b drove forward when asked to turn right.
        offered = usable | {f["name"] for f in self._db.functions() if f["enabled"] and f["missing"] == ["turn_clearance_cm"]}
        tools = [f.tool() for name, f in self._functions.items() if name in offered]
        try:
            message = self._llm.chat(conversation(self._history, self._situation(state, usable), heard,
                                                  gripper="pick_up" in usable), tools)
        except LLMError as error:
            log.error("%s", error)
            return self._text("llm_down"), "error", [], state

        calls = message.get("tool_calls") or []
        said = (message.get("content") or "").strip()
        exchange = [{"role": "user", "content": heard}, message]
        if calls:  # close the exchange, or the model takes the next question for a part of this one
            exchange += [{"role": "tool", "tool_name": c["function"]["name"], "content": "started"} for c in calls]
            exchange.append({"role": "assistant", "content": said or self._text("ok")})
        if said or calls:
            self._history.append(exchange)
        return (said, "llm",
                [{"name": c["function"]["name"], "args": c["function"].get("arguments")} for c in calls], state)

    def _why_off(self, name: str) -> str | None:
        """The sentence for a function that waits for hardware, if there is a better one than "I can't do that"."""
        missing = next((f["missing"] for f in self._db.functions() if f["name"] == name), [])
        return next((key for method, key in WHY_OFF.items() if method in missing), None)

    def _situation(self, state: dict, usable: set[str]) -> str:
        lines = ["Sensors now: " + (", ".join(f"{k}={v}" for k, v in state.items()) or "robot not reachable")]
        if self._labels:
            lines.append(f"The camera can recognise only: {self._labels}. Use exactly these words as a target.")
        objects = self._db.objects() if "pick_up" in usable else []
        if objects:
            lines.append("Objects with a QR code, for pick_up: " + ", ".join(o["name"] for o in objects)
                         + ". Use exactly one of these names as a target")
        seen = self._db.recent_detections()
        if seen:
            lines.append("Seen in the last 30 seconds: " + ", ".join(d["label"] for d in seen))
        done = [f"{a['function']} {a['status']}" + (f" ({(a['result'] or a['error'])[:120]})"
                                                    if a["result"] or a["error"] else "")
                for a in self._db.recent_actions(3)]
        if done:
            lines.append("Your last actions, newest first: " + "; ".join(done))
        return ". ".join(lines)

    # ----------------------------------------------------------- checking

    def _check(self, say: str, calls: list[dict]) -> tuple[str, list[dict]]:
        """Validates the calls and answers the ones that need only the database.

        After a call that is refused, the rest is dropped: half a route is worse than none.
        """
        usable = {f["name"] for f in self._db.functions(usable_only=True)}
        actions, refused = [], False
        for call in calls:
            name = str(call["name"])
            args = call["args"] if isinstance(call["args"], dict) else {}
            action = {"id": new_id(), "name": name, "args": args, "status": "queued"}
            actions.append(action)
            if refused:
                action["status"] = "cancelled"
                continue
            function = self._functions.get(name)
            try:
                if function is None or name not in usable:
                    raise ArgumentError("unknown function" if function is None else "switched off or not available")
                action["args"] = function.clean_args(call["args"])
            except ArgumentError as error:
                action.update(status="rejected", error=str(error))
                key = error.key if isinstance(error, NotAvailable) else self._why_off(name)
                say = self._text(key) if key else self._text("bad_action", name=name)
                refused = True
                continue
            if function.runs_on == "brain":
                action["result"] = function.handler(BrainContext(self._db, self._language), **action["args"])
                action["status"] = "done"
                say = f"{say} {action['result']}".strip()
        return say, actions

    def _record(self, heard, source, stt_ms, started, say, via, actions, state) -> dict:
        command_id, ms = new_id(), int((time.perf_counter() - started) * 1000)
        self._db.add_command(command_id=command_id, source=source, heard=heard, say=say, via=via, ms=ms,
                             stt_ms=stt_ms, state=state, actions=actions)
        return {"id": command_id, "heard": heard, "say": say, "via": via, "ms": ms,
                "actions": [{k: a[k] for k in ("name", "args", "status")} for a in actions]}
