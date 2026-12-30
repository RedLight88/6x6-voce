import time

from sixbot.brain.vision import sim_qr
from sixbot.config import Settings
from sixbot.robot.executor import Executor
from sixbot.robot.sim import SimHardware


def settings(**changes) -> Settings:
    values = {"max_power": 1.0, "turn_power": 1.0, "meters_per_second": 2.0, "seconds_per_turn_90": 0.25} | changes
    return Settings(_env_file=None, **values)


def fast_robot(**changes) -> SimHardware:
    """Two metres and 360 degrees a second, so the tests do not wait for wheels."""
    return SimHardware(**({"speed_mps": 2.0, "turn_dps": 360, "objects": {}, "codes": {}} | changes))


def wait_until(condition, seconds: float = 5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if value := condition():
            return value
        time.sleep(0.01)
    raise AssertionError(f"did not happen in {seconds} s")


class FakeBrain:
    def __init__(self, see=lambda jpeg, camera: [], names=None):
        self.see, self.names = see, names or {}

    def read_codes(self, jpeg, camera):
        return [{"name": self.names.get(c["code"]), **c} for c in sim_qr(jpeg)]

    def save_photo(self, jpeg, camera):
        return "photos/x.jpg"


class Rig:
    """An executor on the simulated robot, with what it said and how its actions ended."""

    def __init__(self, hardware=None, brain=None, **changes):
        self.hw = hardware or fast_robot()
        self.said = []
        self.ex = Executor(self.hw, settings(**changes), brain or FakeBrain(), self.said.append)

    def results(self):
        return [(e["data"]["name"], e["data"]["status"]) for e in self.ex.events.since(0)
                if e["kind"] == "action_finished"]

    def kinds(self):
        return [e["kind"] for e in self.ex.events.since(0)]

    def start(self, *actions):
        self.ex.start([{"id": str(i), "name": name, "args": args} for i, (name, args) in enumerate(actions)])

    def run(self, *actions, seconds=8):
        self.start(*actions)
        wait_until(lambda: not self.ex.busy, seconds)
        return self.results()

    @property
    def still(self):
        return self.hw.left == self.hw.right == 0
