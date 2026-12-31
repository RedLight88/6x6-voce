"""The server on the robot. It carries out actions and reports what happens."""

from __future__ import annotations

import asyncio
import logging
import threading
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Response, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from ..auth import HEADER, require_token, token_matches
from ..config import Settings
from .executor import Executor
from .hardware import CAMERAS, has_method, snapshot

log = logging.getLogger("sixbot.robot")


class Action(BaseModel):
    id: str | None = None
    name: str
    args: dict = {}


class Actions(BaseModel):
    say: str = Field("", max_length=2000)
    actions: list[Action] = Field([], max_length=20)


def create_app(executor: Executor, settings: Settings) -> FastAPI:
    closing = threading.Event()
    brains: set[WebSocket] = set()

    def telemetry() -> None:
        while not closing.wait(settings.telemetry_every_s):
            executor.events.emit("telemetry", state=snapshot(executor.hardware))

    @asynccontextmanager
    async def lifespan(app):
        threading.Thread(target=telemetry, name="telemetry", daemon=True).start()
        yield
        closing.set()
        executor.close()

    app = FastAPI(title="sixbot robot", lifespan=lifespan)
    private = [Depends(require_token(settings.token))]

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/state", dependencies=private)
    def state():
        """Current sensor readings."""
        return {"busy": executor.busy, **snapshot(executor.hardware)}

    @app.get("/functions", dependencies=private)
    def functions():
        """Every function, with the hardware methods it still waits for."""
        return executor.missing()

    @app.post("/actions", dependencies=private)
    def actions(body: Actions):
        """Say something and run a list of actions. Replaces what is running."""
        executor.start([action.model_dump() for action in body.actions], body.say)
        return {"ok": True}

    @app.post("/stop", dependencies=private)
    def stop():
        executor.stop()
        return {"ok": True}

    @app.get("/camera/{camera}.jpg", dependencies=private)
    def camera(camera: str):
        """The current frame. The video recognition module reads its pictures here."""
        if camera not in CAMERAS:
            raise HTTPException(404, "no such camera, only: " + ", ".join(CAMERAS))
        if not has_method(executor.hardware, "camera_jpeg"):
            raise HTTPException(501, "camera_jpeg is not written yet")
        try:
            return Response(executor.hardware.camera_jpeg(camera), media_type="image/jpeg")
        except Exception as error:
            raise HTTPException(503, f"camera failed: {error}") from error

    @app.websocket("/events")
    async def events(socket: WebSocket, boot: str = "", since: int = 0):
        """Everything that happens, in batches. This connection is also the robot's
        proof that the Mac is there: when it drops during an action, the robot stops."""
        if not token_matches(settings.token, socket.headers.get(HEADER)):
            await socket.close(1008)
            return
        await socket.accept()
        brains.add(socket)
        sent = since if boot == executor.events.boot else 0

        async def send() -> None:
            nonlocal sent
            await socket.send_json({"boot": executor.events.boot, "missing": executor.missing()})
            while True:
                batch = executor.events.since(sent)
                if batch:
                    await socket.send_json({"events": batch})
                    sent = batch[-1]["seq"]
                await asyncio.sleep(0.05)

        sender = asyncio.create_task(send())
        try:
            while True:
                await socket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            sender.cancel()
            brains.discard(socket)
            if settings.stop_on_link_loss and not brains and executor.busy:
                log.warning("the Mac is gone: stopping")
                executor.events.emit("link_lost")
                await asyncio.to_thread(executor.stop)

    return app
