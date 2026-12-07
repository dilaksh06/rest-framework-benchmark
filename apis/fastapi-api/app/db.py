import asyncpg

from . import config

pool: asyncpg.Pool | None = None


async def open_pool() -> None:
    global pool
    # One pool per worker process: PG_POOL_MAX (10) connections, opened on demand
    # like node-postgres (min_size=0).
    pool = await asyncpg.create_pool(config.DATABASE_URL, min_size=0, max_size=config.POOL_MAX)


async def close_pool() -> None:
    if pool is not None:
        await pool.close()


def get_pool() -> asyncpg.Pool:
    assert pool is not None
    return pool
