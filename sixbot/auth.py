"""The shared token both servers ask for."""

import hmac

from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader

HEADER = "X-Sixbot-Token"


def token_matches(expected: str, given: str | None) -> bool:
    return not expected or hmac.compare_digest(expected.encode(), (given or "").encode())


def require_token(expected: str):
    """A FastAPI dependency. APIKeyHeader also adds the "Authorize" button to /docs."""

    def check(given: str | None = Security(APIKeyHeader(name=HEADER, auto_error=False))) -> None:
        if not token_matches(expected, given):
            raise HTTPException(401, f"wrong or missing {HEADER}")

    return check
