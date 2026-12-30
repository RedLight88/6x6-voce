import threading
import time

import pytest

from helpers import settings
from sixbot.brain.vision import VisionError, VisionLink, from_box
from sixbot.db import Database

PERSON = {"label": "person", "confidence": 0.9, "x": 0.1}


def link(function=None, **changes):
    db = Database(":memory:")
    return VisionLink(settings(vision_wait_s=0.3, **changes), db, function), db


def test_a_function_is_cleaned_filtered_sorted_and_saved():
    vision, db = link(lambda jpeg: [{"label": " Chair ", "confidence": 0.6, "x": -3},
                                    {"label": "dog", "confidence": 0.2, "x": 0}, PERSON])
    assert vision.see(b"", "front") == [PERSON, {"label": "chair", "confidence": 0.6, "x": -1.0}]
    assert db.last_seen("chair") and not db.last_seen("dog")


@pytest.mark.parametrize("broken", [lambda jpeg: 1 / 0, lambda jpeg: [{"label": "x"}], lambda jpeg: None])
def test_a_broken_function_is_an_error_not_an_empty_room(broken):
    with pytest.raises(VisionError):
        link(broken)[0].see(b"", "front")


def test_reports_count_only_for_frames_taken_after_the_question():
    vision, _ = link()
    vision.report([PERSON], "front", 0, "t")
    with pytest.raises(VisionError):
        vision.see(b"", "front")  # that one is from before we asked

    def later(age_ms, camera="front"):
        threading.Timer(0.1, vision.report, ([PERSON], camera, age_ms, "t")).start()

    later(0)
    assert vision.see(b"", "front") == [PERSON]
    later(5000)  # arrives now, but shows an old frame
    with pytest.raises(VisionError):
        vision.see(b"", "front")
    later(0, "rear")
    with pytest.raises(VisionError):
        vision.see(b"", "front")


def test_an_empty_report_means_nothing_is_there():
    vision, _ = link()
    threading.Timer(0.05, vision.report, ([], "front", 0, "t")).start()
    assert vision.see(b"", "front") == []


def test_a_fast_detector_does_not_flood_the_database():
    vision, db = link()
    for _ in range(100):
        vision.report([PERSON], "front", 0, "t")
    assert len(db._rows("SELECT id FROM detections")) == 1


def test_a_function_is_found_by_its_name():
    assert link(vision_function="sixbot.brain.vision:sim_camera")[0].see(b"", "front") == []
    with pytest.raises(SystemExit):
        link(vision_function="sixbot.brain.vision:nothing")


def test_from_box():
    assert from_box("cup", 0.5, 0, 0, 640)["x"] == -1
    assert from_box("cup", 0.5, 300, 340, 640)["x"] == 0
    assert from_box("cup", 0.5, 640, 640, 640)["x"] == 1
