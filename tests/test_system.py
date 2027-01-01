"""Both servers, for real, on two local ports. Only the LLM and the speech model are fakes."""

import socket
import threading
import time

import httpx
import numpy as np
import pytest
import uvicorn

from helpers import fast_robot, settings, wait_until
from sixbot.auth import HEADER
from sixbot.brain import server as brain_server
from sixbot.brain.vision import sim_camera, sim_qr
from sixbot.robot import server as robot_server
from sixbot.robot.brain_client import BrainClient
from sixbot.robot.executor import Executor
from sixbot.voice import listen

TOKEN = "t" * 32


class FakeLLM:
    def __init__(self):
        self.calls, self.content, self.delay, self.seen, self.tools = [], "", 0, None, None

    def warm_up(self):
        pass

    def chat(self, messages, tools):
        self.seen, self.tools = messages, [t["function"]["name"] for t in tools]
        time.sleep(self.delay)
        return {"role": "assistant", "content": self.content,
                "tool_calls": [{"function": {"name": n, "arguments": a}} for n, a in self.calls]}


class FakeSpeech:
    delay = 0

    def transcribe(self, wav):
        time.sleep(self.delay)
        return "mergi înainte" if wav[:4] == b"RIFF" else wav.decode()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def serve(app, port, **options):
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="error", timeout_graceful_shutdown=1, **options))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    wait_until(lambda: server.started)
    return server, thread


class System:
    def __init__(self, tmp_path):
        self.robot_port, self.brain_port = free_port(), free_port()
        self.settings = settings(token=TOKEN, robot_url=f"http://127.0.0.1:{self.robot_port}",
                                 brain_url=f"http://127.0.0.1:{self.brain_port}", data_dir=tmp_path,
                                 vision_labels="person, chair", telemetry_every_s=0.2)
        self.hw = fast_robot(objects={"person": (-1.5, -1.5)})
        self.said, self.llm, self.speech = [], FakeLLM(), FakeSpeech()
        self.ex = Executor(self.hw, self.settings, BrainClient(self.settings), self.said.append)
        self.robot = serve(robot_server.create_app(self.ex, self.settings), self.robot_port,
                           ws_ping_interval=0.3, ws_ping_timeout=0.5)
        self.start_brain()

    qr = staticmethod(sim_qr)

    def start_brain(self):
        app = brain_server.create_app(self.settings, llm=self.llm, stt=self.speech, vision_function=sim_camera, qr_function=self.qr)
        self.brain = serve(app, self.brain_port)
        self.db = app.state.db
        self.http = httpx.Client(base_url=self.settings.brain_url, headers={HEADER: TOKEN}, timeout=10)
        wait_until(lambda: self.http.get("/health").json()["robot"])

    @staticmethod
    def shut(server):
        server[0].should_exit = True
        server[1].join(8)

    def brain_max_age(self, seconds):
        self.shut(self.brain)
        self.settings = self.settings.model_copy(update={"max_command_age_s": seconds})
        self.start_brain()

    def say(self, text):
        return self.http.post("/text", json={"text": text}).json()

    def last_action(self):
        return self.db.recent_actions(1)[0]


@pytest.fixture
def system(tmp_path):
    s = System(tmp_path)
    yield s
    s.shut(s.brain)
    s.shut(s.robot)


def test_a_spoken_phrase_moves_the_robot_and_is_remembered(system):
    reply = system.http.post("/voice", files={"audio": "Mergi înainte!".encode()}).json()
    assert (reply["heard"], reply["say"], reply["via"]) == ("Mergi înainte!", "Bine.", "phrase")
    assert reply["actions"][0]["args"] == {"direction": "forward", "seconds": 2, "speed": 50}
    done = wait_until(lambda: (a := system.last_action())["finished_at"] and a)
    assert done["status"] == "done" and done["finished_at"] - done["started_at"] == pytest.approx(2, abs=0.5)
    assert system.hw.y > 1 and "Bine." in system.said
    assert system.db.recent_commands(1)[0]["source"] == "voice"
    wait_until(lambda: system.db._rows("SELECT * FROM telemetry"))


def test_press_enter_and_speak(system, monkeypatch, capsys):
    class FakeEars:
        def __init__(self, settings, wake):
            self.loudest, self.frames = 0.0, []
            assert wake is False

        def flush(self):
            self.frames = [np.full(listen.FRAME, 8000, np.int16)] * 5

        def frame(self):
            return self.frames.pop() if self.frames else np.zeros(listen.FRAME, np.int16)

    pressed = iter([""])

    def enter(prompt):
        try:
            return next(pressed)
        except StopIteration:
            raise EOFError from None

    monkeypatch.setattr(listen, "Ears", FakeEars)
    monkeypatch.setattr("builtins.input", enter)
    listen.run(system.settings, press_enter=True)
    assert "'mergi înainte' -> Bine." in capsys.readouterr().out
    wait_until(lambda: system.hw.y > 0)


