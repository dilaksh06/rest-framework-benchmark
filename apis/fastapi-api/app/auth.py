import re
import time

import jwt
from fastapi import Header

from . import config
from .errors import ApiError

_POSITIVE_INT = re.compile(r"[1-9][0-9]{0,9}")


def create_token(user_id: int) -> str:
    now = int(time.time())
    payload = {"sub": str(user_id), "iat": now, "exp": now + config.JWT_EXPIRES_SECONDS}
    return jwt.encode(payload, config.JWT_SECRET, algorithm="HS256")


async def current_user_id(authorization: str | None = Header(default=None)) -> int:
    """Dependency for GET /me: "Authorization: Bearer <JWT>", HS256 only."""
    if authorization is None or not authorization.startswith("Bearer "):
        raise ApiError(401, "unauthorized")
    try:
        payload = jwt.decode(authorization[7:], config.JWT_SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise ApiError(401, "unauthorized")
    sub = payload.get("sub")
    if not isinstance(sub, str) or not _POSITIVE_INT.fullmatch(sub) or int(sub) > 2147483647:
        raise ApiError(401, "unauthorized")
    return int(sub)
