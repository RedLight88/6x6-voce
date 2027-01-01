import math
import threading
import time

import pytest

from helpers import FakeBrain, Rig, fast_robot, settings, wait_until
from sixbot import registry
from sixbot.brain.thinker import BrainContext
from sixbot.brain.vision import sim_camera
from sixbot.db import Database
from sixbot.functions.memory import list_abilities
from sixbot.functions.vision import step_deg
from sixbot.robot.context import Cancelled, Motors
from sixbot.robot.hardware import Hardware
from sixbot.robot.real import RealHardware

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
    rig = Rig(fast_robot(objects={"person": (0.6, 2)}, speed_mps=1.0), camera_brain(), max_speed_mps=1.0)
    assert rig.run(("approach", {"target": "person"})) == [("approach", "done")]
    wait_until(lambda: rig.said == ["Am ajuns lângă o persoană."])
    assert 0.15 < ((rig.hw.x - 0.6) ** 2 + (rig.hw.y - 2) ** 2) ** 0.5 < 0.7


def test_the_steps_of_a_search_overlap_and_close_the_circle():
    assert step_deg(66) == 45 and step_deg(102) == 72
    for fov in range(20, 180):
        assert step_deg(fov) <= fov * 0.75 + 1e-9 and (360 / step_deg(fov)) == pytest.approx(round(360 / step_deg(fov)))


@pytest.mark.parametrize("bearing", [-50, -40, -25, 25, 40, 50])
def test_a_wide_camera_still_gives_the_right_angle(bearing):
    """Also near the edge of the picture, where 102 degrees bend the most."""
    at = (2 * math.sin(math.radians(bearing)), 2 * math.cos(math.radians(bearing)))
    rig = Rig(fast_robot(objects={"person": at}, turn_dps=90), camera_brain(), seconds_per_turn_90=1)
    rig.run(("search_around", {"target": "person"}))
    assert (rig.hw.heading - bearing + 180) % 360 - 180 == pytest.approx(0, abs=4)


def test_full_speed_is_the_allowed_speed():
    rig = Rig(fast_robot(speed_mps=0.5), max_speed_mps=0.5, turn_speed=0.5)
    speeds, drive = [], rig.hw.set_motors
    rig.hw.set_motors = lambda left, right: (speeds.append((left, right)), drive(left, right))
    rig.run(("move", {"direction": "forward", "seconds": 0.2, "speed": 100}), ("turn", {"direction": "right", "degrees": 20}))
    assert (1.0, 1.0) in speeds and (0.5, -0.5) in speeds


def test_a_timed_distance_uses_the_same_speed():
    class NoOdometry(Partial):
        LEFT_OUT = {"odometry_m"}

    rig = Rig(NoOdometry(speed_mps=0.5, objects={}, codes={}), max_speed_mps=0.5)
    assert rig.run(("move_distance", {"direction": "forward", "meters": 0.5, "speed": 100})) == [("move_distance", "done")]
    assert rig.hw.y == pytest.approx(0.5, abs=0.1)


# ------------------------------------------------------------ it stays safe

@pytest.mark.parametrize("method, action, said", [
    ("heading_deg", ("turn", {"direction": "left"}), "Nu merg: busola nu răspunde."),
    ("odometry_m", ("move_distance", {"direction": "forward", "meters": 1}), "Nu merg: nu știu cât s-au învârtit roțile."),
    ("turn_clearance_cm", ("turn", {"direction": "left"}), "Nu merg: senzorul de distanță nu răspunde.")])
def test_a_sensor_without_a_reading_means_no_driving(method, action, said):
    silent = type("Silent", (type(fast_robot()),), {method: lambda self: None})
    rig = Rig(silent(speed_mps=2, turn_dps=360, objects={}, codes={}))
    assert rig.run(action, FORWARD) == [(action[0], "blocked"), ("move", "cancelled")]
    assert (rig.hw.x, rig.hw.y, rig.hw.heading) == (0, 0, 0)
    wait_until(lambda: rig.said == [said])


class WithClearance(type(fast_robot())):
    clearance = 100.0

    def turn_clearance_cm(self):
        return self.clearance


@pytest.mark.parametrize("clearance, status", [(61, "done"), (60, "blocked"), (30, "blocked")])
def test_it_turns_only_where_the_corners_fit(clearance, status):
    rig = Rig(WithClearance(turn_dps=360, objects={}, codes={}))
    rig.hw.clearance = clearance
    assert rig.run(("turn", {"direction": "right"})) == [("turn", status)]
    if status == "blocked":
        assert rig.hw.heading == 0
        wait_until(lambda: rig.said == ["Nu am loc să mă întorc."])


def test_somebody_who_comes_near_stops_the_turn():
    rig = Rig(WithClearance(turn_dps=90, objects={}, codes={}), camera_brain())
    rig.start(("search_around", {}), FORWARD)
    wait_until(lambda: rig.hw.left)
    rig.hw.clearance = 40
    wait_until(lambda: rig.results() == [("search_around", "blocked"), ("move", "cancelled")])
    assert rig.still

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

class Partial(type(fast_robot())):
    """The simulated robot without some methods, as if nobody had written them."""

    LEFT_OUT: set[str] = set()

    def __init_subclass__(cls):
        for name in cls.LEFT_OUT:
            setattr(cls, name, getattr(Hardware, name))


