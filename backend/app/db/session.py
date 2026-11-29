"""Prisma database client stub."""

from prisma import Prisma

# TODO: Wire lifecycle (connect/disconnect) into FastAPI lifespan.
db = Prisma()
