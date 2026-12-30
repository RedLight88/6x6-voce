import threading
import time

import pytest

from helpers import FakeBrain, Rig, fast_robot, wait_until
from sixbot import registry
from sixbot.brain.vision import sim_camera
from sixbot.robot.context import Cancelled, Motors
from sixbot.robot.hardware import Hardware

FORWARD = ("move", {"direction": "forward", "seconds": 5, "speed": 100})


def with_function(monkeypatch, rig, handler, **options):
    """Adds a function to this rig only."""
    monkeypatch.setattr(registry, "_functions", {})
    registry.robot_function("test", category="t", spoken={}, **options)(handler)
    rig.ex.functions[handler.__name__] = registry._functions[handler.__name__]


# ------------------------------------------------------------ it does the job

def test_move_turn_and_distance():
    rig = Rig()
    assert rig.run(("move", {"direction": "forward", "seconds": 0.5}), ("turn", {"direction": "right", "degrees": 90}),
                   ("move_distance", {"direction": "forward", "meters": 1})) == [
        ("move", "done"), ("turn", "done"), ("move_distance", "done")]
    assert rig.hw.y == pytest.approx(0.5, abs=0.2) and rig.hw.x == pytest.approx(1, abs=0.2)
    assert rig.hw.heading == pytest.approx(90, abs=15) and rig.still


def test_left_is_left():
    rig = Rig()
    rig.run(("turn", {"direction": "left", "degrees": 90}))
    assert rig.hw.heading == pytest.approx(270, abs=15)


def test_a_full_turn_ends():
    rig = Rig()
    assert rig.run(("turn", {"direction": "left", "degrees": 360})) == [("turn", "done")]


def camera_brain():
    return FakeBrain(lambda jpeg, camera: [{**o, "confidence": 1.0} for o in sim_camera(jpeg)])


def test_search_finds_and_faces_the_target():
    rig = Rig(fast_robot(objects={"person": (-1.5, -1.5)}), camera_brain())
    assert rig.run(("search_around", {"target": "person"})) == [("search_around", "done")]
    assert rig.hw.heading == pytest.approx(225, abs=20)
    wait_until(lambda: rig.said == ["Am găsit: o persoană."])


def test_search_without_target_names_what_is_there():
    rig = Rig(fast_robot(objects={"person": (-1.5, -1.5), "chair": (2, 0)}), camera_brain())
    rig.run(("search_around", {}))
    wait_until(lambda: rig.said and "o persoană" in rig.said[0] and "un scaun" in rig.said[0])


def test_search_says_when_it_finds_nothing():
    rig = Rig(brain=camera_brain())
    rig.run(("search_around", {"target": "dog"}))
    wait_until(lambda: rig.said == ["Nu am găsit: un câine."])


def test_approach_stops_in_front_of_the_target():
    rig = Rig(fast_robot(objects={"person": (0.6, 2)}, speed_mps=1.0), camera_brain(), meters_per_second=1.0)
    assert rig.run(("approach", {"target": "person"})) == [("approach", "done")]
    wait_until(lambda: rig.said == ["Am ajuns lângă o persoană."])
    assert 0.15 < ((rig.hw.x - 0.6) ** 2 + (rig.hw.y - 2) ** 2) ** 0.5 < 0.7


# ------------------------------------------------------------ it stays safe

def test_an_obstacle_stops_it_and_drops_the_rest():
    rig = Rig(fast_robot(objects={"box": (0, 1.5)}, speed_mps=1.0))
    assert rig.run(FORWARD, ("turn", {"direction": "left"})) == [("move", "blocked"), ("turn", "cancelled")]
    assert rig.still and 1.5 - rig.hw.y > 0.3
    wait_until(lambda: rig.said == ["Ceva e în cale."])


def test_it_looks_behind_when_it_drives_backward():
    rig = Rig(fast_robot(objects={"box": (0, -1.5)}, speed_mps=1.0))
    assert rig.run(("move", {"direction": "backward", "seconds": 5})) == [("move", "blocked")]


def test_no_reading_means_no_driving():
    rig = Rig()
    rig.hw.broken_distance = True
    assert rig.run(FORWARD) == [("move", "blocked")]
    assert rig.hw.y == 0


def test_estop_during_a_move():
    rig = Rig()
    rig.start(("move", {"direction": "forward", "seconds": 5, "speed": 10}))
    wait_until(lambda: rig.hw.left > 0)
    rig.hw.block = "E-STOP"
    wait_until(lambda: rig.results() == [("move", "blocked")])


@pytest.mark.parametrize("action", [("move", {"direction": "forward", "seconds": 9, "speed": 10}),
                                    ("explore", {"seconds": 60}), ("turn", {"direction": "left", "degrees": 360})])
