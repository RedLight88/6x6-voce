"""What a robot function gets as `ctx`: safe driving, sensors, voice and video.

Every safety rule is in this file and in executor.py. A robot function cannot
reach the motors any other way.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from typing import Callable

from ..config import Settings
from ..texts import label_name, text
from .hardware import CAMERAS, Hardware, has_method, snapshot

log = logging.getLogger("sixbot.robot")
TICK = 0.02


class Cancelled(Exception):
    """Somebody said stop, or a newer command took over."""


class TimedOut(Exception):
    """The function ran longer than its max_seconds."""


class Failed(Exception):
    """The function could not do its job. The robot says the message, and drops what comes after."""


class BrainError(Exception):
    """The Mac did not answer a question about a picture. `key` names the sentence to say."""

    def __init__(self, message: str, key: str = "vision_down"):
        super().__init__(message)
        self.key = key


class Blocked(Exception):
    """Driving is not possible: obstacle, E-STOP, no sensor reading."""


class Motors:
    """The only owner of `set_motors` and `gripper_move`.

    A run may drive only while its token is the current one. `stop` replaces the
    token under the same lock, so a late command from an old run cannot restart
    the wheels. A separate thread stops them if the running function goes silent.
    """

    def __init__(self, hardware: Hardware, timeout_s: float, on_timeout: Callable[[], None]):
        self._hardware, self._timeout, self._on_timeout = hardware, timeout_s, on_timeout
        self._enabled = has_method(hardware, "set_motors")
        self._gripper = has_method(hardware, "gripper_stop")
        self._lock = threading.Lock()
        self._token: object | None = None
        self._moving, self._last = False, 0.0
        self._closed = threading.Event()
        threading.Thread(target=self._watch, name="motor-watchdog", daemon=True).start()

    def take(self, token: object) -> None:
        with self._lock:
            self._token = token
            self._halt()
            if self._gripper:
                try:
                    self._hardware.gripper_stop()
                except Exception:
                    log.exception("the gripper did not take the stop command")

    def stop(self) -> None:
        self.take(None)

    def halt(self, token: object) -> None:
        with self._lock:
            if token is self._token:
                self._halt()

    def drive(self, token: object, left: float, right: float) -> None:
        with self._lock:
            if token is not self._token:
                raise Cancelled
            self._last, self._moving = time.monotonic(), True
            self._hardware.set_motors(max(-1.0, min(1.0, left)), max(-1.0, min(1.0, right)))
            self._moving = bool(left or right)

    def grip(self, token: object, action: str) -> None:
        with self._lock:
            if token is not self._token:
                raise Cancelled
            self._hardware.gripper_move(action)

    def release(self, token: object) -> None:
        """The run is over: everything it moved stands still, and it cannot move anything again."""
        with self._lock:
            current = token is self._token
        if current:
            self.stop()

    def _halt(self) -> None:
        """Never raises. If the hardware refuses, the watchdog keeps trying."""
        if not self._enabled:
            return
        try:
            self._hardware.set_motors(0.0, 0.0)
            self._moving = False
        except Exception:
            log.exception("the motors did not take the stop command")
            self._last, self._moving = time.monotonic(), True

    def _watch(self) -> None:
        while not self._closed.wait(min(0.05, self._timeout / 4)):
            with self._lock:
                late = self._moving and time.monotonic() - self._last > self._timeout
                if late:
                    self._halt()
            if late:
                self._on_timeout()

    def close(self) -> None:
        self._closed.set()
        self.stop()


def cancel_navigation(hardware: Hardware, speak: Callable[[str], None], emit: Callable[..., None], warning: str) -> None:
    """Never raises: a stop must go on. But nobody may think the robot stands still while Nav2 still has a goal."""
    if not has_method(hardware, "cancel_navigation"):
        return
    try:
        hardware.cancel_navigation()
    except Exception as error:
        log.exception("the navigation did not take the stop command")
        emit("navigation_not_stopped", error=f"{type(error).__name__}: {error}")
        speak(warning)


class Sensors:
    """The hardware without what moves, so a function cannot go around the safety checks."""

    MOVING = {"set_motors": "ctx.drive_for / ctx.drive_distance / ctx.turn_by", "gripper_move": "ctx.grip"}

    def __init__(self, hardware: Hardware):
        self._hardware = hardware

    def __getattr__(self, name: str):
        if name in self.MOVING:
            raise AttributeError(f"use {self.MOVING[name]}, not {name}")
        return getattr(self._hardware, name)


class Context:
    def __init__(self, *, hardware: Hardware, motors: Motors, settings: Settings, brain,
                 speak: Callable[[str], None], emit: Callable[..., None], max_seconds: float):
        self.hw = Sensors(hardware)
        self.settings = settings
        self._hardware, self._motors, self._brain = hardware, motors, brain
        self._speak, self._emit = speak, emit
        self._cancelled = threading.Event()
        self._deadline = time.monotonic() + max_seconds

    # ------------------------------------------------------------ control

    def cancel(self) -> None:
        self._cancelled.set()

    def check(self) -> None:
        """Raises if this run must end. Call it in any loop of your own."""
        if self._cancelled.is_set():
            raise Cancelled
        if time.monotonic() > self._deadline:
            raise TimedOut

    def sleep(self, seconds: float) -> None:
        """Use this and never time.sleep(): it wakes up at once on "stop"."""
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            self.check()
            self._cancelled.wait(min(left, 0.1))
        self.check()

    # ------------------------------------------------------------ driving

    def drive_for(self, left: float, right: float, seconds: float,
                  until: Callable[[], bool] | None = None, *, _stop_cm: float | None = None) -> str:
        """Drive for some time. Returns "done", or "obstacle" if something came too close.

        left and right are -1..1 of the allowed speed: max_speed_mps, or turn_speed of it on the spot.
        `until` is asked 50 times a second and ends the drive when it returns True.
        """
        share = self.settings.turn_speed if left * right < 0 else 1.0
        left, right = (max(-1.0, min(1.0, side)) * share for side in (left, right))
        end = time.monotonic() + seconds
        try:
            while time.monotonic() < end and not (until and until()):
                self.check()
                reason = self._hardware.motion_block()
                if reason:
                    raise Blocked(self.text("motion_blocked", reason=reason))
                if not self._way_is_clear(left, right, _stop_cm or self.settings.stop_cm):
                    self._emit("obstacle", state={"left": left, "right": right})
                    return "obstacle"
                self._motors.drive(self, left, right)
                time.sleep(TICK)
            return "done"
        finally:
            self.halt()

    def halt(self) -> None:
        """Wheels to zero, without ending the run."""
        self._motors.halt(self)

    def cancel_navigation(self) -> None:
        cancel_navigation(self._hardware, self._speak, self._emit, self.text("navigation_not_stopped"))

    def _way_is_clear(self, left: float, right: float, stop_cm: float) -> bool:
        if left == right == 0:
            return True
        if left + right == 0 or left * right < 0:
            return self._room_to_turn()
        distance = self._hardware.distance_cm("forward" if left + right > 0 else "backward")
        if distance is None:
            if self.settings.allow_blind_driving:
                return True
            raise Blocked(self.text("no_distance"))
        return distance > stop_cm

    def _room_to_turn(self) -> bool:
        """The corners swing out while turning on the spot, so no turn without knowing how much room there is."""
        if not has_method(self._hardware, "turn_clearance_cm"):
            raise Blocked(self.text("cannot_turn"))
        clearance = self._hardware.turn_clearance_cm()
        if clearance is None:
            if self.settings.allow_blind_driving:
                return True
            raise Blocked(self.text("no_distance"))
        return clearance > self.settings.turn_radius_cm

    def drive_distance(self, meters: float, speed: float = 1.0, *, _stop_cm: float | None = None) -> str:
        """Straight on for a distance (negative = backward), at a share of the allowed speed. Same results as drive_for."""
        sign = 1 if meters > 0 else -1
        start = self._reading("odometry_m", "no_odometry")
        expected = abs(meters) / (self.settings.max_speed_mps * speed)
        if start is None:
            return self.drive_for(sign * speed, sign * speed, expected, _stop_cm=_stop_cm)

        def arrived() -> bool:
            now = self._reading("odometry_m", "no_odometry")
            return sum(abs(a - b) for a, b in zip(now, start)) / 2 >= abs(meters)

        # Three times the expected time: enough on carpet, still an end if the wheels slip.
        return self.drive_for(sign * speed, sign * speed, expected * 3 + 1, until=arrived, _stop_cm=_stop_cm)

    def creep(self, meters: float) -> str:
        """The last steps towards something that will be picked up: slow, at most 15 cm, and
        allowed nearer than the normal stopping distance."""
        return self.drive_distance(min(meters, 0.15), self.settings.creep_speed, _stop_cm=self.settings.creep_stop_cm)

    def turn_by(self, degrees: float) -> str:
        """Turn on the spot, positive to the right. Raises Blocked if there is no room."""
        sign = 1 if degrees > 0 else -1
        expected = abs(degrees) / 90 * self.settings.seconds_per_turn_90
        last = self._reading("heading_deg", "no_heading")
        if last is None:
            return self._turn(sign, expected)
        turned = 0.0

        def arrived() -> bool:
            nonlocal last, turned
            now = self._reading("heading_deg", "no_heading")
            turned += (now - last + 180) % 360 - 180
            last = now
            return turned * sign >= abs(degrees)

        return self._turn(sign, expected * 3 + 1, arrived)

    def _turn(self, sign: int, seconds: float, until: Callable[[], bool] | None = None) -> str:
        if self.drive_for(sign, -sign, seconds, until) == "obstacle":
            raise Blocked(self.text("no_room_to_turn"))
        return "done"

    def grip(self, action: str, seconds: float = 20) -> str:
        """"grab" or "release", until the movement ends. Returns "holding" or "empty"."""
        self._motors.grip(self, action)
        end = time.monotonic() + seconds
        while (state := self._hardware.gripper_state()) == "moving":
            if time.monotonic() > end:
                raise RuntimeError(f"the gripper is still moving after {seconds:g} s")
            self.sleep(0.05)
        return state

    def _reading(self, method: str, problem: str):
        """An optional sensor. None only if it is not written: one that gives no reading stops the robot."""
        if not has_method(self._hardware, method):
            return None
        value = getattr(self._hardware, method)()
        if value is None:
            raise Blocked(self.text(problem))
        return value

    def snapshot(self) -> dict:
        """All sensor readings, the way the LLM sees them."""
        return snapshot(self._hardware)

    # ----------------------------------------------------- voice and video

    def text(self, key: str, **values) -> str:
        return text(key, self.settings.language, **values)

    def names(self, labels) -> str:
        """Labels as a spoken list, each one once."""
        return ", ".join(label_name(label, self.settings.language) for label in dict.fromkeys(labels))

    def say(self, sentence: str) -> None:
        self.check()
        self._speak(sentence)

    def _frame(self, camera: str) -> bytes:
        if camera not in CAMERAS:
            raise Failed(self.text("no_rear_camera"))
        return self._hardware.camera_jpeg(camera)

    def see(self, camera: str = "front") -> list[dict]:
        """What video recognition finds in the current frame, the surest first.

        Each is {"label", "confidence", "x"}, with x from -1 (left edge) to 1 (right edge).
        """
        objects = self._brain.see(self._frame(camera), camera)
        self.check()
        return objects

    def detect(self, target: str, camera: str = "front") -> dict | None:
        """The surest object with that label, or None if it is not in the frame."""
        wanted = " ".join(target.lower().split())
        return next((found for found in self.see(camera) if found["label"] == wanted), None)

    def see_codes(self, camera: str = "front") -> list[dict]:
        """QR codes in the current frame, the nearest first.

        Each is {"code", "name", "x", "meters"}; name is None if nobody has named that code.
        """
        found = self._brain.read_codes(self._frame(camera), camera)
        self.check()
        width_at_1m = 2 * math.tan(math.radians(self.settings.camera_fov_deg / 2))
        codes = [{"code": c["code"], "name": c["name"], "x": c["x"],
                  "meters": self.settings.qr_size_cm / 100 / (c["size"] * width_at_1m)} for c in found]
        return sorted(codes, key=lambda c: c["meters"])

    def save_photo(self, camera: str = "front") -> str:
        path = self._brain.save_photo(self._frame(camera), camera)
        self.check()
        return path
