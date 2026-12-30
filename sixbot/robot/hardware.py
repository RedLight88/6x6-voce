"""What the hardware team writes: one class with these methods.

Subclass `Hardware` and write the methods one at a time. Each robot function
lists the methods it needs, so it switches itself on as soon as they all exist
and the LLM never hears about a function that cannot run yet.

Rules for every method:
- It may be called from any thread.
- Reading methods return at once (a few ms) with the latest value. Read slow
  sensors in your own thread and return what you have.
- A sensor that gives no valid reading returns None. Never return an old or
  made-up number: None makes the robot stop, a wrong number makes it crash.
"""

from __future__ import annotations

from typing import Literal

Direction = Literal["forward", "backward"]
GripperState = Literal["empty", "holding", "moving"]


class Hardware:
    # ------------------------------------------------------------- motors

    def set_motors(self, left: float, right: float) -> None:
        """Power for the three left and the three right wheels, -1.0 (back) to 1.0 (forward).

        Called up to 50 times a second while driving. (0, 0) must stop the wheels
        within about 50 ms. The firmware must also stop them by itself when no
        command arrives for half a second: a crashed Raspberry Pi cannot send a stop.
        """
        raise NotImplementedError

    def motion_block(self) -> str | None:
        """Why driving is not allowed right now, or None when it is.

        Return a short reason for: E-STOP pressed, motors not armed, remote
        control in manual mode, Arduino not answering.
        """
        raise NotImplementedError

    # ------------------------------------------------------------ sensors

    def distance_cm(self, direction: Direction) -> float | None:
        """Free space in that direction, in centimetres (ultrasonic or LiDAR)."""
        raise NotImplementedError

    def heading_deg(self) -> float | None:
        """Where the robot faces, 0 to 360, growing clockwise (to the right). From the IMU."""
        raise NotImplementedError

    def odometry_m(self) -> tuple[float, float] | None:
        """Metres rolled by the left and the right side since start. Backward counts down."""
        raise NotImplementedError

    def battery(self) -> dict | None:
        """{"volts": 12.9, "amps": 3.1} from the INA226."""
        raise NotImplementedError

    # ------------------------------------------------------- camera, extras

    def camera_jpeg(self, camera: Literal["front", "rear"]) -> bytes:
        """One current frame as JPEG. Raise an exception if the camera fails.

        Agree on the size with whoever reads the QR codes: in small pictures they can be read only from very near.
        """
        raise NotImplementedError

    def set_lights(self, on: bool) -> None:
        raise NotImplementedError

    # ------------------------------------------------------------ gripper
    # Whatever lifts the object: claw, arm or fork.

    def gripper_move(self, action: Literal["grab", "release"]) -> None:
        """Start the whole movement and return at once.

        grab: close on the object in front, then lift it. release: lower it, then let go.
        """
        raise NotImplementedError

    def gripper_state(self) -> GripperState:
        """"moving" until the movement ends, then "holding" only if there really is something in
        the gripper (switch, motor current), otherwise "empty"."""
        raise NotImplementedError

    def gripper_stop(self) -> None:
        """Freeze where it is, without dropping the object. Also called when nothing is moving."""
        raise NotImplementedError

    def close(self) -> None:
        """Release pins, ports and threads. Called once, when the server stops."""


def has_method(hardware: Hardware, name: str) -> bool:
    """True once the team has replaced the empty method from `Hardware`."""
    return getattr(type(hardware), name) is not getattr(Hardware, name)


def missing_methods(hardware: Hardware, needs: tuple[str, ...]) -> list[str]:
    return [name for name in needs if not has_method(hardware, name)]


def snapshot(hardware: Hardware) -> dict:
    """Sensor readings as the LLM sees them. Names carry the unit; unknown values are left out."""
    readings = {}

    def read(key, method, *args):
        if has_method(hardware, method):
            try:
                value = getattr(hardware, method)(*args)
            except Exception as error:  # one broken sensor must not hide the others
                readings[f"{key}_error"] = str(error)[:100]
                return
            if value is not None:
                readings[key] = round(value, 1) if isinstance(value, float) else value

    read("front_cm", "distance_cm", "forward")
    read("rear_cm", "distance_cm", "backward")
    read("heading_deg", "heading_deg")
    read("battery", "battery")
    read("motion_blocked_by", "motion_block")
    read("gripper", "gripper_state")
    battery = readings.pop("battery", None) or {}
    readings.update({f"battery_{key}": round(value, 1) for key, value in battery.items()})
    return readings
