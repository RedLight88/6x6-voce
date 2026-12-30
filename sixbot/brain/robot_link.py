"""The Mac's side of the connection to the robot."""

from __future__ import annotations

import asyncio
import json
import logging
from urllib.parse import urlencode

import httpx
import websockets

from ..auth import HEADER
from ..config import Settings
from ..db import Database

log = logging.getLogger("sixbot.brain")


class RobotLink:
    def __init__(self, settings: Settings, db: Database):
        self._db, self._headers = db, {HEADER: settings.token}
        self._ws_url = settings.robot_url.replace("http", "ws", 1) + "/events"
        self._http = httpx.Client(base_url=settings.robot_url, headers=self._headers,
                                  timeout=httpx.Timeout(3, connect=1.5))
        self.connected = False

    # ------------------------------------------- commands, from any thread

    def send(self, say: str, actions: list[dict]) -> bool:
        return self._post("/actions", {"say": say, "actions": actions})

    def stop(self) -> bool:
        return self._post("/stop", None)

    def _post(self, path: str, body: dict | None) -> bool:
        try:
            self._http.post(path, json=body).raise_for_status()
            return True
        except httpx.HTTPError as error:
            log.warning("robot %s: %s", path, error)
            return False

    def state(self) -> dict:
        try:
            response = self._http.get("/state")
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError):
            return {}

    # ------------------------------------------------------------- events

    async def listen(self) -> None:
        """Copies the robot's events into the database, for as long as the server runs."""
        while True:
            boot, seq = self._db.get_meta("robot_boot"), self._db.get_meta("robot_seq", "0")
            url = f"{self._ws_url}?{urlencode({'boot': boot, 'since': seq})}"
            try:
                async with websockets.connect(url, additional_headers=self._headers, open_timeout=3,
                                              ping_interval=2, ping_timeout=3, proxy=None) as socket:
                    async for message in socket:
                        self._receive(json.loads(message))
            except (OSError, asyncio.TimeoutError, websockets.WebSocketException) as error:
                if self.connected:
                    log.warning("lost the robot: %s", error)
            self.connected = False
            await asyncio.sleep(1)

    def _receive(self, message: dict) -> None:
        if "boot" in message:
            log.info("robot connected")
            self.connected = True
            self._db.set_availability(message["missing"])
            if message["boot"] != self._db.get_meta("robot_boot"):
                self._db.fail_unfinished("the robot restarted")
                self._db.set_meta("robot_boot", message["boot"])
                self._db.set_meta("robot_seq", "0")
            return
        for event in message["events"]:
            self._store(event["kind"], event["at"], event["data"])
        self._db.set_meta("robot_seq", str(message["events"][-1]["seq"]))

    def _store(self, kind: str, at: float, data: dict) -> None:
        if kind == "action_started" and data["id"]:
            self._db.start_action(data["id"], at)
        elif kind == "action_finished" and data["id"]:
            self._db.finish_action(data["id"], data["status"], at, data["result"], data["error"])
        elif kind == "telemetry":
            self._db.add_telemetry(at, data["state"])
        else:
            self._db.add_event(kind, data, at)
