"""Runs lists of actions, one after another, in the background."""

from __future__ import annotations

import logging
import queue
import threading
import time
import uuid
from collections import deque
from typing import Callable

from ..config import Settings
from ..registry import ArgumentError, all_functions
from ..texts import text
from .context import Blocked, BrainError, Cancelled, Context, Failed, Motors, TimedOut, cancel_navigation
from .hardware import Hardware, missing_methods

log = logging.getLogger("sixbot.robot")


class EventLog:
    """The last events, numbered, so the Mac can catch up after a dropped connection."""

    def __init__(self, size: int = 1000):
        self.boot = uuid.uuid4().hex  # numbers start again after a restart; this tells them apart
        self._events: deque[dict] = deque(maxlen=size)
        self._next = 1
        self._lock = threading.Lock()

    def emit(self, kind: str, **data) -> None:
        with self._lock:
            self._events.append({"seq": self._next, "at": time.time(), "kind": kind, "data": data})
            self._next += 1

    def since(self, seq: int) -> list[dict]:
        with self._lock:
            return [event for event in self._events if event["seq"] > seq]


class Voice:
    """Speaks in its own thread: a long sentence never delays the wheels."""

    def __init__(self, speak: Callable[[str], None], emit: Callable[..., None]):
        self._speak, self._emit = speak, emit
        self._queue: queue.Queue[str] = queue.Queue()
        threading.Thread(target=self._run, name="voice", daemon=True).start()

    def say(self, sentence: str) -> None:
        if sentence and sentence.strip():
            self._emit("say", text=sentence)
            self._queue.put(sentence.strip())

    def clear(self) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                return

    def _run(self) -> None:
        while True:
            sentence = self._queue.get()
            try:
                self._speak(sentence)
            except Exception:
                log.exception("could not speak")


class Executor:
    def __init__(self, hardware: Hardware, settings: Settings, brain, speak: Callable[[str], None]):
        self.hardware, self.settings, self.brain = hardware, settings, brain
        self.events = EventLog()
        self.voice = Voice(speak, self.events.emit)
        self.motors = Motors(hardware, settings.motor_timeout_s, on_timeout=self._went_silent)
        self.functions = {n: f for n, f in all_functions().items() if f.runs_on == "robot"}
        self._lock = threading.Lock()
        self._run: _Run | None = None

    def missing(self) -> dict[str, list[str]]:
        """Function name -> hardware methods that are still to be written."""
        return {name: missing_methods(self.hardware, f.needs) for name, f in self.functions.items()}

    @property
    def busy(self) -> bool:
        run = self._run
        return run is not None and run.thread.is_alive()

    def start(self, actions: list[dict], say: str = "") -> None:
        """Replace whatever is running. Returns at once. With no actions it only speaks."""
        with self._lock:
            if actions:
                self._stop()
            self.voice.say(say)
            if actions:
                self._run = _Run(self, actions)
                self._run.thread.start()

    def stop(self) -> None:
        """Halt now and drop the rest. Safe from any thread, at any time."""
        # The wheels first, without waiting for the lock that start() may be holding.
        self.motors.stop()
        with self._lock:
            self._stop()
        # Last and outside the lock: if Nav2 is slow to answer, the wheels and the next command do not wait for it.
        cancel_navigation(self.hardware, self.voice.say, self.events.emit,
                          text("navigation_not_stopped", self.settings.language))

    def _stop(self) -> None:
        run, self._run = self._run, None
        if run:
            run.cancel()
        self.motors.stop()
        self.voice.clear()

    def _went_silent(self) -> None:
        log.error("motors stopped: the running function sent no command in time")
        self.events.emit("watchdog")

    def close(self) -> None:
        self.stop()
        self.motors.close()
        self.hardware.close()


class _Run:
    """One list of actions. After cancel() it cannot drive or speak any more."""

    def __init__(self, executor: Executor, actions: list[dict]):
        self.executor, self.actions = executor, actions
        self._cancelled = False
        self._context: Context | None = None
        self._lock = threading.Lock()
        self.thread = threading.Thread(target=self._work, name="actions", daemon=True)

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            if self._context:
                self._context.cancel()

    def _begin(self, max_seconds: float) -> Context | None:
        ex = self.executor
        with self._lock:
            if self._cancelled:
                return None
            self._context = Context(
                hardware=ex.hardware, motors=ex.motors, settings=ex.settings, brain=ex.brain,
                speak=ex.voice.say, emit=ex.events.emit, max_seconds=max_seconds)
            ex.motors.take(self._context)
            return self._context

    def _work(self) -> None:
        keep_going = True
        for action in self.actions:
            if keep_going:
                keep_going = self._one(action)
            else:
                self._finish(action, "cancelled")

    def _finish(self, action: dict, status: str, result: str | None = None, error: str | None = None) -> None:
        self.executor.events.emit("action_finished", id=action.get("id"), name=action.get("name"),
                                  status=status, result=result, error=error)

    def _one(self, action: dict) -> bool:
        """Runs one action. Returns False if the ones after it must not run.

        That includes a refused action: "turn <nonsense>, then go forward" must
        not become just "go forward".
        """
        ex, name = self.executor, str(action.get("name"))
        function = ex.functions.get(name)
        if function is None:
            self._finish(action, "rejected", error="unknown function")
            return False
        missing = missing_methods(ex.hardware, function.needs)
        if missing:
            self._finish(action, "rejected", error="hardware methods not written yet: " + ", ".join(missing))
            return False
        try:
            args = function.clean_args(action.get("args"))
        except ArgumentError as error:
            self._finish(action, "rejected", error=str(error))
            return False

        context = self._begin(function.max_seconds)
        if context is None:
            self._finish(action, "cancelled")
            return False
        ex.events.emit("action_started", id=action.get("id"), name=name, args=args)
        language = ex.settings.language
        try:
            result = function.handler(context, **args)
            context.check()
            self._finish(action, "done", result=None if result is None else str(result))
            return name != "stop"
        except Cancelled:
            self._finish(action, "cancelled")
        except TimedOut:
            self._finish(action, "timeout", error=f"longer than {function.max_seconds:g} s")
        except Blocked as reason:
            self._say(context, str(reason))
            self._finish(action, "blocked", error=str(reason))
        except Failed as reason:
            self._say(context, str(reason))
            self._finish(action, "failed", error=str(reason))
        except BrainError as error:
            self._say(context, text(error.key, language))
            self._finish(action, "failed", error=str(error))
        except Exception as error:
            log.exception("%s failed", name)
            self._say(context, text("action_failed", language, name=name))
            self._finish(action, "failed", error=f"{type(error).__name__}: {error}")
        finally:
            ex.motors.release(context)
            context.cancel()  # a thread the function left behind can do nothing more
        return False

    @staticmethod
    def _say(context: Context, sentence: str) -> None:
        try:
            context.say(sentence)
        except (Cancelled, TimedOut):
            pass