def test_stop_is_immediate(action):
    rig = Rig()
    rig.start(action, FORWARD)
    wait_until(lambda: not rig.still)
    started = time.monotonic()
    rig.ex.stop()
    assert rig.still and time.monotonic() - started < 0.1
    wait_until(lambda: len(rig.results()) == 2)
    assert {status for _, status in rig.results()} == {"cancelled"} and rig.still


def test_an_old_run_cannot_drive_after_stop(monkeypatch):
    rig, tries = Rig(), []

    def stubborn(ctx):
        time.sleep(0.2)  # does not notice the stop
        try:
            ctx.drive_for(1, 1, 1)
        finally:
            tries.append(rig.hw.left)

    with_function(monkeypatch, rig, stubborn)
    rig.start(("stubborn", {}))
    time.sleep(0.05)
    rig.ex.stop()
    wait_until(lambda: tries)
    assert tries == [0] and rig.hw.y == 0


def test_motors_refuse_an_old_token():
    hw = fast_robot()
    motors = Motors(hw, 0.5, lambda: None)
    old, new = object(), object()
    motors.take(old)
    motors.drive(old, 1, 1)
    motors.take(new)
    assert hw.left == 0
    with pytest.raises(Cancelled):
        motors.drive(old, 1, 1)
    motors.halt(old)
    motors.drive(new, 0.5, 0.5)
    motors.halt(old)
    assert hw.left == 0.5


def test_the_watchdog_stops_wheels_that_nobody_minds():
    hw, late = fast_robot(), []
    motors, token = Motors(hw, 0.1, lambda: late.append(1)), object()
    motors.take(token)
    motors.drive(token, 1, 1)
    wait_until(lambda: hw.left == 0, 0.5)
    wait_until(lambda: late)


def test_a_motor_controller_that_fails_once_is_told_again():
    class Flaky(type(fast_robot())):
        fail = False

        def set_motors(self, left, right):
            if self.fail and left == 0:
                self.fail = False
                raise OSError("serial port")
            super().set_motors(left, right)

    rig = Rig(Flaky(speed_mps=0.1, objects={}), motor_timeout_s=0.2)
    rig.start(FORWARD)
    wait_until(lambda: rig.hw.left > 0)
    rig.hw.fail = True
    rig.ex.motors.stop()
    wait_until(lambda: rig.still, 1)


def test_a_function_that_never_ends_is_ended(monkeypatch):
    rig = Rig()

    def forever(ctx):
        while True:
            ctx.sleep(0.01)

    with_function(monkeypatch, rig, forever, max_seconds=0.2)
    assert rig.run(("forever", {}), FORWARD) == [("forever", "timeout"), ("move", "cancelled")]


def test_a_function_cannot_reach_the_motors(monkeypatch):
    rig = Rig()

    def sneaky(ctx):
        ctx.hw.set_motors(1, 1)

    with_function(monkeypatch, rig, sneaky)
    assert rig.run(("sneaky", {})) == [("sneaky", "failed")]


def test_a_refused_action_drops_the_rest():
    rig = Rig()
    assert rig.run(("turn", {"direction": "up"}), FORWARD) == [("turn", "rejected"), ("move", "cancelled")]
    assert rig.hw.y == 0


def test_stop_inside_a_list_ends_it():
    assert Rig().run(("stop", {}), FORWARD) == [("stop", "done"), ("move", "cancelled")]


def test_a_new_command_replaces_the_old_one():
    rig = Rig()
    rig.start(("move", {"direction": "forward", "seconds": 9, "speed": 10}))
    wait_until(lambda: not rig.still)
    rig.start(("lights", {"on": True}))
    wait_until(lambda: rig.hw.lights and len(rig.results()) == 2)
    assert sorted(rig.results()) == [("lights", "done"), ("move", "cancelled")] and rig.still


# ------------------------------------------------- hardware written in part

def test_functions_wait_for_their_hardware():
    class OnlyLights(Hardware):
        on = False

        def set_lights(self, on):
            self.on = on

    rig = Rig(OnlyLights())
    missing = rig.ex.missing()
    assert missing["lights"] == [] and missing["turn"] == ["set_motors", "motion_block"]
    assert rig.run(("lights", {"on": True})) == [("lights", "done")] and rig.hw.on
    rig.ex.stop()  # works without motors
    rig.start(FORWARD)
    wait_until(lambda: rig.results()[-1] == ("move", "rejected"))


def test_many_threads_stopping_and_starting():
    rig = Rig()
    threads = [threading.Thread(target=lambda i=i: [rig.ex.stop() if i % 2 else rig.start(FORWARD) for _ in range(20)])
               for i in range(6)]
    [t.start() for t in threads]
    [t.join(10) for t in threads]
    assert not any(t.is_alive() for t in threads)
    rig.ex.stop()
    time.sleep(0.1)
    assert rig.still
