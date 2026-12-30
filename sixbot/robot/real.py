"""The real robot. THE HARDWARE TEAM WORKS IN THIS FILE.

Move a method out of the comments, write it, restart: the functions that needed
it switch on. Check with `python -m sixbot functions`. What each method must do
is described in hardware.py.

Wiring, from the assembly clips:

  Raspberry Pi 5 -- USB (A-B cable) --> Arduino Mega
  Drivers BTS7960      left:  RPWM D23, LPWM D25, EN D44 (speed), IS A0 (current)
                       right: RPWM D27, LPWM D29, EN D45 (speed), IS A1 (current)
  Encoders (A, B)      FL D2 D22   ML D3 D24   RL D18 D26
                       FR D19 D28  MR D20 D30  RR D21 D32
  E-STOP               contact 2 on D48 to GND, normally closed: open = pressed
  Remote control       FlySky FS-iA6B, i-BUS on D17 (RX2); SWA = arm, SWB = manual mode
  INA226               I2C on the Pi, address 0x40, external shunt

The clips do not cover LiDAR, cameras, IMU, ultrasonic sensors or LED strips.
"""

from __future__ import annotations

from .hardware import Hardware


class RealHardware(Hardware):
    def __init__(self):
        # Open the serial port to the Arduino, the I2C bus and the cameras here.
        pass

    # def set_motors(self, left, right): ...
    # def motion_block(self): ...
    # def distance_cm(self, direction): ...
    # def heading_deg(self): ...
    # def odometry_m(self): ...
    # def battery(self): ...
    # def camera_jpeg(self, camera): ...
    # def set_lights(self, on): ...
    # def gripper_move(self, action): ...
    # def gripper_state(self): ...
    # def gripper_stop(self): ...
    # def close(self): ...