def test_the_llm_searches_and_the_database_remembers(system):
    system.llm.calls = [("search_around", {"target": "person"})]
    assert system.say("caută pe cineva prin cameră")["via"] == "llm"
    assert "search_around" in system.llm.tools and "person, chair" in system.llm.seen[-1]["content"]
    wait_until(lambda: "Am găsit: o persoană." in system.said, 8)
    wait_until(lambda: system.last_action()["result"] == "found person")
    system.llm.calls = [("last_seen", {"target": "person"})]
    assert "o persoană" in system.say("ai văzut pe cineva?")["say"]
    assert "search_around done (found person)" in system.llm.seen[-1]["content"]


def test_picks_up_an_object_by_the_name_people_gave_it(system):
    system.hw.codes, system.hw.gripper_s = {"BOX-7": (0.1, 0.7)}, 0.1
    system.http.post("/objects", json={"code": "BOX-7", "name": "cutia cu scule"}).raise_for_status()
    assert system.http.post("/objects", json={"code": "X", "name": "Cutia cu scule"}).status_code == 409
    system.llm.calls = [("pick_up", {"target": "cutia cu scule"})]
    system.say("adu-mi cutia cu scule")
    assert "cutia cu scule" in system.llm.seen[-1]["content"]
    wait_until(lambda: "Am ridicat cutia cu scule." in system.said, 10)
    wait_until(lambda: system.last_action()["result"] == "holding BOX-7")
    assert system.db.last_seen("cutia cu scule")
    system.say("lasă-l jos")
    wait_until(lambda: "Am lăsat jos." in system.said)
    assert "BOX-7" in system.hw.codes


def test_says_so_when_no_qr_reader_is_connected(system):
    system.shut(system.brain)
    system.qr = None
    system.start_brain()
    system.say("ridică obiectul")
    wait_until(lambda: "Cititorul de coduri QR nu răspunde." in system.said)
    wait_until(lambda: system.last_action()["status"] == "failed")


def test_nobody_is_offered_a_rear_camera(system):
    reply = system.say("Ce e în spatele tău?")
    assert reply["say"] == "Nu am cameră în spate." and reply["actions"][0]["status"] == "rejected"
    system.llm.calls = [("look", {"camera": "rear"})]
    assert system.say("e cineva la spate?")["say"] == "Nu am cameră în spate."
    headers = {HEADER: TOKEN}
    assert httpx.get(system.settings.robot_url + "/camera/rear.jpg", headers=headers).status_code == 404
    assert system.http.post("/detections", json={"objects": [], "camera": "rear"}).status_code == 422


def test_a_stop_overtakes_a_slow_llm(system):
    system.llm.calls, system.llm.delay = [("move", {"direction": "forward", "seconds": 5})], 0.6
    replies = []
    slow = threading.Thread(target=lambda: replies.append(system.say("mergi vreo cinci secunde în față")))
    slow.start()
    time.sleep(0.3)
    assert system.say("stop")["via"] == "stop"
    slow.join()
    assert replies[0]["actions"][0]["status"] == "cancelled"
    time.sleep(0.2)
    assert system.hw.y == 0 and system.hw.left == 0


@pytest.mark.parametrize("calls, statuses", [
    ([("move", {"direction": "forward"})], ["rejected"]),
    ([("lights", {"on": True}), ("turn", {"direction": "left"}), ("lights", {"on": False})], ["queued", "rejected", "cancelled"]),
    ([("lights", {"on": True})], ["queued"])])
def test_an_old_command_moves_nothing(system, calls, statuses):
    system.brain_max_age(0.3)
    system.llm.calls, system.llm.delay = calls, 0.5
    reply = system.say("ceva care cere multă gândire")
    assert [a["status"] for a in reply["actions"]] == statuses
    assert ("gândit prea mult" in reply["say"]) is ("rejected" in statuses)
    wait_until(lambda: system.hw.lights is (len(statuses) != 1 or "queued" in statuses))
    assert (system.hw.y, system.hw.heading) == (0, 0)


def test_time_spent_waiting_and_listening_counts_too(system):
    system.brain_max_age(0.6)
    system.llm.calls, system.llm.delay = [], 0.5
    first = threading.Thread(target=system.say, args=("o întrebare lungă",))
    first.start()
    time.sleep(0.1)
    system.llm.calls = [("move", {"direction": "forward"})]
    assert system.say("mergi vreo două secunde")["actions"][0]["status"] == "rejected"  # 0.4 s in the queue, 0.5 s thinking
    first.join()
    system.llm.delay, system.speech.delay = 0, 0.8
    reply = system.http.post("/voice", files={"audio": "Mergi înainte!".encode()}).json()
    assert reply["actions"][0]["status"] == "rejected"
    system.speech.delay = 0
    assert system.say("mergi înainte")["actions"][0]["status"] == "queued"


