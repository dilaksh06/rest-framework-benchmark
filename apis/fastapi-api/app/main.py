import re
from contextlib import asynccontextmanager
from typing import Annotated

import asyncpg
import bcrypt
from fastapi import Depends, FastAPI
from starlette.concurrency import run_in_threadpool

from . import config, db, errors
from .auth import create_token, current_user_id
from .errors import ApiError
from .models import CreateUser, Login, Token, User, UserPage
from .queries import Q1_GET_USER, Q2_LIST_USERS, Q3_INSERT_USER, Q4_LOGIN

PAGE_SIZE = 50
_POSITIVE_INT = re.compile(r"[1-9][0-9]{0,9}")


def parse_positive_int(value: str, message: str) -> int:
    """Digits only, 1..2147483647 (PostgreSQL integer); otherwise 400."""
    if not _POSITIVE_INT.fullmatch(value) or int(value) > 2147483647:
        raise ApiError(400, message)
    return int(value)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.open_pool()
    yield
    await db.close_pool()


# No OpenAPI/docs routes: only the six contract endpoints exist.
app = FastAPI(lifespan=lifespan, openapi_url=None, docs_url=None, redoc_url=None)
errors.install(app)

Pool = Annotated[asyncpg.Pool, Depends(db.get_pool)]


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/users/{user_id}", response_model=User)
async def get_user(user_id: str, pool: Pool):
    uid = parse_positive_int(user_id, "invalid id")
    row = await pool.fetchrow(Q1_GET_USER, uid)
    if row is None:
        raise ApiError(404, "user not found")
    return dict(row)


@app.get("/users", response_model=UserPage)
async def list_users(pool: Pool, page: str | None = None):
    p = 1 if page is None else parse_positive_int(page, "invalid page")
    rows = await pool.fetch(Q2_LIST_USERS, PAGE_SIZE, (p - 1) * PAGE_SIZE)
    return {"page": p, "limit": PAGE_SIZE, "data": [dict(r) for r in rows]}


@app.post("/users", status_code=201, response_model=User)
async def create_user(body: CreateUser, pool: Pool):
    try:
        row = await pool.fetchrow(Q3_INSERT_USER, body.name, body.email, body.age, config.SEED_PASSWORD_HASH)
    except asyncpg.UniqueViolationError:
        raise ApiError(409, "email already exists")
    return dict(row)


@app.post("/login", response_model=Token)
async def login(body: Login, pool: Pool):
    row = await pool.fetchrow(Q4_LOGIN, body.email)
    # bcrypt is CPU-bound: run it in Starlette's thread pool (pyca/bcrypt releases
    # the GIL), like the asynchronous bcrypt.compare of the Node.js versions.
    if row is None or not await run_in_threadpool(
        bcrypt.checkpw, body.password.encode(), row["password_hash"].encode()
    ):
        raise ApiError(401, "invalid credentials")
    return {"access_token": create_token(row["id"]), "token_type": "bearer"}


@app.get("/me", response_model=User)
async def me(pool: Pool, user_id: Annotated[int, Depends(current_user_id)]):
    row = await pool.fetchrow(Q1_GET_USER, user_id)
    if row is None:
        raise ApiError(404, "user not found")
    return dict(row)
