"""The robot's calls to the Mac: questions about pictures."""

from __future__ import annotations

import httpx

from ..auth import HEADER
from ..config import Settings
from .context import BrainError


class BrainClient:
    def __init__(self, settings: Settings):
        self._http = httpx.Client(base_url=settings.brain_url, headers={HEADER: settings.token},
                                  timeout=httpx.Timeout(45, connect=3))

    def _post(self, path: str, jpeg: bytes, fields: dict, key: str = "vision_down") -> dict:
        try:
            response = self._http.post(path, files={"image": ("frame.jpg", jpeg, "image/jpeg")}, data=fields)
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise BrainError(f"{path}: {type(error).__name__}: {error}", key) from error

    def see(self, jpeg: bytes, camera: str) -> list[dict]:
        return self._post("/vision/see", jpeg, {"camera": camera})["objects"]

    def read_codes(self, jpeg: bytes, camera: str) -> list[dict]:
        return self._post("/vision/codes", jpeg, {"camera": camera}, "qr_down")["codes"]

    def save_photo(self, jpeg: bytes, camera: str) -> str:
        return self._post("/photos", jpeg, {"camera": camera})["path"]
