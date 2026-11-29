"""Prisma database client lifecycle."""

from prisma import Prisma

db = Prisma()


async def ensure_db_connected() -> None:
    """Connect the Prisma client if not already connected."""
    if not db.is_connected():
        await db.connect()


async def disconnect_db() -> None:
    """Disconnect the Prisma client if connected."""
    if db.is_connected():
        await db.disconnect()
