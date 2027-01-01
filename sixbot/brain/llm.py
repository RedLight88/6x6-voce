"""The local language model, through Ollama's HTTP API."""

from __future__ import annotations

import logging
import re

import httpx

from ..config import Settings

log = logging.getLogger("sixbot.brain")

# Only the rule that fits is sent: a small model that reads about pick_up calls it even when it is not in its list.
GRIPPER = ("Asked to lift, take, fetch or bring an object: call pick_up at once, not approach. It also drives there by itself.")
NO_GRIPPER = ("You have no gripper. Asked to lift, take, fetch, bring or put down an object: say that you have no gripper, "
              "and call no tool.")

# 'camera "rear"' stays although there is none: the call is refused in registry.py and the robot says so.
# Told here not to look behind, gemma4:e4b stopped looking in front too and invented what it saw.
SYSTEM = """You are Six, a six-wheeled robot. You talk out loud with the person next to you.
Rules:
- When asked to move or do something, call the tools. For several steps, call all the tools in one reply, in order.
- When asked a question, answer in one or two short spoken sentences. No markdown, no lists, no emoji.
- Answer in the language the user speaks.
- After the user's words comes a <situation> block that the user does not see: never repeat it. Questions about distance (such as to the wall),
  battery or heading: answer from those readings, without a tool. Never invent readings.
- You do not know which objects or people are around until you call a tool. Is something or somebody there now:
  call look (camera "rear" for behind you). Have you seen something before: call last_seen.
  Never say that you see, or do not see, something without calling one of them.
- Asked to go to an object: call approach at once. It finds the object by itself.
- {gripper}
- Only move when the user clearly tells you to.
- If a command is unclear, ask one short question instead of guessing.
- If no tool can do what was asked, say that you cannot do it. Never pretend that you did it.
- Leave out an optional argument the user did not mention."""


def conversation(history, situation: str, heard: str, gripper: bool = True) -> list[dict]:
    """The messages for one sentence. What changes every time (the sensors) comes last: the model
    keeps the unchanged beginning in memory, and would otherwise read all the tools again."""
    messages = [{"role": "system", "content": SYSTEM.format(gripper=GRIPPER if gripper else NO_GRIPPER)}]
    for exchange in history:
        messages.extend(exchange)
    return [*messages, {"role": "user", "content": f"{heard}\n\n<situation>{situation}</situation>"}]


class LLMError(Exception):
    pass


def _log_times(answer: dict) -> None:
    """Where the time went. A long "load": Ollama had thrown the model out of memory. A long "prompt": it reads
    slowly, usually because the model does not fit on the graphics card; `ollama ps` shows how much of it does."""
    load, prompt, reply = (answer.get(f"{part}_duration", 0) / 1e9 for part in ("load", "prompt_eval", "eval"))
    log.info("model: load %.1f s, prompt %.1f s (%s tokens), answer %.1f s (%s tokens)",
             load, prompt, answer.get("prompt_eval_count", "?"), reply, answer.get("eval_count", "?"))


class LLM:
    def __init__(self, settings: Settings):
        self.model = settings.llm_model
        self._http = httpx.Client(base_url=settings.ollama_url, timeout=httpx.Timeout(settings.llm_timeout_s, connect=2))

    def chat(self, messages: list[dict], tools: list[dict]) -> dict:
        """One reply: {"content": str, "tool_calls": [...]}."""
        body = {"model": self.model, "messages": messages, "tools": tools, "stream": False, "keep_alive": -1,
                "think": False,  # a robot that reasons for ten seconds before "turn left" is no use
                "options": {"temperature": 0.1, "num_ctx": 8192, "num_predict": 400}}
        try:
            response = self._http.post("/api/chat", json=body)
            if response.status_code >= 400:
                raise LLMError(f"Ollama: {response.text[:300]}")
            answer = response.json()
            message = answer["message"]
            _log_times(answer)
            # A model that repeats the block anyway must not have it read out loud.
            message["content"] = re.sub(r"(?s)<situation>.*?(</situation>|$)", "", message.get("content") or "").strip()
            return message
        except (httpx.HTTPError, ValueError, KeyError) as error:
            raise LLMError(f"Ollama: {type(error).__name__}: {error}") from error

    def warm_up(self) -> None:
        self.chat([{"role": "user", "content": "hi"}], [])