@pytest.mark.parametrize("sentence", ["adu-mi trusa medicală", "ridică obiectul", "poți să ridici cutia?", "pick it up", "mergi la masă și adu cana"])
def test_without_a_gripper_it_says_so_at_once(system, sentence):
    no_gripper(system)
    system.llm.calls = [("approach", {"target": "chair"})]
    reply = system.say(sentence)
    assert (reply["say"], reply["via"], reply["actions"]) == ("Nu am gripper, deci nu pot ridica sau aduce obiecte.", "fixed", [])
    assert system.llm.seen is None and system.hw.y == 0
    assert system.say("lasă-l jos")["say"] == reply["say"]


def test_a_turn_that_is_switched_off_says_why(system):
    system.db.set_availability({"turn": ["turn_clearance_cm"]})
    assert system.say("ia-o la stânga")["say"] == "Nu mă întorc pe loc: încă nu pot măsura cât loc am în jur."
    # The model still has to hear about it: with no turn in its list it drives forward instead.
    system.llm.calls = [("turn", {"direction": "right", "degrees": 45}), ("move", {"direction": "forward"})]
    reply = system.say("rotește-te la dreapta 45 de grade și mergi")
    assert "turn" in system.llm.tools and "Nu mă întorc" in reply["say"]
    assert [a["status"] for a in reply["actions"]] == ["rejected", "cancelled"]
    system.http.patch("/functions/turn", json={"enabled": False}).raise_for_status()
    system.say("altceva pentru model")
    assert "turn" not in system.llm.tools and system.hw.y == system.hw.heading == 0


def no_gripper(system):
    system.db.set_availability({name: ["turn_clearance_cm", "gripper_move"] for name in ("pick_up", "put_down")})


def test_bad_calls_from_the_llm_move_nothing(system):
    system.llm.calls = [("fly", {}), ("move", {"direction": "forward"})]
    reply = system.say("zboară și apoi mergi puțin")
    assert [a["status"] for a in reply["actions"]] == ["rejected", "cancelled"] and "fly" in reply["say"]
    system.http.patch("/functions/move", json={"enabled": False}).raise_for_status()
    assert system.say("mergi înainte")["actions"][0]["status"] == "rejected"
    system.say("ceva pentru model")
    assert "move" not in system.llm.tools
    assert system.hw.y == 0


def test_the_robot_stops_when_the_mac_disappears(system):
    system.llm.calls = [("explore", {"seconds": 60, "speed": 10})]
    system.say("plimbă-te cât vrei")
    wait_until(lambda: system.ex.busy and system.hw.left)
    system.shut(system.brain)
    wait_until(lambda: not system.ex.busy)
    assert system.hw.left == system.hw.right == 0
    system.start_brain()  # catches up on what it missed
    wait_until(lambda: system.last_action()["status"] == "cancelled")
    assert "link_lost" in [e["kind"] for e in system.db.recent_events()]


def test_says_so_when_the_robot_is_off(system):
    system.shut(system.robot)
    assert system.say("mergi înainte")["say"] == "Nu ajung la robot."
    assert system.last_action()["status"] == "failed"
    assert system.say("stop")["say"] == "Nu ajung la robot."


def test_nothing_without_the_token(system):
    for base, method, path in ((system.settings.robot_url, "POST", "/stop"), (system.settings.robot_url, "POST", "/actions"),
                               (system.settings.robot_url, "GET", "/camera/front.jpg"),
                               (system.settings.brain_url, "POST", "/text"), (system.settings.brain_url, "GET", "/commands"),
                               (system.settings.brain_url, "POST", "/detections")):
        assert httpx.request(method, base + path, json={}).status_code == 401
        assert httpx.request(method, base + path, json={}, headers={HEADER: "wrong"}).status_code == 401


def test_the_rest_of_the_api(system):
    camera = httpx.get(system.settings.robot_url + "/camera/front.jpg", headers={HEADER: TOKEN})
    assert camera.content[:2] == b"\xff\xd8"
    report = {"objects": [{"label": "chair", "confidence": 0.8, "x": 0.3}], "source": "yolo"}
    system.http.post("/detections", json=report).raise_for_status()
    assert system.http.get("/detections").json()[0]["label"] == "chair"
    assert system.http.post("/detections", json={"objects": [{"label": "chair"}]}).status_code == 422
    system.http.post("/phrases", json={"phrase": "Fă lumină", "function": "lights", "args": {"on": True}}).raise_for_status()
    assert system.http.post("/phrases", json={"phrase": "x", "function": "turn", "args": {}}).status_code == 422
    system.say("fă lumina!")
    wait_until(lambda: system.hw.lights)
    assert "caut în jur" in system.say("ce poți să faci?")["say"]
    system.say("fă o poză")
    photo = wait_until(lambda: system.last_action()["result"])
    assert (system.settings.data_dir / photo).read_bytes()[:2] == b"\xff\xd8"
