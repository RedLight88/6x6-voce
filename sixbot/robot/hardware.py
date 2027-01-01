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
Camera = Literal["front", "rear"]
CAMERAS: tuple[str, ...] = ("front",)  # the ones the robot really has; everything that offers a camera reads this
GripperState = Literal["empty", "holding", "moving"]


class Hardware:
    # ------------------------------------------------------------- motors

    def set_motors(self, left: float, right: float) -> None:
        """Speed of the left side and of the right side, -1.0 (back) to 1.0 (forward).

        1.0 is `max_speed_mps` from config.py, in metres per second: the hoverboard
        boards take speeds, not power. Each side has two driven wheels, front and
        rear; the middle ones roll freely.

        Called up to 50 times a second while driving. (0, 0) must stop the wheels
        within about 50 ms. The firmware must also stop them by itself when no
        command arrives for half a second: a crashed Raspberry Pi cannot send a stop.
        Nothing on the way may repeat the last speed on its own.
        """
        raise NotImplementedError

    def motion_block(self) -> str | None:
        """Why driving is not allowed right now, or None when it is.

        The robot says the reason out loud, so return a few words in its language, for:
        - E-STOP pressed ("butonul de urgență e apăsat")
        - hoverboard boards switched off ("plăcile motoarelor sunt stinse"): after an
          E-STOP they stay off until somebody presses their buttons
        - a person driving with the PS5 controller ("cineva conduce cu telecomanda")
        - Arduino not answering ("Arduino nu răspunde")
        """
        raise NotImplementedError

    # ------------------------------------------------------------ sensors

    def distance_cm(self, direction: Direction) -> float | None:
        """Free space in that direction, in centimetres, from the ultrasonic sensors and the LiDAR.

        Measured from the outer edge of the robot, not from the sensor: the LiDAR sits
        well inside it. Return the nearer of the two. The LiDAR sees neither low
        objects nor a strip of about 11 degrees straight behind; there only the
        ultrasonic sensors count, so without a valid reading from them return None. (An echo
        that does not come because nothing is near is free space, not a broken sensor.)
        """
        raise NotImplementedError

    def turn_clearance_cm(self) -> float | None:
        """From the centre of the robot to the nearest thing around it, in any direction.

        From the LiDAR, moved from its own position to the centre. A turn on the spot needs
        more than `turn_radius_cm`, and None means no turning. Until this is written the robot
        does not turn on the spot at all. It cannot know about low objects or the strip behind.
        """
        raise NotImplementedError

    def heading_deg(self) -> float | None:
        """Where the robot faces, 0 to 360, growing clockwise (to the right). From the BNO055.

        ROS counts the other way: yaw grows to the left. Convert in real.py, and only
        there: heading = -yaw_in_degrees % 360.
        """
        raise NotImplementedError

    def odometry_m(self) -> tuple[float, float] | None:
        """Metres rolled by the left and the right side since start, from the Hall sensors in the motors.
        Backward counts down."""
        raise NotImplementedError

    def battery(self) -> dict | None:
        """{"volts": 25.6, "amps": 3.1} from the INA226. The 24 V battery is between 20 and 29.2 V."""
        raise NotImplementedError

    # ------------------------------------------------------- camera, extras

    def camera_jpeg(self, camera: Camera) -> bytes:
        """One current frame as JPEG. Raise an exception if the camera fails. Asked only for a camera in CAMERAS.

        Agree on the size with whoever reads the QR codes: in small pictures they can be read only from very near.
        """
        raise NotImplementedError

    def set_lights(self, on: bool) -> None:
        """Ask the vision module for light, or for no light. Do not switch the LEDs here: that module
        owns them, and decides by itself if it is dark enough and how strong they may be."""
        raise NotImplementedError

    # --------------------------------------------------------- navigation

    def explore_room(self, ctx, seconds: float, speed: float) -> None:
        """Drive around the room for that long. `speed` is a share of the maximum, `ctx` a Context.

        On the real robot this will call the navigation (Nav2). Until then leave it out, and
        `explore` stays switched off: wandering at random exists only in the simulator.
        Wait with ctx.sleep, and cancel your own navigation goal in a `finally`: it also covers
        an error, the time limit and a newer command, where cancel_navigation is not called.
        """
        raise NotImplementedError

    def cancel_navigation(self) -> None:
        """Optional: cancel the navigation goal, whoever sent it, and block the navigation until a new command.

        Called at every "stop", after the wheels were told to stop, also when nothing is navigating.
        Without it, twist_mux can hand the motors back to the navigation when the voice goes silent.
        Return at once: do not wait for the answer of Nav2. If it raises, the robot says that the
        navigation did not stop.
        """
        raise NotImplementedError

    # ------------------------------------------------------------ gripper
    # The robot has none. Without these three methods pick_up and put_down stay switched off.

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
