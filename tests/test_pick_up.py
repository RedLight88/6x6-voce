import time

import pytest

from helpers import FakeBrain, Rig, fast_robot, settings, wait_until
from sixbot.brain.vision import QRLink, VisionError, from_corners
from sixbot.db import Database
from sixbot.robot.context import Context

GRAB = ("pick_up", {})


def rig(codes, names=None, objects=None, **changes):
    hw = fast_robot(codes=codes, objects=objects or {}, speed_mps=1.0, turn_dps=180)
    hw.gripper_s = 0.1
    return Rig(hw, FakeBrain(names=names), meters_per_second=1.0, seconds_per_turn_90=0.5, **changes)


# ------------------------------------------------- the link to the reader

def test_distance_comes_from_the_size():
    r = rig({"FAR": (0.2, 1.5), "NEAR": (0, 0.5)})
    context = Context(hardware=r.hw, motors=r.ex.motors, settings=r.ex.settings, brain=FakeBrain(),
                      speak=print, emit=print, max_seconds=5)
    assert [(c["code"], round(c["meters"], 2)) for c in context.see_codes()] == [("NEAR", 0.5), ("FAR", 1.5)]


def test_from_corners():
    square = from_corners("A", [(300, 100), (340, 100), (340, 140), (300, 140)], 640)
    assert square == {"code": "A", "x": 0, "size": 40 / 640}
    from_the_side = from_corners("A", [(300, 100), (320, 100), (320, 140), (300, 140)], 640)
    assert from_the_side["size"] == 40 / 640


@pytest.mark.parametrize("broken", [
    None, lambda jpeg: 1 / 0, lambda jpeg: [{"code": "A", "x": 0}], lambda jpeg: [{"code": "A", "x": 0, "size": 0}],
    lambda jpeg: [{"code": "", "x": 0, "size": 0.1}], lambda jpeg: [{"code": "A", "x": float("nan"), "size": 0.1}]])
def test_a_missing_or_broken_reader_is_an_error(broken):
    with pytest.raises(VisionError):
        QRLink(settings(), broken).read(b"")


def test_names_are_unique():
    db = Database(":memory:")
    db.name_object("A-1", "Cutia cu scule")
    db.name_object("A-1", "Trusa medicală")  # renamed
    with pytest.raises(ValueError):
        db.name_object("B-2", "trusa medicala")
    assert db.objects() == [{"code": "A-1", "name": "Trusa medicală"}]


# ------------------------------------------------------------- picking up

def test_finds_drives_up_and_lifts():
    r = rig({"A-1": (0.9, -0.9)}, names={"A-1": "cutia cu scule"})
    assert r.run(("pick_up", {"target": "Cutia cu scule"}), seconds=20) == [("pick_up", "done")]
    assert r.hw.holding == "A-1" and r.still
    wait_until(lambda: r.said == ["Am ridicat cutia cu scule."])


def test_takes_the_one_that_was_asked_for_and_puts_it_down():
    r = rig({"NEAR": (0, 0.8), "FAR": (-1.0, -0.6)})
    assert r.run(("pick_up", {"target": "far"}), ("put_down", {}), seconds=20) == [
        ("pick_up", "done"), ("put_down", "done")]
    assert r.hw.holding is None and set(r.hw.codes) == {"NEAR", "FAR"}
    assert r.hw.codes["FAR"] != (-1.0, -0.6)


def test_says_when_there_is_no_code():
    r = rig({})
    assert r.run(GRAB, ("move", {"direction": "forward"}), seconds=20) == [("pick_up", "failed"), ("move", "cancelled")]
    wait_until(lambda: r.said == ["Nu găsesc codul QR pentru obiectul."])


def test_does_not_claim_what_it_does_not_hold():
    r = rig({"A-1": (0, 0.6)})
    r.hw.gripper_move = lambda action: None  # closes on nothing
    assert r.run(GRAB, ("move", {"direction": "backward"}), seconds=20) == [("pick_up", "failed"), ("move", "cancelled")]
    wait_until(lambda: r.said == ["Nu am reușit să ridic obiectul."])


def test_does_not_take_a_second_object():
    r = rig({"A-1": (0, 0.6)})
    r.hw.holding = "B-2"
    r.run(GRAB)
    wait_until(lambda: r.said and "Țin deja" in r.said[0])
    assert r.hw.holding == "B-2"


# ------------------------------------------------------------- and safely

def test_something_in_between_is_not_pushed():
    r = rig({"A-1": (0, 1.9)}, objects={"box": (0, 0.9)})
    assert r.run(GRAB, seconds=20) == [("pick_up", "blocked")]
    assert r.hw.y < 0.6


def test_stop_freezes_the_gripper():
    r = rig({"A-1": (0, 0.2)})
    r.hw.gripper_s = 5
    r.start(GRAB)
    wait_until(lambda: r.hw.gripper_state() == "moving")
    started = time.monotonic()
    r.ex.stop()
    assert r.hw.gripper_state() == "empty" and time.monotonic() - started < 0.1
    wait_until(lambda: r.results() == [("pick_up", "cancelled")])


def test_stop_does_not_drop_what_it_holds():
    r = rig({})
    r.hw.holding = "A-1"
    r.ex.stop()
    r.run(("move", {"direction": "forward", "seconds": 0.2}))
    assert r.hw.holding == "A-1"


def test_a_stuck_gripper_ends_the_run(monkeypatch):
    r = rig({"A-1": (0, 0.2)})
    monkeypatch.setattr(type(r.hw), "gripper_state", lambda self: "moving")
    slow = Context.grip
    monkeypatch.setattr(Context, "grip", lambda self, action: slow(self, action, seconds=0.2))
    assert r.run(GRAB) == [("pick_up", "failed")]


def test_creeping_stays_slow_and_short():
    r = rig({}, objects={"box": (0, 0.35)})
    powers = []
    drive = r.hw.set_motors
    r.hw.set_motors = lambda left, right: (powers.append(left), drive(left, right))
    context = Context(hardware=r.hw, motors=r.ex.motors, settings=r.ex.settings, brain=FakeBrain(),
                      speak=print, emit=lambda *a, **k: None, max_seconds=9)
    r.ex.motors.take(context)
    context.creep(3)
    assert 0.1 < r.hw.y < 0.2 and max(powers) == pytest.approx(0.4)
    while context.creep(3) != "obstacle":
        pass
    assert 0.35 - r.hw.y > 0.04
