# Speak2Eat Project Rules

## Standing rules
- Work one sub-step at a time.
- Run the relevant checks after each sub-step, report in 2 to 3 lines, then STOP and wait for "continue".

## Diffs before saving
Show a diff and wait for explicit approval before saving changes to:
- Settings and environment configuration
- Database schema (`backend/prisma/schema.prisma`)
- `SYSTEM_PROMPT` (`agent/prompts.py`)
- Agent wiring (`agent/agent.py`)
- Design tokens (`frontend/src/index.css`)
- Design system docs (`frontend/SKILL.md`)

## No secrets or tokens in code or logs
- Never hard-code, print, log, or commit API keys, OAuth tokens, passwords, or `.env` values.

## Frontend rules
- Tailwind utilities and semantic tokens only; no inline styles and no hard-coded hex in components.
- No shadows beyond the shared card shadow (`shadow-card`, plus `shadow-glow` on the listening Plate).
- Touch targets 44px minimum; 56px for Confirm.
- Format all prices through `Money`.
- Turmeric (`--live`) only for live voice state; chilli (`--alert`) only for errors, cart-changed, and destructive actions.
- Sentence case everywhere.
- Swiggy orange (`#FF5200`), Gilroy, and the Swiggy logo must never be used outside the operator picker.
- Exception: Token VALUES may change during the approved orange retheme; token NAMES must not be renamed, and removed decorative tokens (`page-wash`, `leaf-*`) are intentional.

## LiveKit data topics
- `s2e.cart`, `s2e.status`, `s2e.checkout`, `s2e.confirm`, `s2e.cancel`, `s2e.order_result`
- `s2e.chat` (user → agent: `{type:"chat", session_id, message_id, text}`), `s2e.chat_reply` (agent → user: `{session_id, in_reply_to, message_id, text, final}`), `s2e.mode` (user → agent: `{type:"mode", session_id, mode:"voice"|"chat"}`)

## Check commands
- Frontend (use `npm.cmd` on Windows): `cd frontend && npm.cmd run build && npm.cmd run lint && npm.cmd test`
- Backend: `cd backend && uv run pytest`
- Agent: `cd agent && uv run pytest`
- Optional before a release: run `npx knip` in frontend to find unused files and exports (not part of CI).

## Known unrelated failures
- 5 agent tests fail when `.env` `FILLER_STYLE` leaks into them; fix with `monkeypatch.delenv`.

---

# Speak2Eat — Engineering State & Carry-Forward Notes

## Current State
- Branch: `feat/order-history` (verified 2026-12-12)
- Implemented & verified end-to-end in simulated mode:
  - Backend: auth/sessions, CSRF/CSP, Redis rate limits/budgets, profile/addresses/operators, idempotent internal order persistence + cursor-paginated `/api/orders`, structured `/api/preferences`, `/api/favorites/{restaurants,dishes}`, `/api/me/taste-data`, `/api/internal/users/{user_id}/taste-profile`, and internal `/api/internal/{usual,past-orders,pairings}/{user_id}` endpoints (no prices, `FAILED` excluded, `SIMULATED` included).
  - Agent: `MockFoodProvider` (all 16 dishes tagged with `diet`, `cuisine`, `spice`, `allergens`, `is_featured`), `normalize_dish_tags` adapter, `menu_match.py`, `safety_phrases.py`, confirmation gate (`CheckoutState` + single-use `ConfirmToken`), simulated order persistence, blended history+live-menu recommender with recency decay/pairing bonus/familiar+new split, `get_usual_order`/`get_past_orders`/`get_pairings` tools, `add_to_cart` diet/allergy/dislike guard (unknown/inferred diet triggers unverified ask-first), `set_preference` merge semantics (`add`/`remove`) with canonical `budget_min_paise`/`budget_max_paise`, and `save_preferences` removed.
  - Frontend (`build`, `oxlint` 0 errors / 5 warnings, `50 passed` across 17 Vitest files): Login, Operator, Home, `/checkout`, `/history`, and `/profile`.
- Database schema (`backend/prisma/schema.prisma`):
  - `OrderStatus` narrowed to `SIMULATED`, `PLACED`, `FAILED` (no default on `Order.status`).
  - `Order` stores `totalPaise Int`, `idempotencyKey`, `providerOrderRef?`, `restaurantId`, `restaurantName`, `moodTag?`, `placedAt` with `@@unique([userId, idempotencyKey])` and `@@index([userId, placedAt(sort: Desc), id(sort: Desc)])`.
  - `OrderItem` stores `itemId`, `name`, `quantity`, `pricePaise Int` with `onDelete: Cascade` to `Order`.
  - `Preference`, `FavoriteRestaurant`, and `FavoriteDish` models added for structured taste profile & favorites.
  - DB-level `CHECK` constraints (`quantity > 0`, `price_paise >= 0`, `total_paise >= 0`) and HNSW index live in `scripts/db_constraints.sql` (applied by `scripts/init.sh` and `scripts/init.ps1`). **Never run `prisma db push` without re-applying `scripts/db_constraints.sql`** (otherwise Prisma drops `ix_dish_embeddings_embedding_hnsw`).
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
