"""The real robot. THE HARDWARE TEAM WORKS IN THIS FILE.

Move a method out of the comments, write it, restart: the functions that needed
it switch on. Check with `python -m sixbot functions`. What each method must do
is described in hardware.py.

How the robot is built:

  Motors        4 hoverboard wheels with the motor inside: front left, front right,
                rear left, rear right. The two in the middle roll freely.
  Commands      Raspberry Pi -- USB --> Arduino Mega --> 2 hoverboard boards.
                The boards take speeds, not power. Distance comes from the motors' Hall sensors.
  E-STOP        cuts the current of the motors; one contact goes to the Arduino, on D48.
                Normally closed: open means pressed, or a broken wire. Afterwards the boards stay off until somebody presses their buttons.
  Remote        PS5 controller, Bluetooth to the Pi
  Battery       24 V (25.6 V nominal, 20 to 29.2 V), measured with an INA226
  Camera        one, in front: Camera Module 3 Wide, 102 x 67 degrees, 46.5 cm above the
                floor, level. It sees the floor only from about 80 cm in front of the robot.
  LiDAR         360 degrees, about 38.5 cm above the floor. Blind to lower objects and to a
                strip of about 11 degrees straight behind.
  Ultrasonic    4: two in front, two behind
  IMU           BNO055
  Lights        4 LEDs in front, owned by the vision module
  Size          about 94 cm long, 48 cm wide over the wheels. Turning on the spot, the
                corners reach about 55 cm from the centre; it asks for 60.
  Gripper       none

The Pi runs ROS 2 Jazzy. ROS angles grow to the left, ours to the right: convert here.
"""

from __future__ import annotations

from ..config import Settings
from .hardware import Hardware


class RealHardware(Hardware):
    def __init__(self, settings: Settings):
        # set_motors(1.0) means this many metres per second.
        self.max_speed_mps = settings.max_speed_mps
        # Open the connections to the motors, the sensors and the camera here.

    # def set_motors(self, left, right): ...
    # def motion_block(self): ...
    # def distance_cm(self, direction): ...
    # def turn_clearance_cm(self): ...       # without it: no turn, no search_around
    # def heading_deg(self): ...             # optional
    # def odometry_m(self): ...              # optional
    # def battery(self): ...                 # optional
    # def camera_jpeg(self, camera): ...
    # def set_lights(self, on): ...
    # def explore_room(self, ctx, seconds, speed): ...   # when the navigation exists
    # def cancel_navigation(self): ...       # optional; called at every "stop"
    # def close(self): ...
