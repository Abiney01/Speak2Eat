# Speak2Eat — Engineering State & Carry-Forward Notes

## Current State
- Branch: `feat/order-history` (verified 2026-12-12)
- Implemented & verified end-to-end in simulated mode:
  - Backend (`95 passed, 3 skipped` live-Postgres constraint tests requiring `TEST_DATABASE_URL`, `ruff` clean): auth/sessions, CSRF/CSP, Redis rate limits/budgets, profile/addresses/operators, idempotent internal order persistence + cursor-paginated `/api/orders`, structured `/api/preferences`, `/api/favorites/{restaurants,dishes}`, `/api/me/taste-data`, and `/api/internal/users/{user_id}/taste-profile`.
  - Agent (`121 passed`; `ruff` has 1 pre-existing `RUF012` at `agent/tests/test_mock_provider.py:472`): `MockFoodProvider`, confirmation gate (`CheckoutState` + single-use `ConfirmToken`), simulated order persistence, two-stage recommender + mood ranking, personalization tools, and post-order memory/favorites update.
  - Frontend (`build`, `oxlint` 0 errors / 5 warnings, `50 passed` across 17 Vitest files): Login, Operator, Home, `/checkout`, `/history`, and `/profile`.
- Database schema (`backend/prisma/schema.prisma`):
  - `OrderStatus` narrowed to `SIMULATED`, `PLACED`, `FAILED` (no default on `Order.status`).
  - `Order` stores `totalPaise Int`, `idempotencyKey`, `providerOrderRef?`, `restaurantId`, `restaurantName`, `moodTag?`, `placedAt` with `@@unique([userId, idempotencyKey])` and `@@index([userId, placedAt(sort: Desc), id(sort: Desc)])`.
  - `OrderItem` stores `itemId`, `name`, `quantity`, `pricePaise Int` with `onDelete: Cascade` to `Order`.
  - `Preference`, `FavoriteRestaurant`, and `FavoriteDish` models added for structured taste profile & favorites.
  - DB-level `CHECK` constraints (`quantity > 0`, `price_paise >= 0`, `total_paise >= 0`) and HNSW index live in `scripts/db_constraints.sql` (applied by `scripts/init.sh` and `scripts/init.ps1`).
- Internal auth: dedicated `AGENT_INTERNAL_SECRET` (separate from `LIVEKIT_API_SECRET`), verified via `verify_agent_secret` FastAPI dependency in `backend/app/api/internal_auth.py`.

## Decisions & Carry-Forward Notes
- **Deprecated columns**: drop `orders.total` and `order_items.price` **not before 2027-01-06**, after I verify data. Nothing outside `schema.prisma` may read or write them.
- **Delete-my-data (`Order` → `User`)**: `Order` to `User` stays `RESTRICT` (`ON DELETE RESTRICT`). **Current: deletes orders** (`order_repo.delete_by_user` before user delete) along with addresses, provider connections, preferences, favorites, user rows, and Redis keys; anonymize-vs-delete policy remains unchanged unless explicitly revised later.
- **Open risks**:
  - `AGENT_INTERNAL_SECRET` is a single value, so secret rotation requires a coordinated restart of both backend and agent.
  - Pre-existing `RUF012` lint in `agent/tests/test_mock_provider.py:472` (`headers: dict[str, str] = {}`).
  - Live-Postgres `CHECK` constraint tests (`test_order_schema_constraints.py`) and browser QA on `/history` + `/profile` have not been run against a live Docker/browser stack in this environment.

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
- **Manual Browser QA**: Run the `/history` and `/profile` checklist (keyboard, screen reader, 360px, dark mode, slow network) in a real browser.
- **Live-Postgres constraint run**: Run `test_order_schema_constraints.py` with `TEST_DATABASE_URL` against Postgres + `scripts/db_constraints.sql`.
- **FAILED orders**: `POST /api/internal/orders` supports and tests `FAILED` (requiring `<key>:failed`), though nothing writes `FAILED` rows yet.
- **M5 (`SwiggyProvider` & live mode)**: Implement `SwiggyProvider`, OAuth 2.1 + PKCE, real MCP tool-description pinning, live-mode `PLACED` order persistence, and durable retry/reconciliation.
- **M6 (Deployment & account lifecycle)**: Containerize API + agent, monitoring/alerts, email verification, password reset, data export, and DPDP privacy review.
