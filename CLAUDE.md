# Speak2Eat — Engineering State & Carry-Forward Notes

## Current State
- Branch: `feat/order-history`
- Database schema (`backend/prisma/schema.prisma`):
  - `OrderStatus` narrowed to `SIMULATED`, `PLACED`, `FAILED` (no default on `Order.status`).
  - `Order` stores `totalPaise Int`, `idempotencyKey`, `providerOrderRef?`, `restaurantId`, `restaurantName`, `placedAt` with `@@unique([userId, idempotencyKey])` and `@@index([userId, placedAt(sort: Desc), id(sort: Desc)])`.
  - `OrderItem` stores `itemId`, `name`, `quantity`, `pricePaise Int` with `onDelete: Cascade` to `Order`.
  - DB-level `CHECK` constraints (`quantity > 0`, `price_paise >= 0`, `total_paise >= 0`) applied in `scripts/init.sh` and `scripts/init.ps1`.

## Decisions & Carry-Forward Notes
- **Deprecated columns**: drop `orders.total` and `order_items.price` **not before 2027-01-06**, after I verify data. Nothing outside `schema.prisma` and `scripts/backfill_orders.py` may read or write them.
- **Delete-my-data (`Order` → `User`)**: `Order` to `User` stays `RESTRICT` (`ON DELETE RESTRICT`). Whether `DELETE /api/auth/me` deletes or anonymizes orders is decided in **Prompt 6**.

## Remaining Work
- Dedicated `AGENT_INTERNAL_SECRET` (separate from `LIVEKIT_API_SECRET`).
- Step 3: Backend `POST /api/internal/orders` mode matrix + `GET /api/orders` cursor pagination + `GET /api/orders/{id}`.
- Step 4: Agent order persistence wiring + failure speech/UI handling.
- Step 5: Frontend `/history` route, `OrderHistoryList`, `api/orders.ts` updates.
- Step 6: Full hermetic test suite.
- Step 7: Final docs update (`README.md`, `CLAUDE.md`, `frontend/SKILL.md`).
