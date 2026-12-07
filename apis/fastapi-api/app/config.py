import os


def _required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"missing environment variable {name}")
    return value


# All settings come from the environment (.env via docker compose).
POOL_MAX = int(os.environ.get("PG_POOL_MAX", "10"))
DATABASE_URL = _required("DATABASE_URL")
JWT_SECRET = _required("JWT_SECRET")
JWT_EXPIRES_SECONDS = int(os.environ.get("JWT_EXPIRES_SECONDS", "3600"))
SEED_PASSWORD_HASH = _required("SEED_PASSWORD_HASH")