def test_what_the_real_robot_can_do_today():
    """Everything written except the gripper and the navigation."""
    class Today(Partial):
        LEFT_OUT = {"gripper_move", "gripper_state", "gripper_stop", "explore_room"}

    rig = Rig(Today(objects={}, codes={}))
    off = {name for name, missing in rig.ex.missing().items() if missing}
    assert off == {"pick_up", "put_down", "explore"}
    db = Database(":memory:")
    db.sync_functions(registry.all_functions())
    db.set_availability(rig.ex.missing())
    abilities = list_abilities(BrainContext(db, "ro"))
    assert "merg înainte" in abilities
    for name in off:
        assert registry.all_functions()[name].spoken["ro"] not in abilities
    assert rig.run(("explore", {})) == [("explore", "rejected")] and rig.still


def test_the_real_robot_has_no_gripper_and_no_random_walk():
    missing = Rig(RealHardware(settings())).ex.missing()
    assert missing["pick_up"] and missing["put_down"] and "explore_room" in missing["explore"]


class NoClearance(Partial):
    LEFT_OUT = {"turn_clearance_cm"}


def test_no_turning_while_nobody_measures_the_room_around():
    rig = Rig(NoClearance(speed_mps=2, turn_dps=360, objects={}, codes={}), camera_brain())
    assert {name for name, missing in rig.ex.missing().items() if missing} == {"turn", "search_around", "pick_up"}
    assert rig.run(("turn", {"direction": "left"}), FORWARD) == [("turn", "rejected"), ("move", "cancelled")]
    assert (rig.hw.y, rig.hw.heading) == (0, 0)


@pytest.mark.parametrize("name", ["approach", "follow"])
@pytest.mark.parametrize("blind", [False, True])
def test_what_turns_on_the_way_does_not_turn_either(name, blind):
    hw = NoClearance(speed_mps=2, turn_dps=360, objects={"person": (1.5, 1.5)}, codes={})
    rig = Rig(hw, camera_brain(), allow_blind_driving=blind)
    assert rig.run((name, {"target": "person"})) == [(name, "blocked")]
    assert (rig.hw.y, rig.hw.heading) == (0, 0)
    wait_until(lambda: rig.said == ["Nu mă întorc pe loc: încă nu pot măsura cât loc am în jur."])


# -------------------------------------------------------------- navigation

class WithNavigation(type(fast_robot())):
    """Like Nav2 behind twist_mux: it has a goal until somebody cancels it."""
    goal, cancels, fail, slow = True, 0, False, 0

    def explore_room(self, ctx, seconds, speed):
        self.goal = True
        ctx.sleep(seconds)

    def cancel_navigation(self):
        time.sleep(self.slow)
        if self.fail:
            raise OSError("no answer from Nav2")
        self.still_when_cancelled = self.left == self.right == 0
        self.goal, self.cancels = False, self.cancels + 1


def navigating():
    return Rig(WithNavigation(speed_mps=0.5, objects={}, codes={}))


def test_stop_cancels_the_navigation_too():
    rig = navigating()
    rig.ex.stop()  # a goal somebody else sent; the voice is doing nothing
    assert not rig.hw.goal and rig.hw.cancels == 1
    rig.start(("explore", {"seconds": 60}))
    wait_until(lambda: rig.hw.goal)
    rig.ex.stop()
    assert not rig.hw.goal
    rig.start(FORWARD)
    wait_until(lambda: not rig.still)
    rig.ex.stop()
    assert rig.hw.still_when_cancelled  # the wheels first


def test_stop_inside_a_list_cancels_the_navigation():
    rig = navigating()
    assert rig.run(("stop", {})) == [("stop", "done")] and not rig.hw.goal


def test_an_ordinary_command_does_not_cancel_the_navigation():
    rig = navigating()
    rig.run(("move", {"direction": "forward", "seconds": 0.2}), ("lights", {"on": True}))
    assert rig.hw.goal and rig.hw.cancels == 0


def test_a_navigation_that_does_not_stop_is_said_out_loud():
    rig = navigating()
    rig.hw.fail = True
    rig.start(FORWARD)
    wait_until(lambda: not rig.still)
    rig.ex.stop()
    assert rig.still and "navigation_not_stopped" in rig.kinds()
    wait_until(lambda: rig.said == ["Atenție: navigarea nu s-a oprit."])


def test_a_slow_navigation_does_not_hold_up_the_wheels_or_the_next_command():
    rig = navigating()
    rig.start(FORWARD)
    wait_until(lambda: not rig.still)
    rig.hw.slow = 1
    stopping = threading.Thread(target=rig.ex.stop)
    stopping.start()
    wait_until(lambda: rig.still, 0.2)
    rig.start(("lights", {"on": True}))
    wait_until(lambda: rig.hw.lights, 0.5)
    stopping.join()


def test_there_is_no_rear_camera():
    rig = Rig(brain=camera_brain())
    assert rig.run(("look", {"camera": "rear"}), FORWARD) == [("look", "rejected"), ("move", "cancelled")]
    for name in ("look", "take_photo"):
        assert registry.all_functions()[name].parameters_schema()["properties"]["camera"]["enum"] == ["front"]


def test_a_function_that_asks_for_the_rear_camera_says_so(monkeypatch):
    rig = Rig(brain=camera_brain())

    def peek(ctx):
        ctx.see("rear")

    with_function(monkeypatch, rig, peek)
    assert rig.run(("peek", {})) == [("peek", "failed")]
    wait_until(lambda: rig.said == ["Nu am cameră în spate."])

def test_functions_wait_for_their_hardware():
    class OnlyLights(Hardware):
        on = False

        def set_lights(self, on):
            self.on = on

    rig = Rig(OnlyLights())
    missing = rig.ex.missing()
    assert missing["lights"] == [] and missing["turn"] == ["turn_clearance_cm", "set_motors", "motion_block"]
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
