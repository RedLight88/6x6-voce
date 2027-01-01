import httpx
import pytest

from helpers import settings
from sixbot.brain.llm import LLM, LLMError, conversation


def llm(handler):
    model = LLM(settings())
    model._http = httpx.Client(base_url="http://ollama", transport=httpx.MockTransport(handler))
    return model


@pytest.mark.parametrize("content, said", [
    ("<situation>front_cm=84</situation>\nBine.", "Bine."), ("<situation>front_cm=84", ""),
    ("Bine.", "Bine."), (None, "")])
def test_the_situation_is_never_read_out_loud(content, said):
    reply = llm(lambda request: httpx.Response(200, json={"message": {"content": content}})).chat([], [])
    assert reply["content"] == said


def test_what_changes_comes_last():
    first, second = conversation([], "front_cm=84", "salut"), conversation([], "front_cm=12", "stânga")
    assert first[0] == second[0] and "front_cm" not in first[0]["content"]
    assert first[-1]["content"].startswith("salut") and "front_cm=84" in first[-1]["content"]


def test_without_a_gripper_the_model_does_not_read_about_pick_up():
    with_one, without = (conversation([], "", "ridică cutia", gripper=g)[0]["content"] for g in (True, False))
    assert "pick_up" in with_one and "pick_up" not in without and "no gripper" in without


def test_the_log_says_where_the_time_went(caplog):
    answer = {"message": {"content": "Bine."}, "load_duration": 7_100_000_000, "prompt_eval_duration": 34_900_000_000,
              "prompt_eval_count": 1569, "eval_duration": 600_000_000, "eval_count": 15}
    with caplog.at_level("INFO", logger="sixbot.brain"):
        llm(lambda request: httpx.Response(200, json=answer)).chat([], [])
    assert "load 7.1 s, prompt 34.9 s (1569 tokens), answer 0.6 s (15 tokens)" in caplog.text


@pytest.mark.parametrize("response", [httpx.Response(404, text="no such model"), httpx.Response(200, text="?")])
def test_errors_are_llm_errors(response):
    with pytest.raises(LLMError):
        llm(lambda request: response).chat([], [])
