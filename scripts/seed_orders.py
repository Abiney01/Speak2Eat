"""Dev-only script to seed 6 sample SIMULATED orders across Swiggy and Zomato."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.settings import settings  # noqa: E402

os.environ.setdefault("DATABASE_URL", settings.database_url)
from prisma import Prisma  # noqa: E402

_ALLOWED_DEV_ENVS = {"dev", "development"}

_SAMPLE_ORDERS: list[tuple[str, str, list[tuple[str, int, Decimal]]]] = [
    ("SWIGGY", "sim-seed-001", [("Masala Dosa", 2, Decimal("140.00")), ("Filter Coffee", 1, Decimal("60.00"))]),
    ("ZOMATO", "sim-seed-002", [("Paneer Tikka", 1, Decimal("260.00")), ("Garlic Naan", 2, Decimal("75.00"))]),
    ("SWIGGY", "sim-seed-003", [("Idli Sambar", 2, Decimal("90.00")), ("Medu Vada", 1, Decimal("95.00"))]),
    ("ZOMATO", "sim-seed-004", [("Butter Chicken", 1, Decimal("320.00")), ("Mango Lassi", 1, Decimal("110.00"))]),
    ("SWIGGY", "sim-seed-005", [("Onion Uttapam", 1, Decimal("130.00")), ("Ven Pongal", 1, Decimal("115.00"))]),
    ("ZOMATO", "sim-seed-006", [("Chicken Dum Biryani", 1, Decimal("290.00")), ("Dal Makhani", 1, Decimal("240.00"))]),
]


async def seed_orders(*, email: str | None, user_id: int | None) -> int:
    """Create 6 SIMULATED sample orders for the target user."""
    app_env = settings.app_env.strip().lower()
    if app_env not in _ALLOWED_DEV_ENVS:
        raise RuntimeError(
            f"Refusing to run seed_orders.py when APP_ENV={settings.app_env!r} "
            "(must be 'dev' or 'development')."
        )

    db = Prisma()
    await db.connect()
    try:
        if user_id is not None:
            user = await db.user.find_unique(where={"id": user_id})
        elif email is not None:
            user = await db.user.find_unique(where={"email": email.strip().lower()})
        else:
            raise ValueError("Provide either --email or --user-id.")

        if user is None:
            raise ValueError("Target user not found.")

        now = datetime.now(timezone.utc)
        created = 0
        for idx, (provider, ref, items) in enumerate(_SAMPLE_ORDERS):
            total = sum((price * qty for _, qty, price in items), Decimal("0.00"))
            placed_at = now - timedelta(days=idx + 1)
            await db.order.create(
                data={
                    "userId": user.id,
                    "provider": provider,
                    "providerOrderRef": ref,
                    "status": "SIMULATED",
                    "total": total,
                    "placedAt": placed_at,
                    "items": {
                        "create": [
                            {"name": name, "quantity": qty, "price": price}
                            for name, qty, price in items
                        ]
                    },
                }
            )
            created += 1
        return created
    finally:
        await db.disconnect()


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed sample SIMULATED orders (dev only).")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--email", help="User email address")
    group.add_argument("--user-id", type=int, help="Numeric user ID")
    args = parser.parse_args()

    count = asyncio.run(seed_orders(email=args.email, user_id=args.user_id))
    print(f"Created {count} SIMULATED orders.")


if __name__ == "__main__":
    main()
