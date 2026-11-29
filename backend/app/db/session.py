"""Prisma database client lifecycle."""

import os

from app.settings import settings
from prisma import Prisma

db = Prisma()


async def ensure_db_connected() -> None:
    """Connect the Prisma client if not already connected."""
    if not os.environ.get("DATABASE_URL"):
        os.environ["DATABASE_URL"] = settings.database_url
    if not db.is_connected():
        await db.connect()


async def disconnect_db() -> None:
    """Disconnect the Prisma client if connected."""
    if db.is_connected():
        await db.disconnect()
