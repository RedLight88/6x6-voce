"""How often a model picks the right functions, and how fast. Moves nothing."""

from __future__ import annotations

import statistics
import time

from ..config import get_settings
from ..registry import ArgumentError, NotAvailable, all_functions
from .llm import LLM, LLMError, conversation

STATE = ("Sensors now: front_cm=84, rear_cm=210, battery_volts=25.6. "
         "Objects with a QR code, for pick_up: cutia cu scule, trusa medicală. Use exactly one of these names as a target")
CASES = [  # sentence, expected calls ("a|b" = either is fine), arguments that must match
    ("mergi înainte trei secunde", ["move"], {"direction": "forward", "seconds": 3}),
    ("dă-te puțin mai în spate", ["move|move_distance"], {"direction": "backward"}),
    ("mergi un metru în față", ["move_distance"], {"direction": "forward", "meters": 1}),
    ("rotește-te la dreapta 45 de grade", ["turn"], {"direction": "right", "degrees": 45}),
    ("mergi în față două secunde și apoi ia-o la stânga", ["move", "turn"], {}),
    ("caută o minge roșie prin jur", ["search_around"], {}),
    ("du-te până la scaun", ["approach"], {}),
    ("e cineva în spatele tău?", ["look"], {"camera": "rear"}),  # refused later: there is no rear camera
    ("ce vezi în fața ta acum?", ["look"], {}),
    ("ai văzut rucsacul meu?", ["last_seen"], {}),
    ("adu-mi te rog trusa medicală de jos", ["pick_up"], {"target": "trusa medicală"}),
    ("ridică cutia cu scule și apoi mergi înapoi un metru", ["pick_up", "move_distance"], {"target": "cutia cu scule"}),
    ("pune jos ce ai în gripper", ["put_down"], {}),
    ("cât de departe e peretele?", [], {}),
    ("care e capitala Franței?", [], {}),
    ("search around for a person", ["search_around"], {"target": "person"}),
    ("go forward slowly for two seconds", ["move"], {"direction": "forward", "seconds": 2}),
    ("switch your headlights on please", ["lights"], {"on": True}),
    ("how is your battery", [], {}),
    ("who are you", [], {}),
]


def run(models: list[str], cases: list = CASES) -> dict[str, int]:
    functions = all_functions()
    tools, scores = [f.tool() for f in functions.values()], {}
    for model in models:
        llm = LLM(get_settings().model_copy(update={"llm_model": model}))
        try:
            llm.warm_up()
        except LLMError as error:
            print(f"{model}: {error}")
            continue
        correct, times = 0, []
        for sentence, names, wanted in cases:
            started = time.perf_counter()
            try:
                reply = llm.chat(conversation([], STATE, sentence), tools)
            except LLMError as error:
                reply = {"content": str(error)}
            times.append(time.perf_counter() - started)
            calls = [c["function"] for c in reply.get("tool_calls") or []]
            ok = len(calls) == len(names) and all(c["name"] in n.split("|") for c, n in zip(calls, names))
            try:
                cleaned = [functions[c["name"]].clean_args(c.get("arguments")) for c in calls] if ok else []
                ok = ok and all(cleaned[0].get(k) == v for k, v in wanted.items())
            except NotAvailable:  # understood correctly; the robot is the one that says it has no such thing
                ok = all((calls[0].get("arguments") or {}).get(k) == v for k, v in wanted.items())
            except ArgumentError:
                ok = False
            correct += ok
            if not ok:
                got = [(c["name"], c.get("arguments")) for c in calls]
                print(f"  MISS {sentence!r}: wanted {names} {wanted or ''}, got {got} {reply.get('content', '')[:80]!r}")
        scores[model] = correct
        print(f"{model}: {correct}/{len(cases)} correct, median {statistics.median(times):.1f} s, "
              f"slowest {max(times):.1f} s")
    return scores
