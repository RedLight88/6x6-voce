"""The function catalogue: one declaration per robot function.

`@robot_function` turns a plain Python function into everything the rest of the
system needs: the tool the LLM sees, the argument checks, the row in the
database and the voice phrases. Nothing has to be declared twice.
"""

from __future__ import annotations

import inspect
import math
import typing
from dataclasses import dataclass, field
from typing import Annotated, Any, Callable, Literal


class ArgumentError(ValueError):
    """An argument that cannot be made safe by clamping or by a default."""


class NotAvailable(ArgumentError):
    """A choice the robot understands but does not have. `key` names the sentence that says so."""

    def __init__(self, message: str, key: str):
        super().__init__(message)
        self.key = key


@dataclass(frozen=True)
class Num:
    """Allowed range of a number. Values outside it are clamped, not refused."""

    low: float
    high: float
    description: str = ""


@dataclass(frozen=True)
class Text:
    description: str = ""
    max_length: int = 300


@dataclass(frozen=True)
class Only:
    """The choices that exist on this robot. The LLM is told about no others; asked for one, the robot says `key`."""

    offered: tuple[str, ...]
    key: str


@dataclass(frozen=True)
class Param:
    name: str
    kind: Literal["number", "integer", "boolean", "string"]
    description: str = ""
    choices: tuple[str, ...] = ()
    only: Only | None = None
    low: float | None = None
    high: float | None = None
    max_length: int = 300
    default: Any = None
    required: bool = False

    def schema(self) -> dict:
        out: dict[str, Any] = {"type": self.kind}
        notes = [self.description] if self.description else []
        if self.choices:
            out["enum"] = list(self.only.offered if self.only else self.choices)
        if self.low is not None:
            out["minimum"], out["maximum"] = self.low, self.high
            notes.append(f"{self.low:g} to {self.high:g}.")
        if not self.required and self.default not in (None, ""):
            notes.append(f"Default {self.default}.")
        if notes:
            out["description"] = " ".join(notes)
        return out

    def clean(self, value: Any) -> Any:
        if self.kind == "boolean":
            if isinstance(value, str):
                word = value.strip().lower()
                if word in ("true", "1", "yes", "on", "da"):
                    return True
                if word in ("false", "0", "no", "off", "nu"):
                    return False
                raise ArgumentError(f"{self.name}: {value!r} is not true or false")
            if isinstance(value, (bool, int)):
                return bool(value)
            raise ArgumentError(f"{self.name}: {value!r} is not true or false")

        if self.kind in ("number", "integer"):
            try:
                number = float(value)
            except (TypeError, ValueError):
                raise ArgumentError(f"{self.name}: {value!r} is not a number") from None
            if not math.isfinite(number):
                raise ArgumentError(f"{self.name}: {value!r} is not a finite number")
            if self.low is not None:
                number = max(self.low, min(self.high, number))
            return round(number) if self.kind == "integer" else number

        text = str(value).strip()
        if self.choices:
            # Never guess here: a wrong direction is a robot driving the wrong way.
            if text.lower() not in self.choices:
                raise ArgumentError(f"{self.name}: {text!r} is not one of {list(self.choices)}")
            if self.only and text.lower() not in self.only.offered:
                raise NotAvailable(f"{self.name}: this robot has no {text.lower()!r}", self.only.key)
            return text.lower()
        return text[: self.max_length]


