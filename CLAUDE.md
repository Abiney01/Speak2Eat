# Speak2Eat — Engineering State & Carry-Forward Notes

## Current State
- Branch: `feat/order-history`
- Database schema (`backend/prisma/schema.prisma`):
  - `OrderStatus` narrowed to `SIMULATED`, `PLACED`, `FAILED` (no default on `Order.status`).
  - `Order` stores `totalPaise Int`, `idempotencyKey`, `providerOrderRef?`, `restaurantId`, `restaurantName`, `placedAt` with `@@unique([userId, idempotencyKey])` and `@@index([userId, placedAt(sort: Desc), id(sort: Desc)])`.
  - `OrderItem` stores `itemId`, `name`, `quantity`, `pricePaise Int` with `onDelete: Cascade` to `Order`.
  - DB-level `CHECK` constraints (`quantity > 0`, `price_paise >= 0`, `total_paise >= 0`) and HNSW index live in `scripts/db_constraints.sql` (applied by `scripts/init.sh` and `scripts/init.ps1`).
- Internal auth: dedicated `AGENT_INTERNAL_SECRET` (separate from `LIVEKIT_API_SECRET`), verified via `verify_agent_secret` FastAPI dependency in `backend/app/api/internal_auth.py`.

## Decisions & Carry-Forward Notes
- **Deprecated columns**: drop `orders.total` and `order_items.price` **not before 2027-01-06**, after I verify data. Nothing outside `schema.prisma` and `scripts/backfill_orders.py` may read or write them.
- **Delete-my-data (`Order` → `User`)**: `Order` to `User` stays `RESTRICT` (`ON DELETE RESTRICT`). **Current: deletes orders** (`order_repo.delete_by_user` before user delete); final policy (delete vs. anonymize orders) is **policy pending (decided in Prompt 6)**.
- **Open risks for Prompt 6**: `AGENT_INTERNAL_SECRET` is a single value, so secret rotation requires a coordinated restart of both backend and agent.

## Checks
- Backend: `cd backend && uv run pytest && uv run ruff check .`
- Agent: `cd agent && uv run pytest && uv run ruff check .`
- Frontend: `cd frontend && npm run build && npm run lint && npm test`
- Live DB `CHECK` constraint test (throwaway DB built from `scripts/db_constraints.sql`):
  ```powershell
  docker compose exec -T db psql -U app -d postgres -c "DROP DATABASE IF EXISTS voicefood_constraints_test;" -c "CREATE DATABASE voicefood_constraints_test;"
  docker compose exec -T db psql -U app -d voicefood_constraints_test -c "CREATE EXTENSION IF NOT EXISTS vector;"
  cd backend; $env:TEST_DATABASE_URL = (uv run python -c "from app.settings import settings; print(settings.database_url.rsplit('/', 1)[0] + '/voicefood_constraints_test')"); $env:DATABASE_URL = $env:TEST_DATABASE_URL; uv run prisma db push | Out-Null
  Get-Content -Raw ..\scripts\db_constraints.sql | docker compose exec -T db psql -U app -d voicefood_constraints_test -v ON_ERROR_STOP=1 | Out-Null
  uv run pytest tests/test_order_schema_constraints.py
  Remove-Item Env:TEST_DATABASE_URL; Remove-Item Env:DATABASE_URL
  docker compose exec -T db psql -U app -d postgres -c "DROP DATABASE IF EXISTS voicefood_constraints_test;"
  ```

## Remaining Work
- **History UI stale until sub-step 5, do not merge before**: `frontend/src/api/orders.ts` and `OrderHistoryList.tsx` still expect the old `{ items, total, limit, offset }` / `total` / `price` shape (since Phase B) until Step 5 updates them.
- **FAILED orders**: `POST /api/internal/orders` supports and tests `FAILED` (requiring `<key>:failed`), though nothing writes `FAILED` rows yet (Step 4 persists only successful orders).
- **Live-mode persist**: Live-mode persist (status `PLACED`) is not implemented and must be done with `SwiggyProvider`.
- **Failed persist retry policy**: A failed persist is not retried later in the background, so that order is missing from history (acceptable for practice mode; live mode will need durable retry or reconciliation).
- Step 4: Agent order persistence wiring + failure speech/UI handling.
- Step 5: Frontend `/history` route, `OrderHistoryList`, `api/orders.ts` updates.
- Step 6: Full hermetic test suite.
- Step 7: Final docs update (`README.md`, `CLAUDE.md`, `frontend/SKILL.md`).
