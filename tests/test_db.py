import time

import pytest

from sixbot.db import Database
from sixbot.registry import all_functions


def make(path=":memory:"):
    db = Database(path)
    db.sync_functions(all_functions())
    return db


def test_phrases_match_however_they_are_written():
    db = make()
    assert db.find_phrase("Mergi ÎNAINTE!")["function"] == "move"
    assert db.find_phrase("mergi inainte")["args"] == {"direction": "forward"}
    assert db.find_phrase("mergi înainte până la ușă") is None


@pytest.mark.parametrize("sentence", [
    "Dă-te puțin mai în spate!", "dă-te puțin în spate", "Dăte puțin mai în spate.", "Date putin mai in spate",
    "dă-te un pic mai în spate", "dă-te mai în spate", "dă-te mai în spate puțin", "dă-te puțin înapoi",
    "mergi puțin înapoi", "du-te un pic în spate", "dă puțin înapoi", "puțin mai în spate"])
def test_back_a_little_does_not_wait_for_the_llm(sentence):
    phrase = make().find_phrase(sentence)
    assert (phrase["function"], phrase["args"]) == ("move", {"direction": "backward", "seconds": 1})


def test_what_people_change_survives_a_restart(tmp_path):
    db = make(tmp_path / "a.db")
    db.set_enabled("explore", False)
    db.add_phrase("Hai la plimbare", "explore", {"seconds": 20})
    db.add_phrase("caută în jur", "search_around", {"target": "person"})  # replaces one from the code
    db.close()
    db = make(tmp_path / "a.db")
    assert not next(f for f in db.functions() if f["name"] == "explore")["enabled"]
    assert db.find_phrase("hai la plimbare")["args"] == {"seconds": 20}
    assert db.find_phrase("caută în jur")["args"] == {"target": "person"}


def test_only_functions_with_hardware_are_usable():
    db = make()
    assert {f["name"] for f in db.functions(usable_only=True)} == {"last_seen", "list_abilities"}
    db.set_availability({"move": [], "look": ["camera_jpeg"]})
    usable = {f["name"] for f in db.functions(usable_only=True)}
    assert "move" in usable and "look" not in usable


def test_the_newest_sighting_of_each_label():
    db = make()
    for x in (0.1, 0.2):
        db.add_detection(label="Person", confidence=0.9, x=x, camera="front", source="t")
        time.sleep(0.01)
    db.add_detection(label="chair", confidence=0.9, x=0, camera="front", source="t")
    assert db.last_seen("person")["x"] == 0.2
    assert {d["label"]: d["x"] for d in db.recent_detections()} == {"chair": 0, "person": 0.2}
