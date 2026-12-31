"""The server on the MacBook. It hears, understands, sees and remembers."""

from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from ..auth import require_token
from ..config import Settings
from ..db import Database, new_id
from ..registry import ArgumentError, all_functions
from ..robot.hardware import CAMERAS
from .llm import LLM, LLMError
from .robot_link import RobotLink
from .stt import BadAudio, SpeechToText
from .thinker import Thinker
from .vision import QRLink, VisionError, VisionLink

log = logging.getLogger("sixbot.brain")
Camera = Literal[CAMERAS]
Image = Annotated[UploadFile, File()]


class Sentence(BaseModel):
    text: str = Field(max_length=1000)


class Phrase(BaseModel):
    phrase: str = Field(max_length=200)
    function: str
    args: dict = {}


class ObjectName(BaseModel):
    code: str = Field(min_length=1, max_length=500)
    name: str = Field(min_length=1, max_length=60)


class Switch(BaseModel):
    enabled: bool


class Detection(BaseModel):
    label: str = Field(min_length=1, max_length=60, pattern=r"\S")
    confidence: float = Field(ge=0, le=1)
    x: float = Field(ge=-1, le=1, description="centre of the object: -1 left edge, 1 right edge")


class Report(BaseModel):
    """Everything seen in one frame. Send an empty list when there is nothing in it."""

    objects: list[Detection] = Field(max_length=200)
    camera: Camera = "front"
    age_ms: float = Field(0, ge=0, description="time since the frame was taken")
    source: str = Field("detector", max_length=60)


def create_app(settings: Settings, *, llm=None, stt=None, vision_function=None, qr_function=None) -> FastAPI:
    db = Database(settings.data_dir / "sixbot.db")
    db.sync_functions(all_functions())
    db.prune_telemetry()
    robot = RobotLink(settings, db)
    llm = llm or LLM(settings)
    vision, qr = VisionLink(settings, db, vision_function), QRLink(settings, qr_function)
    thinker = Thinker(settings, db, robot, llm)
    speech = {"stt": stt}

    def warm_up() -> None:
        try:
            llm.warm_up()
        except LLMError as error:
            log.error("%s (simple phrases still work)", error)
        if speech["stt"] is None:
            log.info("loading speech to text (the first time it downloads the model)")
            try:
                speech["stt"] = SpeechToText(settings)
                log.info("speech to text is ready")
            except Exception as error:
                log.error("speech to text is off: %s", error)

    @asynccontextmanager
    async def lifespan(app):
        listening = asyncio.create_task(robot.listen())
        loading = asyncio.create_task(asyncio.to_thread(warm_up))
        yield
        listening.cancel()
        await asyncio.gather(listening, loading, return_exceptions=True)
        db.close()

    app = FastAPI(title="sixbot brain", lifespan=lifespan)
    app.state.db, app.state.robot = db, robot
    private = [Depends(require_token(settings.token))]

    @app.get("/health")
    def health():
        return {"ok": True, "robot": robot.connected, "speech": speech["stt"] is not None}

    # ----------------------------------------------------------- commands

    @app.post("/text", dependencies=private)
    def text(body: Sentence):
        """A typed command."""
        return thinker.handle(body.text)

    @app.post("/voice", dependencies=private)
    def voice(audio: Annotated[UploadFile, File()]):
        """A spoken command: WAV, 16 kHz, 16 bit."""
        if speech["stt"] is None:
            raise HTTPException(503, "speech to text is not ready")
        started = time.perf_counter()
        try:
            heard = speech["stt"].transcribe(audio.file.read())
        except BadAudio as error:
            raise HTTPException(400, str(error)) from error
        return thinker.handle(heard, "voice", int((time.perf_counter() - started) * 1000))

    @app.post("/stop", dependencies=private)
    def stop():
        if not thinker.stop():
            raise HTTPException(502, "the robot is not reachable")
        return {"ok": True}

    # ------------------------------------------------------------- vision

    @app.post("/vision/see", dependencies=private)
    def see(image: Image, camera: Annotated[Camera, Form()] = "front"):
        """The robot asks what is in front of its camera."""
        try:
            return {"objects": vision.see(image.file.read(), camera)}
        except VisionError as error:
            log.error("%s", error)
            raise HTTPException(502, str(error)) from error

    @app.post("/vision/codes", dependencies=private)
    def codes(image: Image, camera: Annotated[Camera, Form()] = "front"):
        """QR codes in the picture, with the names people gave them."""
        try:
            found = qr.read(image.file.read())
        except VisionError as error:
            log.error("%s", error)
            raise HTTPException(502, str(error)) from error
        names = {o["code"]: o["name"] for o in db.objects()}
        for code in found:
            code["name"] = names.get(code["code"])
            if code["name"]:
                db.add_detection(label=code["name"], confidence=1, x=code["x"], camera=camera, source="qr")
        return {"codes": found}

    @app.get("/objects", dependencies=private)
    def objects():
        return db.objects()

    @app.post("/objects", dependencies=private)
    def name_object(body: ObjectName):
        """Give the object with this QR code a name that people can say."""
        try:
            db.name_object(body.code, body.name)
        except ValueError as error:
            raise HTTPException(409, str(error)) from error
        return {"ok": True}

    @app.delete("/objects", dependencies=private)
    def forget_object(code: str):
        if not db.forget_object(code):
            raise HTTPException(404, "no such code")
        return {"ok": True}

    @app.post("/detections", dependencies=private)
    def report(body: Report):
        """The team's video recognition reports each frame here, if it runs on its own."""
        vision.report([found.model_dump() for found in body.objects], body.camera, body.age_ms, body.source)
        return {"ok": True}

    @app.get("/detections", dependencies=private)
    def detections(seconds: float = 30):
        return db.recent_detections(seconds)

    @app.post("/photos", dependencies=private)
    def photo(image: Image, camera: Annotated[Camera, Form()] = "front"):
        path = Path("photos") / f"{time.strftime('%Y%m%d-%H%M%S')}-{new_id()[:6]}.jpg"
        (settings.data_dir / "photos").mkdir(parents=True, exist_ok=True)
        (settings.data_dir / path).write_bytes(image.file.read())
        db.add_photo(camera, path.as_posix())
        return {"path": path.as_posix()}

    # ---------------------------------------------------------- catalogue

    @app.get("/functions", dependencies=private)
    def functions():
        return db.functions()

    @app.patch("/functions/{name}", dependencies=private)
    def switch(name: str, body: Switch):
        """Switch a function off, or on again. Kept after a restart."""
        if not db.set_enabled(name, body.enabled):
            raise HTTPException(404, "no such function")
        return {"ok": True}

    @app.get("/phrases", dependencies=private)
    def phrases():
        return db.phrases()

    @app.post("/phrases", dependencies=private)
    def add_phrase(body: Phrase):
        """Teach a sentence that runs a function at once, without the LLM."""
        function = all_functions().get(body.function)
        if function is None:
            raise HTTPException(404, "no such function")
        try:
            function.clean_args(body.args)
            return {"phrase": db.add_phrase(body.phrase, body.function, body.args)}
        except (ArgumentError, ValueError) as error:
            raise HTTPException(422, str(error)) from error

    # ------------------------------------------------------------ history

    @app.get("/commands", dependencies=private)
    def commands(limit: int = 20):
        return db.recent_commands(limit)

    @app.get("/actions", dependencies=private)
    def actions(limit: int = 20):
        """The last function calls and how they ended."""
        return db.recent_actions(limit)

    @app.get("/events", dependencies=private)
    def events(limit: int = 20):
        return db.recent_events(limit)

    return app
