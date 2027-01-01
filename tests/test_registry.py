import pytest

from sixbot.brain.thinker import is_fetch, is_stop
from sixbot.config import check_exposure, check_replaced
from sixbot.db import normalize
from sixbot.registry import ArgumentError, all_functions

F = all_functions()


def test_numbers_are_clamped_converted_and_defaulted():
    assert F["move"].clean_args({"direction": "forward", "seconds": 500, "speed": 300}) == {
        "direction": "forward", "seconds": 10, "speed": 100}
    assert F["move"].clean_args({"direction": "Forward", "seconds": "3", "made_up": 1}) == {
        "direction": "forward", "seconds": 3, "speed": 50}


@pytest.mark.parametrize("args", [
    {}, {"direction": "sideways"}, {"direction": "forward", "seconds": "nan"},
    {"direction": "forward", "seconds": "soon"}, {"direction": "forward", "seconds": float("inf")}, ["forward"]])
def test_what_cannot_be_made_safe_is_refused(args):
    with pytest.raises(ArgumentError):
        F["move"].clean_args(args)


def test_the_word_false_is_false():
    assert F["lights"].clean_args({"on": "false"}) == {"on": False}


def test_every_function_is_complete():
    for f in F.values():
        assert set(f.spoken) == {"ro", "en"} and f.tool()["function"]["description"]


def test_a_phrase_belongs_to_one_function():
    phrases = [normalize(p) for f in F.values() for p in f.phrases]
    assert len(phrases) == len(set(phrases))


@pytest.mark.parametrize("sentence, expected", [
    ("Stop!", True), ("Oprește-te", True), ("stai pe loc", True), ("stop stop stop", True), ("robot, stop", True),
    ("mergi înainte", False), ("", False), ("go on until I tell you to stop", False)])
def test_stop_words(sentence, expected):
    assert is_stop(sentence) is expected


@pytest.mark.parametrize("sentence, expected", [
    ("Adu-mi trusa medicală!", True), ("Ridică cutia, te rog", True), ("ridică-l", True), ("bring me the ball", True),
    ("pick the red box up", True), ("ia-o la stânga", False), ("ridică-te", False), ("ridică viteza", False),
    ("adu-ți aminte de mine", False), ("mergi înainte", False), ("ai văzut cutia ridicată?", False)])
def test_asking_to_lift_or_bring(sentence, expected):
    assert is_fetch(sentence) is expected


@pytest.mark.parametrize("old", ["SIXBOT_MAX_POWER", "sixbot_meters_per_second"])
def test_an_old_speed_limit_is_not_ignored(old):
    check_replaced(["SIXBOT_MAX_SPEED_MPS", "PATH"])
    with pytest.raises(SystemExit, match="SIXBOT_MAX_SPEED_MPS"):
        check_replaced([old])


def test_no_open_server_without_a_token():
    check_exposure("127.0.0.1", "")
    check_exposure("0.0.0.0", "x" * 16)
    with pytest.raises(SystemExit):
        check_exposure("0.0.0.0", "short")
