"""The link to the team's video recognition. There is no recognition in this file.

It can be connected in two ways; the rest of the robot does not notice which:

1. A Python function, called with a picture whenever the robot needs to see.
   SIXBOT_VISION_FUNCTION=our_module:our_function

       def our_function(jpeg: bytes) -> list[dict]:
           return [{"label": "person", "confidence": 0.91, "x": -0.2}]

2. A program of its own that watches the camera all the time and sends every
   result to POST /detections, also when it saw nothing. This is the default.

`label` is a lower case English noun. `x` is the centre of the object, from
-1 (left edge of the picture) to 1 (right edge); `from_box` works it out.
"""

from __future__ import annotations

import importlib
import json
import threading
import time
from typing import Callable

from ..config import Settings
from ..db import Database, normalize

SAVE_EVERY_S = 1.0  # a detector at 30 frames a second must not write 30 rows a second


class VisionError(Exception):
    pass


def from_box(label: str, confidence: float, x1: float, x2: float, width: float) -> dict:
    """A detection from a bounding box in pixels, as YOLO and most detectors give it."""
    return {"label": label, "confidence": float(confidence), "x": float((x1 + x2) / width - 1)}


class VisionLink:
    def __init__(self, settings: Settings, db: Database, function: Callable[[bytes], list[dict]] | None = None):
        self._db, self._min, self._wait = db, settings.vision_min_confidence, settings.vision_wait_s
        self._function = function or _load(settings.vision_function)
        self._new_report = threading.Condition()
        self._reports: dict[str, tuple[float, list[dict]]] = {}  # camera -> (when the frame was taken, objects)
        self._saved: dict[tuple[str, str], float] = {}

    def see(self, jpeg: bytes, camera: str) -> list[dict]:
        """What is in front of the camera now, the surest first."""
        if self._function is None:
            return self._wait_for_report(camera, time.perf_counter())
        try:
            objects = [self._clean(o) for o in self._function(jpeg)]
        except Exception as error:  # the team's code: whatever breaks there is reported, not fatal here
            raise VisionError(f"video recognition failed: {type(error).__name__}: {error}") from error
        objects = self._confident(objects)
        self._save(objects, camera, "function")
        return objects

    def report(self, objects: list[dict], camera: str, age_ms: float, source: str) -> None:
        """A result sent by a recognition program that runs on its own."""
        objects = self._confident([self._clean(o) for o in objects])
        taken = time.perf_counter() - age_ms / 1000
        with self._new_report:
            self._reports[camera] = (taken, objects)
            self._new_report.notify_all()
        self._save(objects, camera, source)

    def _wait_for_report(self, camera: str, asked: float) -> list[dict]:
        """Only a frame taken after the question counts: an older one shows the view before the last turn."""
        def fresh() -> bool:
            return camera in self._reports and self._reports[camera][0] > asked

        with self._new_report:
            if not self._new_report.wait_for(fresh, timeout=self._wait):
                raise VisionError(f"no new report from video recognition for the {camera} camera in {self._wait:g} s")
            return self._reports[camera][1]

    @staticmethod
    def _clean(found: dict) -> dict:
        label = " ".join(str(found["label"]).lower().split())
        if not label:
            raise ValueError("empty label")
        return {"label": label, "confidence": max(0.0, min(1.0, float(found["confidence"]))),
                "x": max(-1.0, min(1.0, float(found["x"])))}

    def _confident(self, objects: list[dict]) -> list[dict]:
        return sorted((o for o in objects if o["confidence"] >= self._min), key=lambda o: -o["confidence"])

    def _save(self, objects: list[dict], camera: str, source: str) -> None:
        now = time.perf_counter()
        for found in objects:
            key = (camera, normalize(found["label"]))
            if now - self._saved.get(key, float("-inf")) >= SAVE_EVERY_S:
                self._saved[key] = now
                self._db.add_detection(**found, camera=camera, source=source)


def _load(path: str) -> Callable[[bytes], list[dict]] | None:
    if not path:
        return None
    module, _, name = path.partition(":")
    try:
        return getattr(importlib.import_module(module), name)
    except (ImportError, AttributeError, ValueError) as error:
        raise SystemExit(f"SIXBOT_VISION_FUNCTION={path}: {error}. Expected module:function.") from error


def sim_camera(jpeg: bytes) -> list[dict]:
    """For the simulated robot: reads the note its camera hides in every picture."""
    from ..robot.sim import SIM_MARK

    start = jpeg.find(SIM_MARK)
    if start < 0:
        return []
    size = int.from_bytes(jpeg[start - 2:start], "big") - 2
    return [{**found, "confidence": 1.0} for found in json.loads(jpeg[start + len(SIM_MARK):start + size])]
