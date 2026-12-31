"""python -m sixbot robot | brain | voice | chat | functions | bench | token"""

from __future__ import annotations

import argparse
import logging
import secrets
import sys

from .config import check_exposure, get_settings


def robot(args) -> None:
    import uvicorn

    from .robot.brain_client import BrainClient
    from .robot.executor import Executor
    from .robot.server import create_app
    from .robot.speaker import make_speaker

    settings = get_settings()
    check_exposure(settings.robot_host, settings.token)
    executor = Executor(_hardware(args.sim, settings), settings, BrainClient(settings), make_speaker(settings.piper_voice))
    # Short pings: this is how the robot notices within seconds that the Mac is gone.
    uvicorn.run(create_app(executor, settings), host=settings.robot_host, port=settings.robot_port,
                ws_ping_interval=2, ws_ping_timeout=3, log_level="warning")


def _hardware(sim: bool, settings):
    if sim:
        from .robot.sim import SimHardware
        return SimHardware(speed_mps=settings.max_speed_mps, fov_deg=settings.camera_fov_deg,
                           qr_size_cm=settings.qr_size_cm)
    from .robot.real import RealHardware
    return RealHardware(settings)


def brain(args) -> None:
    import uvicorn

    from .brain.server import create_app

    settings = get_settings()
    if args.sim:
        settings = settings.model_copy(update={"vision_function": "sixbot.brain.vision:sim_camera",
                                               "qr_function": "sixbot.brain.vision:sim_qr"})
    check_exposure(settings.brain_host, settings.token)
    uvicorn.run(create_app(settings), host=settings.brain_host, port=settings.brain_port, log_level="warning")


def voice(args) -> None:
    from .voice.listen import run

    run(get_settings(), press_enter=args.enter)


def chat(args) -> None:
    """Type commands instead of speaking them."""
    import httpx

    from .auth import HEADER

    settings = get_settings()
    http = httpx.Client(base_url=settings.brain_url, headers={HEADER: settings.token}, timeout=settings.llm_timeout_s + 10)
    while True:
        try:
            sentence = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if not sentence:
            continue
        try:
            response = http.post("/text", json={"text": sentence})
            response.raise_for_status()
        except httpx.HTTPError as error:
            print(f"  {error}")
            continue
        reply = response.json()
        print(f"  {reply['say']}   [{reply['via']}, {reply['ms']} ms]")
        for action in reply["actions"]:
            print(f"    {action['name']} {action['args']}  {action['status']}")


def functions(args) -> None:
    """Which functions work on this hardware, and what the others wait for."""
    from .registry import all_functions
    from .robot.hardware import missing_methods

    hardware = _hardware(args.sim, get_settings())
    for f in all_functions().values():
        missing = missing_methods(hardware, f.needs) if f.runs_on == "robot" else []
        print(f"{'waiting' if missing else 'ready':8} {f.name:16} " +
              ("needs " + ", ".join(missing) if missing else f.spoken["ro"]))


def bench(args) -> None:
    from .brain.bench import run

    run(args.models or [get_settings().llm_model])


def token(args) -> None:
    print(f"SIXBOT_TOKEN={secrets.token_hex(24)}")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Romanian letters on a Windows console
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(prog="python -m sixbot")
    commands = parser.add_subparsers(required=True)
    for run, about, sim in (
            (robot, "server on the Raspberry Pi", "simulated robot, no hardware"),
            (brain, "server on the MacBook", "read the simulated camera"),
            (voice, "listen to the microphone", None),
            (chat, "type commands to the brain", None),
            (functions, "list the functions and what they wait for", "for the simulated robot"),
            (bench, "test language models with robot commands", None),
            (token, "make a shared token", None)):
        command = commands.add_parser(run.__name__, help=about)
        command.set_defaults(run=run)
        if sim:
            command.add_argument("--sim", action="store_true", help=sim)
        if run is voice:
            command.add_argument("--enter", action="store_true", help="press Enter instead of saying the wake word")
        if run is bench:
            command.add_argument("models", nargs="*")
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
