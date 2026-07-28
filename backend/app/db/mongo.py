"""MongoDB connection and index setup.

There are no migrations. Beanie creates the indexes declared on each document
at startup, which is idempotent - running it twice changes nothing. That
removes Alembic, the migration container step, and the class of bug where
prod is two revisions behind.
"""

from __future__ import annotations

import logging

from beanie import init_beanie
from motor.motor_asyncio import AsyncIOMotorClient

from app.core.config import settings
from app.models.entities import ALL_DOCUMENTS

log = logging.getLogger(__name__)

_client: AsyncIOMotorClient | None = None


def client() -> AsyncIOMotorClient:
    global _client
    if _client is None:
        _client = AsyncIOMotorClient(settings.MONGO_URL, tz_aware=True, uuidRepresentation="standard")
    return _client


async def connect() -> None:
    db = client()[settings.MONGO_DB]
    await init_beanie(database=db, document_models=ALL_DOCUMENTS)
    log.info("Mongo ready: %s/%s", settings.MONGO_URL, settings.MONGO_DB)


async def disconnect() -> None:
    global _client
    if _client is not None:
        _client.close()
        _client = None


async def ping() -> bool:
    await client().admin.command("ping")
    return True
