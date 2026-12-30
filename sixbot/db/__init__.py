"""The brain's database. Every SQL statement in the project is in this file."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
import unicodedata
import uuid
from pathlib import Path

from ..registry import RobotFunction

SCHEMA = Path(__file__).with_name("schema.sql")
TELEMETRY_DAYS = 14


def normalize(text: str) -> str:
    """'Mergi înainte!' -> 'mergi inainte', so a phrase matches however it was written."""
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", text).split())


def new_id() -> str:
    return uuid.uuid4().hex


class Database:
    """One connection, one lock: safe to use from any thread."""

    def __init__(self, path: str | Path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(SCHEMA.read_text(encoding="utf-8"))

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _write(self, sql: str, values: tuple = ()) -> int:
        with self._lock, self._db:
            return self._db.execute(sql, values).rowcount

    def _rows(self, sql: str, values: tuple = ()) -> list[dict]:
        with self._lock:
            return [_decode(row) for row in self._db.execute(sql, values)]

    # ---------------------------------------------------------- functions

    def sync_functions(self, functions: dict[str, RobotFunction]) -> None:
        """Make the tables match the code. Keeps `enabled` and phrases added by people."""
        with self._lock, self._db:
            for f in functions.values():
                self._db.execute(
                    """INSERT INTO functions (name, category, description, spoken, parameters, needs,
                                              runs_on, max_seconds, available)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(name) DO UPDATE SET
                           category = excluded.category, description = excluded.description,
                           spoken = excluded.spoken, parameters = excluded.parameters,
                           needs = excluded.needs, runs_on = excluded.runs_on,
                           max_seconds = excluded.max_seconds""",
                    (f.name, f.category, f.description, _json(f.spoken), _json(f.parameters_schema()),
                     _json(f.needs), f.runs_on, f.max_seconds, int(f.runs_on == "brain")))
            marks = ",".join("?" * len(functions))
            self._db.execute(f"DELETE FROM functions WHERE name NOT IN ({marks})", tuple(functions))
            self._db.execute("DELETE FROM phrases WHERE source = 'code'")
            for f in functions.values():
                for phrase, args in f.phrases.items():
                    # OR IGNORE: a phrase somebody changed by hand wins over the one in the code.
                    self._db.execute("INSERT OR IGNORE INTO phrases VALUES (?, ?, ?, 'code')",
                                     (normalize(phrase), f.name, _json(args)))

    def set_availability(self, missing: dict[str, list[str]]) -> None:
        """`missing` comes from the robot: function name -> hardware methods not written yet."""
        with self._lock, self._db:
            for name, methods in missing.items():
                self._db.execute(
                    "UPDATE functions SET available = ?, missing = ? WHERE name = ? AND runs_on = 'robot'",
                    (int(not methods), _json(methods), name))

    def set_enabled(self, name: str, enabled: bool) -> bool:
        return self._write("UPDATE functions SET enabled = ? WHERE name = ?", (int(enabled), name)) > 0

    def functions(self, usable_only: bool = False) -> list[dict]:
        where = "WHERE enabled = 1 AND available = 1" if usable_only else ""
        return self._rows(f"SELECT * FROM functions {where} ORDER BY rowid")

    # ------------------------------------------------------------ phrases

    def add_phrase(self, phrase: str, function: str, args: dict) -> str:
        key = normalize(phrase)
        if not key:
            raise ValueError("empty phrase")
        self._write("INSERT OR REPLACE INTO phrases VALUES (?, ?, ?, 'user')", (key, function, _json(args)))
        return key

    def find_phrase(self, text: str) -> dict | None:
        rows = self._rows("SELECT * FROM phrases WHERE phrase = ?", (normalize(text),))
        return rows[0] if rows else None

    def phrases(self) -> list[dict]:
        return self._rows("SELECT * FROM phrases ORDER BY function, phrase")

    # ------------------------------------------------ commands and actions

    def add_command(self, *, command_id: str, source: str, heard: str, say: str, via: str, ms: int,
                    stt_ms: int | None, state: dict, actions: list[dict]) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO commands (id, at, source, heard, say, via, stt_ms, ms, state) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (command_id, time.time(), source, heard, say, via, stt_ms, ms, _json(state)))
            for position, action in enumerate(actions):
                self._db.execute(
                    "INSERT INTO actions (id, command_id, position, function, args, status, result, error) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (action["id"], command_id, position, action["name"], _json(action["args"]),
                     action.get("status", "queued"), action.get("result"), action.get("error")))

    def start_action(self, action_id: str, at: float) -> None:
        self._write("UPDATE actions SET status = 'running', started_at = ? WHERE id = ? AND status = 'queued'",
                    (at, action_id))

    def finish_action(self, action_id: str, status: str, at: float,
                      result: str | None = None, error: str | None = None) -> None:
        self._write("UPDATE actions SET status = ?, finished_at = ?, result = ?, error = ? WHERE id = ?",
                    (status, at, result, error, action_id))

    def fail_unfinished(self, error: str) -> int:
        """After a lost connection nobody will report on these any more."""
        return self._write("UPDATE actions SET status = 'failed', error = ?, finished_at = ? "
                           "WHERE status IN ('queued', 'running')", (error, time.time()))

    def recent_actions(self, limit: int = 20) -> list[dict]:
        return self._rows("SELECT a.*, c.heard, c.at FROM actions a JOIN commands c ON c.id = a.command_id "
                          "ORDER BY c.at DESC, a.position DESC LIMIT ?", (limit,))

    def recent_commands(self, limit: int = 20) -> list[dict]:
        return self._rows("SELECT * FROM commands ORDER BY at DESC LIMIT ?", (limit,))

    # ------------------------------------------------------------- vision

    def add_detection(self, *, label: str, confidence: float, x: float, camera: str, source: str) -> None:
        self._write("INSERT INTO detections (at, label, confidence, x, camera, source) VALUES (?, ?, ?, ?, ?, ?)",
                    (time.time(), normalize(label), confidence, x, camera, source))

    def last_seen(self, label: str) -> dict | None:
        rows = self._rows("SELECT * FROM detections WHERE label = ? ORDER BY at DESC LIMIT 1", (normalize(label),))
        return rows[0] if rows else None

    def recent_detections(self, seconds: float = 30, limit: int = 10) -> list[dict]:
        """The newest sighting of each label."""
        return self._rows("SELECT *, MAX(at) AS newest FROM detections WHERE at > ? GROUP BY label "
                          "ORDER BY newest DESC LIMIT ?", (time.time() - seconds, limit))

    def name_object(self, code: str, name: str) -> None:
        """Raises ValueError if another code already has that name."""
        key = normalize(name)
        if not key:
            raise ValueError("empty name")
        try:
            self._write("INSERT INTO objects VALUES (?, ?, ?) ON CONFLICT(code) DO UPDATE SET "
                        "name = excluded.name, name_key = excluded.name_key", (code, name.strip(), key))
        except sqlite3.IntegrityError:
            raise ValueError(f"another code is already called {name!r}") from None

    def forget_object(self, code: str) -> bool:
        return self._write("DELETE FROM objects WHERE code = ?", (code,)) > 0

    def objects(self) -> list[dict]:
        return self._rows("SELECT code, name FROM objects ORDER BY name")

    def add_photo(self, camera: str, path: str) -> None:
        self._write("INSERT INTO photos (at, camera, path) VALUES (?, ?, ?)", (time.time(), camera, path))

    # -------------------------------------------------- telemetry, events

    def add_telemetry(self, at: float, state: dict) -> None:
        self._write("INSERT INTO telemetry VALUES (?, ?)", (at, _json(state)))

    def prune_telemetry(self) -> None:
        self._write("DELETE FROM telemetry WHERE at < ?", (time.time() - TELEMETRY_DAYS * 86400,))

    def add_event(self, kind: str, data: dict, at: float | None = None) -> None:
        self._write("INSERT INTO events (at, kind, data) VALUES (?, ?, ?)", (at or time.time(), kind, _json(data)))

    def get_meta(self, key: str, default: str = "") -> str:
        rows = self._rows("SELECT value FROM meta WHERE key = ?", (key,))
        return rows[0]["value"] if rows else default

    def set_meta(self, key: str, value: str) -> None:
        self._write("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))

    def recent_events(self, limit: int = 20) -> list[dict]:
        return self._rows("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))


_JSON_COLUMNS = {"spoken", "parameters", "needs", "missing", "args", "state", "data"}


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def _decode(row: sqlite3.Row) -> dict:
    return {key: json.loads(row[key]) if key in _JSON_COLUMNS and row[key] is not None else row[key]
            for key in row.keys()}