@dataclass(frozen=True)
class RobotFunction:
    name: str
    description: str
    category: str
    handler: Callable
    params: tuple[Param, ...]
    runs_on: Literal["robot", "brain"] = "robot"
    needs: tuple[str, ...] = ()
    max_seconds: float = 30.0
    moves: bool = False
    spoken: dict[str, str] = field(default_factory=dict)
    phrases: dict[str, dict] = field(default_factory=dict)

    def parameters_schema(self) -> dict:
        return {
            "type": "object",
            "properties": {p.name: p.schema() for p in self.params},
            "required": [p.name for p in self.params if p.required],
        }

    def tool(self) -> dict:
        """The function in the format Ollama expects in `tools`."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters_schema(),
            },
        }

    def clean_args(self, args: dict | None) -> dict:
        """Clamp numbers, convert types, fill defaults, drop invented arguments."""
        args = args or {}
        if not isinstance(args, dict):
            raise ArgumentError(f"{self.name}: arguments must be an object")
        out = {}
        for param in self.params:
            value = args.get(param.name)
            if value is None or value == "":
                if param.required:
                    raise ArgumentError(f"{self.name}: {param.name} is missing")
                out[param.name] = param.default
            else:
                out[param.name] = param.clean(value)
        return out


_functions: dict[str, RobotFunction] = {}


def robot_function(
    description: str,
    *,
    category: str,
    spoken: dict[str, str],
    phrases: dict[str, dict] | None = None,
    needs: tuple[str, ...] = (),
    runs_on: Literal["robot", "brain"] = "robot",
    max_seconds: float = 30.0,
    moves: bool = False,
):
    """Register a function the robot can be asked to do.

    description  what the LLM reads when it decides whether to call it (English)
    spoken       {"ro": ..., "en": ...}: how the robot names it for "what can you do?"
    phrases      whole sentences that run it at once, without the LLM -> its arguments
    needs        Hardware methods it uses. Until the team has written all of them,
                 the function stays switched off and the LLM is not told about it.
    max_seconds  it is cancelled and the motors stop after this long
    moves        True if it drives the wheels
    """

    def register(handler: Callable) -> Callable:
        name = handler.__name__
        if name in _functions:
            raise ValueError(f"robot function {name!r} is declared twice")
        function = RobotFunction(
            name=name,
            description=description,
            category=category,
            handler=handler,
            params=tuple(_params(handler)),
            runs_on=runs_on,
            needs=tuple(needs) + (("set_motors", "motion_block") if moves else ()),
            max_seconds=max_seconds,
            moves=moves,
            spoken=spoken,
            phrases=phrases or {},
        )
        for phrase, args in function.phrases.items():
            try:
                function.clean_args(args)  # a typo in a phrase fails at import, not on the robot
            except NotAvailable:
                pass  # kept on purpose: it answers with the sentence that says so
            if not phrase.strip():
                raise ValueError(f"{name}: empty phrase")
        _functions[name] = function
        return handler

    return register


def _params(handler: Callable) -> typing.Iterator[Param]:
    hints = typing.get_type_hints(handler, include_extras=True)
    for name, parameter in list(inspect.signature(handler).parameters.items())[1:]:  # [0] is ctx
        hint, notes = hints[name], ()
        if typing.get_origin(hint) is Annotated:
            hint, *notes = typing.get_args(hint)
        required = parameter.default is inspect.Parameter.empty
        common = {"name": name, "required": required, "default": None if required else parameter.default}
        num = next((n for n in notes if isinstance(n, Num)), None)
        text = next((n for n in notes if isinstance(n, Text)), Text())
        only = next((n for n in notes if isinstance(n, Only)), None)
        if typing.get_origin(hint) is Literal:
            yield Param(kind="string", choices=typing.get_args(hint), only=only, description=text.description, **common)
        elif hint is bool:
            yield Param(kind="boolean", description=text.description, **common)
        elif hint in (int, float):
            if num is None:
                raise TypeError(f"{handler.__name__}.{name}: a number needs Num(low, high)")
            yield Param(kind="integer" if hint is int else "number", description=num.description,
                        low=num.low, high=num.high, **common)
        elif hint is str:
            yield Param(kind="string", description=text.description, max_length=text.max_length, **common)
        else:
            raise TypeError(f"{handler.__name__}.{name}: unsupported type {hint!r}")


def all_functions() -> dict[str, RobotFunction]:
    from . import functions  # noqa: F401  importing the package registers everything

    return dict(_functions)
