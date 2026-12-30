"""A simulated robot in a square room, for working without the hardware.

The camera returns a real JPEG file that also lists, in a comment block, what
stands in front of it. The "sim" vision backend on the Mac reads that comment,
so a search runs through the same servers and messages as on the real robot.
"""

from __future__ import annotations

import base64
import json
import math
import threading
import time

from .hardware import Hardware

GREY_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDACgcHiMeGSgjISMtKygwPGRBPDc3PHtYXUlkkYCZlo+AjIqgtObDoKrarYqMyP/L2u71////"
    "m8H////6/+b9//j/wAALCAAIAAgBAREA/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9"
    "AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZn"
    "aGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP0"
    "9fb3+Pn6/9oACAEBAAA/ACv/2Q==")
SIM_MARK = b"sixbot-sim:"


class SimHardware(Hardware):
    def __init__(self, room_m: float = 6.0, speed_mps: float = 0.6, turn_dps: float = 90,
                 objects: dict[str, tuple[float, float]] | None = None, fov_deg: float = 66):
        """`objects` are at (x, y) metres from the middle; the robot starts there, facing +y."""
        self.half = room_m / 2
        self.speed_mps, self.turn_dps, self.fov = speed_mps, turn_dps, fov_deg
        self.objects = dict(objects if objects is not None else {"person": (-1.8, -1.2), "chair": (2.0, 1.0)})
        self.x = self.y = self.heading = 0.0
        self.left_m = self.right_m = 0.0
        self.left = self.right = 0.0
        self.lights = False
        self.block: str | None = None
        self.broken_distance = False
        self._lock = threading.Lock()
        self._last = time.monotonic()

    def _advance(self) -> None:
        now = time.monotonic()
        dt, self._last = now - self._last, now
        forward = (self.left + self.right) / 2 * self.speed_mps * dt
        self.heading = (self.heading + (self.left - self.right) / 2 * self.turn_dps * dt) % 360
        angle = math.radians(self.heading)
        self.x = max(-self.half, min(self.half, self.x + forward * math.sin(angle)))
        self.y = max(-self.half, min(self.half, self.y + forward * math.cos(angle)))
        self.left_m += self.left * self.speed_mps * dt
        self.right_m += self.right * self.speed_mps * dt

    def set_motors(self, left, right):
        with self._lock:
            self._advance()
            self.left, self.right = (0.0, 0.0) if self.block else (left, right)

    def motion_block(self):
        return self.block

    def distance_cm(self, direction):
        with self._lock:
            self._advance()
            if self.broken_distance:
                return None
            bearing = self.heading + (180 if direction == "backward" else 0)
            sin, cos = math.sin(math.radians(bearing)), math.cos(math.radians(bearing))
            nearest = min((self.half - math.copysign(1, d) * p) / abs(d)
                          for p, d in ((self.x, sin), (self.y, cos)) if abs(d) > 1e-6)
            for ox, oy in self.objects.values():
                along = (ox - self.x) * sin + (oy - self.y) * cos
                aside = abs((ox - self.x) * cos - (oy - self.y) * sin)
                if along > 0 and aside < 0.3:
                    nearest = min(nearest, along)
            return max(0.0, nearest * 100)

    def heading_deg(self):
        with self._lock:
            self._advance()
            return self.heading

    def odometry_m(self):
        with self._lock:
            self._advance()
            return self.left_m, self.right_m

    def battery(self):
        return {"volts": 12.9, "amps": 0.8 + 6 * (abs(self.left) + abs(self.right)) / 2}

    def camera_jpeg(self, camera):
        with self._lock:
            self._advance()
            facing = self.heading + (180 if camera == "rear" else 0)
            seen = []
            for label, (ox, oy) in self.objects.items():
                bearing = math.degrees(math.atan2(ox - self.x, oy - self.y))
                off = (bearing - facing + 180) % 360 - 180
                if abs(off) < self.fov / 2:
                    seen.append({"label": label, "x": round(off / (self.fov / 2), 2)})
        comment = SIM_MARK + json.dumps(seen).encode()
        return GREY_JPEG[:2] + b"\xff\xfe" + (len(comment) + 2).to_bytes(2, "big") + comment + GREY_JPEG[2:]

    def set_lights(self, on):
        self.lights = on
