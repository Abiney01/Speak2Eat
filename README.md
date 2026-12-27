# Speak2Eat

A voice food ordering agent that remembers what you like, recommends what to eat, and places the order through the Swiggy MCP servers after an explicit confirmation.

**Status:** Simulated end-to-end voice ordering, confirmation gate, order history (`/history`), taste profile & favorites (`/profile`), two-stage recommender, and S3/P1/D1 hardening are implemented and tested against `MockFoodProvider`. Real Swiggy MCP OAuth + `SwiggyProvider` (`ORDERING_MODE=live`) are not yet wired (M5).

---

## What it does

1. The user talks to the app in plain Indian-accented English or orders by text chat on the Home screen, switching freely between voice and chat within one LiveKit session.
2. The agent loads their saved taste (cuisines, spice level, diet, budget, dislikes) and past orders, and suggests one or two dishes.
3. The agent searches restaurants and menus through Swiggy's MCP tools and builds the cart.
4. The agent reads back items, total, and payment method, and asks for confirmation.
5. Only after a code-enforced confirmation gate does the order get placed.
6. The order is saved and the user's taste profile is updated.

---

## Architecture

```text
React + TypeScript (Vite + Tailwind CSS v4)
  ├── LiveKit client: microphone in, agent audio out
  ├── Transcript, cart view, Confirm / Cancel buttons
  └── Calls FastAPI for login, preferences, order history
        │ WebRTC                          │ HTTPS
        ▼                                 ▼
LiveKit server                     FastAPI backend (Python 3.11+)
        │                           ├── Users, preferences, order history APIs
        ▼                           ├── Swiggy OAuth 2.1 + PKCE login flow
Voice agent worker (Python)         ├── Encrypted Swiggy token storage
  ├── Silero VAD (end of speech, interruptions)
  ├── STT   : OpenAI GPT-Transcribe (hosted, per turn)
  ├── LLM   : OpenAI chat model with tool calling
  ├── TTS   : Kokoro via Kokoro-FastAPI (local, CPU)
  ├── Tool wrappers around Swiggy MCP (Streamable HTTP)
  ├── Recommender (pgvector) + menu fuzzy matcher
  └── Confirmation gate (code, not prompt)
        │
        ▼
PostgreSQL + pgvector (Prisma)     Redis (sessions, short caches)
```

### Components

| Component | Responsibility |
| --- | --- |
| Frontend | Audio session, live transcript, cart panel, the Confirm button that the gate requires |
| FastAPI backend | Accounts, preferences, order history, Swiggy login redirect and token storage |
| Voice agent worker | The real-time loop: listen, think, call tools, speak. Runs as its own process |
| Swiggy MCP | Restaurant search, menus, cart, order placement. The only source of truth for the cart |
| Recommender | Ranks dishes from taste profile and history using vectors plus hard filters |
| Confirmation gate | The only code path allowed to call the place-order tool |

---

## Tech stack

| Layer | Choice | Details |
| --- | --- | --- |
| Frontend | React 19, TypeScript, Vite 8, Tailwind CSS v4 (`@tailwindcss/vite`) | Realtime web UI with `livekit-client`, `@livekit/components-react`, `@tanstack/react-query`, `oxlint` |
| Voice framework | LiveKit Agents (`livekit-agents` 1.9.0) | Streaming, interruptions, and turn handling |
| VAD | Silero (`livekit-plugins-silero` 1.9.0) | End-of-speech and interruption detection for per-turn STT |
| Speech to text | OpenAI `gpt-transcribe` (`livekit-plugins-openai` 1.9.0) | Supports `keywords` hints (and mid-session `update_options`) for dish names |
| Text to speech | Kokoro via `kokoro-fastapi-cpu` | Free and local OpenAI-compatible TTS endpoint |
| LLM | OpenAI chat model with tool calling | Configured via `OPENAI_CHAT_MODEL` |
| Embeddings | `text-embedding-3-small`, 512 dimensions | Stored in PostgreSQL `pgvector` with an HNSW cosine index |
| Backend | Python 3.11+, FastAPI, Prisma (`prisma-client-py` 0.15.0) | Type-safe DB client, `pydantic-settings`, `cryptography` |
| MCP client | Official `mcp` Python SDK (`2.3.0`), Streamable HTTP | Native OAuth client support |
| Database & Cache | PostgreSQL 16 (`pgvector/pgvector:pg16`), Redis 7 | Relational data, vector similarity, and session caches |
| Tooling | `uv` (Python), Node 20+ (frontend), Docker Compose (infra), `pytest`, `ruff`, `jiwer` | Fast, reproducible local development |

**Alternatives kept in reserve**

- STT streaming swap-in: `gpt-live-transcribe` (streaming, keyword hints, about \$0.017 per minute).
- STT local fallback: Nemotron streaming through RealtimeSTT (sherpa-onnx), or Faster-Whisper.
- TTS lighter fallback: Piper (note: GPL-3.0).

> **Privacy note:** With hosted STT, the user's voice leaves the machine. State this clearly in your privacy notice.

---

## Project structure

```text
speak2eat/
├── README.md
├── docker-compose.yml              # Postgres+pgvector, Redis, Kokoro, LiveKit
├── shared/
│   └── mock_menu.json              # Shared canonical mock catalog (8 restaurants, 57 dishes) synced with MockFoodProvider
├── .env.example                    # Development environment template (includes HEADER_INSIGHT_* settings)
├── .env.production.example         # Production profile template (replace change-me values)
├── .gitignore
├── scripts/
│   ├── check_env.py                # Profile env validator (no values printed)
│   ├── check-env.sh                # Bash wrapper for check_env.py
│   ├── check-env.ps1               # PowerShell wrapper for check_env.py
│   ├── db_constraints.sql          # CHECK constraints, HNSW index, and user_mood_dish_stats view
│   ├── ensure_secrets.py           # Helper to generate missing local secrets
│   ├── init.sh                     # Bash one-command setup (macOS/Linux/Git Bash)
│   ├── init.ps1                    # PowerShell one-command setup (Windows)
│   └── seed_orders.py              # Local sample order seeder
├── backend/
│   ├── pyproject.toml
│   ├── prisma/
│   │   └── schema.prisma           # 9 models + Provider/OrderStatus enums + pgvector extension
│   ├── app/
│   │   ├── main.py                 # FastAPI app + GET /health
│   │   ├── settings.py             # Pydantic settings (ORDERING_MODE defaults to disabled)
│   │   ├── security/               # budget.py, http.py, rate_limit.py, sessions.py
│   │   ├── api/                    # auth.py, favorites.py, internal_auth.py, livekit.py, me.py, operators.py, orders.py, preferences.py
│   │   ├── services/               # addresses.py, favorites.py, history.py, operators.py, orders.py, preferences.py, validation.py
│   │   ├── db/                     # session.py, account_repositories.py, repositories/
│   │   └── swiggy_auth/            # oauth.py (OAuth 2.1 + PKCE), token_store.py (MultiFernet)
│   └── tests/
├── agent/
│   ├── pyproject.toml
│   ├── agent.py                    # LiveKit worker entrypoint & session event wiring
│   ├── session.py                  # Speak2EatAgent tool definitions & create_session()
│   ├── chat_handler.py             # Text chat mode controller (s2e.chat / s2e.chat_reply / s2e.mode)
│   ├── data_handler.py             # LiveKit data packet validation & checkout-only handling
│   ├── publishing.py               # Scoped RoomDataPublisher for s2e.* topics
│   ├── limits.py                   # Session duration, idle, turn-rate, and token limits
│   ├── backend_client.py           # Internal backend HTTP client (X-Agent-Secret)
│   ├── prompts.py                  # system prompt and persona
│   ├── untrusted.py                # NFKC normalization, injection flagging, and data delimiting
│   ├── latency.py                  # per-turn stage latency logger + holding line
│   ├── tools/                      # allowlisted, schema-validated tool wrappers (mocked provider + mock_menu.json)
│   ├── gate.py                     # confirmation gate and checkout state
│   ├── menu_match.py               # fuzzy match of heard dish names to menu items
│   ├── recommender.py              # hard safety filters + soft budget/preference ranking
│   ├── guard.py                    # spoken reply verification against cart and flagged fields
│   ├── safety_phrases.py           # in-turn allergy/dislike transcript detection
│   ├── memory.py                   # typed structured memory schema and validator
│   ├── settings.py                 # agent env settings & startup validation
│   ├── env.py                      # env helper utilities
│   └── tests/
│       └── fixtures/               # mock_menu.json, recommendation_tests.md
├── frontend/
│   ├── package.json
│   ├── SKILL.md                    # Quiet Kitchen design system and UI rules
│   ├── vite.config.ts              # React + @tailwindcss/vite
│   ├── index.html
│   └── src/
│       ├── main.tsx
│       ├── App.tsx
│       ├── index.css               # Tailwind v4 + Quiet Kitchen tokens
│       ├── api.ts                  # backend API client
│       └── components/
│           ├── PlateIndicator.tsx
│           └── TranscriptList.tsx
└── tests/
    └── audio/                      # recorded test orders (30 to 50)
```

### Data model

Defined in `backend/prisma/schema.prisma` (`postgresqlExtensions` with `vector`):

| Table | Model | Key columns |
| --- | --- | --- |
| `users` | `User` | `id`, `email`, `name`, `phone`, `created_at` |
| `addresses` | `Address` | `id`, `user_id`, `label`, `line1`, `line2`, `city`, `pincode`, `is_default`, `created_at` |
| `preferences` | `Preference` | `user_id`, `diet`, `allergies`, `spice_level`, `cuisines`, `budget_min_paise`, `budget_max_paise`, `dislikes`, `updated_at` |
| `favorite_restaurants` | `FavoriteRestaurant` | `id`, `user_id`, `provider`, `restaurant_id`, `name`, `pinned`, `order_count`, `last_ordered_at` |
| `favorite_dishes` | `FavoriteDish` | `id`, `user_id`, `provider`, `restaurant_id`, `item_id`, `name`, `price_paise`, `order_count`, `last_ordered_at`, `created_at` (no `restaurant_name` column; resolved from `orders` for agent profile responses) |
| `orders` | `Order` | `id`, `user_id`, `provider`, `provider_order_ref`, `idempotency_key`, `status`, `total_paise`, `restaurant_id`, `restaurant_name`, `mood_tag`, `placed_at` |
| `order_items` | `OrderItem` | `id`, `order_id`, `item_id`, `name`, `quantity`, `price_paise` |
| `provider_connections` | `ProviderConnection` | `id`, `user_id`, `provider`, `encrypted_token`, `expires_at`, `status`, `created_at` |
| `dish_embeddings` | `DishEmbedding` | `id`, `user_id`, `dish_name`, `embedding` (`vector(512)`) |

### Backend API routes

All `/api/me/*`, `/api/operators/*`, and `/api/orders` routes require an authenticated session (`get_current_user`); mutating routes also require CSRF headers (`Content-Type: application/json`, `X-Requested-With`, allowed `Origin`/`Referer`).

| Method & Path | Purpose |
| --- | --- |
| `GET /api/me/profile` | Return the authenticated user's `user_id`, `email`, `name`, `phone` |
| `PATCH /api/me/profile` | Update `name` and/or `phone` (control chars stripped, phone format validated) |
| `GET /api/me/addresses` | List delivery addresses for the current user |
| `POST /api/me/addresses` | Create an address (6-digit Indian `pincode`; enforces at most one `is_default`) |
| `PATCH /api/me/addresses/{id}` | Update an owned address or promote it to default |
| `DELETE /api/me/addresses/{id}` | Delete an owned address |
| `GET /api/operators` | List supported providers (`SWIGGY`, `ZOMATO`) with `connected` status and `mode: "mock"` |
| `POST /api/operators/{provider}/connect` | Store an encrypted mock credential (`status: "CONNECTED"`; real OAuth TODO) |
| `DELETE /api/operators/{provider}/connect` | Disconnect the provider for the current user |
| `GET /api/orders` | List current user's orders newest-first with `items` and `(placedAt, id)` cursor pagination (`next_cursor`, `has_more`) |
| `GET /api/orders/{id}` | Return a single owned order with `items` (returns `404` for missing or other user's order) |
| `GET /api/preferences` | Get current user's structured taste preferences (`diet`, `allergies`, `spice_level`, `cuisines`, budget, `dislikes`) |
| `PUT /api/preferences` | Replace/update current user's structured taste preferences |
| `GET /api/favorites/restaurants` | List current user's favorite restaurants |
| `POST /api/favorites/restaurants` | Add a restaurant to favorites |
| `PATCH /api/favorites/restaurants/{id}` | Pin/unpin an owned favorite restaurant |
| `DELETE /api/favorites/restaurants/{id}` | Remove an owned favorite restaurant |
| `GET /api/favorites/dishes` | List current user's favorite dishes |
| `POST /api/favorites/dishes` | Add a dish to favorites |
| `PATCH /api/favorites/dishes/{id}` | Pin/unpin an owned favorite dish |
| `DELETE /api/favorites/dishes/{id}` | Remove an owned favorite dish |
| `DELETE /api/me/taste-data` | Wipe current user's preferences, favorites, and order mood tags |
| `POST /api/internal/orders` | Agent-internal (`X-Agent-Secret`) idempotent order persistence (`SIMULATED` / `FAILED`) |
| `GET /api/internal/last-order/{user_id}` | Agent-internal (`X-Agent-Secret`) most recent `SIMULATED` or `PLACED` order |
| `GET /api/internal/preferences/{user_id}` | Agent-internal (`X-Agent-Secret`) fetch saved user preferences |
| `PUT /api/internal/preferences/{user_id}` | Agent-internal (`X-Agent-Secret`) update saved user preferences |
| `GET /api/internal/users/{user_id}/taste-profile` | Agent-internal (`X-Agent-Secret`) compact taste profile + favorites fetch |
| `PUT /api/internal/users/{user_id}/taste-profile` | Agent-internal (`X-Agent-Secret`) post-order preference update |
| `POST /api/internal/favorites/from-order` | Agent-internal (`X-Agent-Secret`) derive favorite dishes/restaurants from a verified order |
| `GET /api/internal/usual/{user_id}` | Agent-internal (`X-Agent-Secret`) compute usual order from last 10 non-`FAILED` orders (`repeated` / `restaurant_only` / `none`, no prices) |
| `GET /api/internal/past-orders/{user_id}` | Agent-internal (`X-Agent-Secret`) list recent non-`FAILED` orders for the agent (no prices) |
| `GET /api/internal/pairings/{user_id}` | Agent-internal (`X-Agent-Secret`) per-user co-occurring items (`count >= 2`) for a target `item_id` |
| `POST /api/livekit/internal/release` | Agent-internal (`X-Agent-Secret`) release concurrent LiveKit session slot |
| `POST /api/livekit/internal/budget` | Agent-internal (`X-Agent-Secret`) record and check daily LLM token budget |

### LiveKit data topics

All data messages use `reliable=True` and `destination_identities` scoped to the authenticated participant (agent → user or user → agent only).

| Topic | Direction | Payload | Notes |
| --- | --- | --- | --- |
| `s2e.cart` | Agent → User | `{version, provider, items:[{id,name,qty,price}], subtotal, fees, total, summary_hash, changed_since_heard}` | Money values are integer paise; built from provider cart only |
| `s2e.status` | Agent → User | `{ordering_mode, agent_state, scenario?, message?, checkout_only_expires_at?}` | Sent on join, on `agent_state_changed`, and on session limit (`checkout_only` gives 300s to confirm an existing cart; `scenario` in `dev` only) |
| `s2e.checkout` | Agent → User | `{confirm_token, session_id, expires_at, summary_hash, summary_text}` | Sent after `request_checkout`; `expires_at` is Unix epoch ms |
| `s2e.confirm` | User → Agent | `{type:"confirm", confirm_token, session_id}` | Validated against sender identity, cart hash, expiry, and single-use |
| `s2e.cancel` | User → Agent | `{type:"cancel", session_id}` | Clears active `CheckoutState` |
| `s2e.order_result` | Agent → User | `{status, message, order_ref, history_saved?}` | `status` is `ordering_disabled`, `rejected`, `cancelled`, or `placed` |
| `s2e.chat` | User → Agent | `{type:"chat", session_id, message_id, text}` | Trimmed 1–500 chars, control chars stripped, domain-guarded, one in-flight turn per session |
| `s2e.chat_reply` | Agent → User | `{session_id, in_reply_to, message_id, text, final}` | Verified against provider cart; `final:true` ends the turn |
| `s2e.mode` | User → Agent | `{type:"mode", session_id, mode:"voice"\|"chat"}` | Toggles TTS, transcription, and mic input; agent defaults to `chat` until received |
| `s2e.scenario` | User → Agent | `{scenario}` | Dev-only mock scenario switch (`APP_ENV=development`) |
| `s2e.request_checkout` | User → Agent | `{type:"request_checkout"}` | Requests checkout summary from the active cart |

### Frontend screens & routes

| Screen | Route / Trigger | Purpose |
| --- | --- | --- |
| Login | `RequireAuth` / `LoginPage` | Email + password sign-in and account registration |
| Operator | `OperatorPage` | Select and connect food app (`Swiggy` / `Zomato` mock) |
| Home | `/` (`App.tsx`) | Desktop 55/45 (`VoicePanel` + `CartPanel` + `OrderHistoryList`) with `"Review order"` CTA; mobile `VoicePanel` (with `md:hidden` in-chat `"Review order"`) + sticky bottom bar opening `Cart` / `History` `Sheet` |
| Checkout | `/checkout` (`CheckoutPage.tsx`) | `CheckoutSummary`, `ConfirmBar` (56px `Confirm order`, `Cancel`, expiry countdown), `CartChangedAlert`, and practice/order result; redirects to `/` only if `orderResult` is absent and cart or checkout payload is missing |
| History | `/history` (`HistoryPage.tsx`) | Dedicated order history page reusing `OrderHistoryList` with auth + operator guards, linked from `UserMenu` and `CartPanel` |
| Profile | `/profile` (`ProfilePage.tsx`) | Structured taste preferences, favorite restaurants/dishes management, and `Wipe taste data` confirmation sheet |
| UI Kit | `/_kit` (`KitPage.tsx`, dev only) | Quiet Kitchen primitive gallery |

HNSW index for cosine similarity search on `dish_embeddings`:

```sql
CREATE INDEX IF NOT EXISTS ix_dish_embeddings_embedding_hnsw
  ON dish_embeddings USING hnsw (embedding vector_cosine_ops);
```

> **Note:** The `user_mood_dish_stats` PostgreSQL view (queried by `PrismaFavoriteRepository.list_mood_dish_stats`) is defined outside Prisma in [scripts/db_constraints.sql](scripts/db_constraints.sql) (`CREATE OR REPLACE VIEW user_mood_dish_stats AS ...`) and applied by `scripts/init.sh` / `scripts/init.ps1`.

---

## Prerequisites

- Docker and Docker Compose
- Python 3.11+ and [`uv`](https://docs.astral.sh/uv/)
- Node.js 20+
- An OpenAI API key with credits on a **paid tier** (the free usage tier is not supported for the speech models)
- A Swiggy Builders Club application submitted (approval takes about two weeks; see [Swiggy access](#swiggy-access))
- Recommended: a modern multi-core CPU with several GB of free RAM, since Kokoro runs on CPU

---

## Installation & setup

### Quick start (one command)

- **macOS / Linux / Git Bash:**
  ```bash
  ./scripts/init.sh
  ```
- **Windows (PowerShell):**
  ```powershell
  powershell -ExecutionPolicy Bypass -File .\scripts\init.ps1
  ```

Both scripts copy `.env.example` to `.env` (if missing), start Docker Compose, enable `pgvector`, sync `backend` and `agent` dependencies, push the Prisma schema + HNSW index, and install `frontend` packages.

### Manual setup

1. **Configure environment variables**

   Copy `.env.example` (for local development) or `.env.production.example` (for production) to `.env` (never commit `.env`):

   ```bash
   cp .env.example .env
   ```

   Validate your `.env` against the active profile (prints rule pass/fail only, never values):

   ```bash
   ./scripts/check-env.sh --profile development
   # or for production:
   ./scripts/check-env.sh --profile production
   ```

   On Windows PowerShell: `.\scripts\check-env.ps1 --profile development`.

   Fill in `OPENAI_API_KEY`, `OPENAI_CHAT_MODEL`, and `TOKEN_ENCRYPTION_KEYS` (generate one with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`). Keep `ORDERING_MODE=disabled` (or `simulated` for local testing, which shows `"Practice mode: orders are simulated, nothing is sent to Swiggy."` in the UI) until the confirmation gate is tested end to end.

2. **Start infrastructure with Docker Compose**

   Only infrastructure runs in Docker; application services run natively for hot reload and easy debugging.

   ```bash
   docker compose up -d
   ```

   Enable the `vector` extension once in PostgreSQL:

   ```bash
   docker compose exec db psql -U app -d voicefood -c "CREATE EXTENSION IF NOT EXISTS vector;"
   ```

   > **Notes:** LiveKit runs with `--dev --bind 0.0.0.0 --node-ip 127.0.0.1` (`devkey` / `secret`) for local development only. If WebRTC over Docker still fails on macOS/Windows, use LiveKit Cloud's free tier and update `LIVEKIT_URL`.

3. **Install backend dependencies & push database schema**

   ```bash
   cd backend
   uv sync
   uv run prisma generate
   uv run prisma db push
   cd ..
   ```

   Also apply `scripts/db_constraints.sql` (creates `CHECK` constraints, the HNSW index, and `user_mood_dish_stats`):

   ```bash
   docker compose exec -T db psql -U app -d voicefood -v ON_ERROR_STOP=1 < scripts/db_constraints.sql
   ```

   > **Warning:** Never run `prisma db push` without re-applying `scripts/db_constraints.sql` afterwards, otherwise Prisma drops `ix_dish_embeddings_embedding_hnsw` and custom DB objects.

4. **Install voice agent dependencies**

   ```bash
   cd agent
   uv sync
   uv run python agent.py download-files   # first run only, fetches Silero/plugin model files
   cd ..
   ```

5. **Install frontend dependencies**

   ```bash
   cd frontend
   npm install
   cd ..
   ```

---

## Running locally

Use four terminals:

```bash
# 1. Infrastructure (if not already running)
docker compose up -d

# 2. Backend API (http://localhost:8000)
cd backend && uv run uvicorn app.main:app --reload

# 3. Voice agent worker
cd agent && uv run python agent.py dev

# 4. Frontend (http://localhost:5173)
cd frontend && npm run dev
```

Smoke test:

1. `GET http://localhost:8000/health` returns `{"status":"ok"}`.
2. Open `http://localhost:8880/web` (or test `http://localhost:8880/v1/audio/speech`) and confirm Kokoro speaks.
3. Open `http://localhost:5173`, allow the microphone, say `"hello"`, and confirm you hear a reply.
4. Say a dish name and confirm the transcript shows it correctly.

---

## Testing & linting

```bash
# Backend tests & lint
cd backend && uv run pytest && uv run ruff check .

# Agent tests & lint
cd agent && uv run pytest && uv run ruff check .

# Frontend typecheck, build, lint & test (use npm.cmd on Windows)
cd frontend && npm run build && npm run lint && npm test
```

Testing strategy:

- **Unit tests:** quantity normalization, the confirmation gate (including "cart changed since last summary"), fuzzy menu matcher, yes/no fast path with negation.
- **Audio test set:** record 30–50 real orders in `tests/audio/` from Indian, British, and American speakers, including dish names. Compute WER with `jiwer` to compare STT options.
- **No real orders in tests:** run against a local Swiggy MCP simulator and keep `ORDERING_MODE=disabled` (or `simulated`) by default.
- **Provider contract suite (`agent/tests/provider_contract.py`):** parametrised async tests covering `search_restaurants`, `get_menu`, `add_to_cart`/`remove_from_cart`/`set_cart_item_quantity` semantics, `null`/negative quantities, `get_cart` integer-paise shape, unknown-ID errors, and `place_order` idempotency. To plug in `SwiggyProvider`, register a factory entry (e.g. `"swiggy": lambda: SwiggyProvider(...)`) in `PROVIDER_FACTORIES` inside `agent/tests/provider_contract.py` pointing at the local simulator or test double.

---

## Voice agent wiring

Configured in `agent/session.py` (`create_session`), wired from `agent/agent.py`:

```python
import os
from livekit.agents import AgentSession
from livekit.plugins import openai, silero


def create_session() -> AgentSession:
    return AgentSession(
        vad=silero.VAD.load(),
        stt=openai.STT(model=os.environ["OPENAI_STT_MODEL"], language="en"),
        llm=openai.LLM(model=os.environ["OPENAI_CHAT_MODEL"]),
        tts=openai.TTS(
            model="kokoro",
            voice=os.getenv("KOKORO_VOICE", "af_alloy"),
            api_key="not-needed",
            base_url=os.getenv("KOKORO_BASE_URL", "http://localhost:8880/v1"),
            response_format="wav",
        ),
    )
```

Speech-to-text returns text only after each turn ends, so everything downstream waits for end of speech. Silero VAD provides end-of-speech and interruption detection. In `agent/agent.py`, `stt` and `llm` are attached when `OPENAI_API_KEY` (and `OPENAI_CHAT_MODEL` for LLM) are set in `.env`, so M0's Kokoro greeting works before OpenAI credentials are added.

---

## How one turn works

1. **Cheap guard.** A regex domain guard rejects off-topic input without an LLM call.
2. **Parallel prefetch.** Load preferences, recent orders, and the cached menu at the same time.
3. **Fast path.** Clear `"yes"` or `"cancel"` phrases skip extra LLM work. A negation guard makes sure `"no, don't place it"` never reads as yes.
4. **One LLM call with tools.** The model calls your tool wrappers, never raw MCP tools.
5. **Cart as single source of truth.** After every cart change, re-fetch the cart from Swiggy and pass the model one pre-formatted summary marked `"already includes this turn's changes"`.
6. **Reply check.** If the reply states a total or an item the fetched cart does not contain, replace it with the deterministic summary.
7. **Gate.** Only the confirmation gate can place the order.
8. **Background memory.** After an order, one consolidated LLM call updates the summary and preferences, using the verified order record, not just the transcript.
9. **Slow-turn holding line (`agent/latency.py`).** After a final user transcript (`is_final=True`), if no TTS audio begins within `HOLDING_LINE_THRESHOLD_MS` (default `1500`), `TurnLatencyTracker` speaks an interruptible, context-aware filler phrase (`add_to_chat_ctx=False`) chosen from domain pools (`general`, `searching_restaurants`, `menu_lookup`, `cart_changes`, `checkout_summary`, `recommendation`) based on active `tool_execution_updated` calls. Bare VAD blips, fast-path/guard turns, and consecutive-turn repeats are skipped (1-turn cooldown, no back-to-back phrase repeats), and `FILLER_STYLE` (`plain` default, or `casual`) selects the phrasing style.

---

## Safety: the confirmation gate

Orders reported through Swiggy MCP have no sandbox and no cancel tool (**Verify** in current docs), so a wrong order is a real order to a real restaurant.

Rules:

- The model never sees the place-order tool. It can only call `request_checkout()`, which returns the cart summary.
- Ordering is off when `ORDERING_MODE=disabled`, simulated locally when `ORDERING_MODE=simulated`, and requires `APP_ENV=production` + `SWIGGY_LIVE_ENABLED=true` for `ORDERING_MODE=live`.
- A spoken `"yes"` is not enough. The user must also tap **Confirm** in the app, sent to the backend or agent as a data message.
- Immediately before placing, re-fetch the cart. If it differs from the last summary the user heard, read out the corrected cart and ask again.
- Log every placed order reference.

```python
async def place_order(state, *, confirm_token, sender_identity, idempotency_key):
    if ordering_mode == "disabled":
        return "Ordering is disabled in this environment."
    cart = await swiggy.get_cart()                      # always re-fetch
    if state.invalidate_on_cart_change(cart):
        return render_cart_summary(cart)                # read back and ask again
    if not state.consume_confirm_token(
        confirm_token=confirm_token,
        sender_identity=sender_identity,
        cart_summary_hash=summary_hash(cart),
    ):
        return "Invalid, expired, or unauthorized confirmation."
    return await swiggy.place_order(cart, idempotency_key=idempotency_key)
```

---

## Environments

| Profile | Template | Allowed `ORDERING_MODE` | Redis on error | Notes |
| --- | --- | --- | --- | --- |
| `development` | `.env.example` | `disabled`, `simulated` | In-memory fallback | Allows `MOCK_SCENARIO`, tool-result logs, `s2e.scenario`, and `/_kit` |
| `production` | `.env.production.example` | `disabled` (or `live` with full gate) | Fails closed (`503`) | Refuses `simulated`, `MOCK_SCENARIO`, and placeholder/weak secrets |

- Validate any `.env` before boot with `./scripts/check-env.sh --profile <development|production>` (or `.\scripts\check-env.ps1` on Windows).
- `ORDERING_MODE=live` requires `APP_ENV=production`, `SWIGGY_LIVE_ENABLED=true`, `SWIGGY_OAUTH_CLIENT_ID`, and a public `https://` `SWIGGY_MCP_FOOD_URL`; `SwiggyProvider` itself is not implemented yet (`NotImplementedError`), so live ordering remains unreachable.

---

## Security

- **Login & password hashing (`backend/app/api/auth.py`):** Minimal email + password authentication (`POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`). Emails are normalized to lowercase and passwords (10–128 chars) are hashed with Argon2id (`argon2-cffi`, parameters in `settings.py`). Unknown-email logins run a dummy Argon2id verify for uniform timing, errors never reveal whether an email exists, and hashes are upgraded automatically if parameters change.
- **Session cookies & rotation:** Signed JWT cookie (`speak2eat_session`, `HttpOnly`, `SameSite=Lax`, `Secure` off localhost, `Path=/`, 7-day max age) carrying `user_id`, `session_version`, and expiry. `get_current_user` verifies signature, expiry, and `session_version` against the database; login rotates the cookie and logout bumps `session_version` so old cookies stop working. `SESSION_SECRETS` supports a list of secrets (first signs, all verify during rollover).
- **CSRF & XSS controls:**
  - State-changing endpoints require `Content-Type: application/json`, `X-Requested-With`, and an `Origin`/`Referer` matching the explicit `CORS_ORIGINS` allowlist (`allow_credentials=True`, `allow_headers=["Content-Type", "X-Requested-With"]`).
  - API responses include `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, and `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`.
  - Frontend keeps the LiveKit token in memory only (no `localStorage`, `sessionStorage`, or `dangerouslySetInnerHTML`), renders transcript/menu text as plain text, and sets a strict CSP (`script-src 'self'`, no inline scripts, `connect-src` limited to API and LiveKit URLs) in `vite.config.ts` and `index.html`.
- **Abuse limits & budgets (`backend/app/security.py`, `agent/limits.py`):**
  - Sliding-window rate limiters (per-IP & per-email login brute-force protection, registration, and LiveKit token requests returning `429` + `Retry-After`), concurrent session store (global `100`, per-user `5`), and per-user daily token budgets are backed by Redis. In `APP_ENV=development`, Redis errors fall back to in-memory; in `production`, login, registration, and session creation **fail closed** (`503`).
  - LiveKit token creation (`/api/livekit/token`) enforces `200/min` per IP, `100/min` per user, a per-user concurrent session cap (`5`), and the per-user daily token budget (`100000`, `MAX_USER_DAILY_TOKENS`).
  - Concurrent slots are released on disconnect (`/api/livekit/release`, `/api/livekit/internal/release`) and expire by TTL (`livekit_token_ttl_seconds + max_session_duration_seconds`).
  - The voice agent enforces max session duration (`1800s`), idle timeout (`300s`), voice turns-per-minute (`30`), chat turns-per-minute (`60`), per-turn history (`12` turns, `MAX_HISTORY_TURNS`) and `max_completion_tokens` (`300`, `LLM_MAX_OUTPUT_TOKENS`), per-session token budget (`16000`, `MAX_SESSION_TOKENS`), and per-user daily token budget (`100000`, `MAX_USER_DAILY_TOKENS`), speaking a pre-written closing line and disconnecting cleanly on limit hit without retrying daily-limit `429`s (chat rate-limit excess returns `"Please wait a moment."` without an LLM call).
- **Key rotation (`backend/app/swiggy_auth/token_store.py`):** `TOKEN_ENCRYPTION_KEYS` configures `MultiFernet` (first key encrypts, all keys decrypt), with `reencrypt_stored_provider_tokens` to rotate stored `provider_connections` rows. Non-dev startup fails closed if `SESSION_SECRETS`, `TOKEN_ENCRYPTION_KEYS`, `AGENT_INTERNAL_SECRET`, or default Postgres/LiveKit credentials are missing or unsafe. `AGENT_INTERNAL_SECRET` is a dedicated shared secret (>= 32 chars, distinct from `LIVEKIT_API_SECRET`) sent via `X-Agent-Secret` for agent-to-backend internal calls.
- **Logging, retention & privacy (`backend/app/logging_config.py`, `agent/latency.py`):** A `RedactingFilter` masks phone numbers, emails, long digit strings, address-like fragments, passwords, tokens, and cookies; `httpx` stays at `WARNING`; latency logs record timings only. Transcripts are not stored by default. The frontend shows a privacy & consent notice before starting the microphone.
- **Delete my data (`DELETE /api/auth/me`):** Password-verified endpoint that deletes the user's rows across `users`, `addresses`, `preferences`, `orders`, `order_items`, `provider_connections`, and `dish_embeddings`, clears their Redis keys, and clears the session cookie.
- **Docker hardening (`docker-compose.yml`, `.env.example`):** All published ports bind to `127.0.0.1`, images are pinned by digest (no `:latest`), Postgres and LiveKit credentials are read from `.env`, and Redis is password-protected (`--requirepass`). Replace all `.env.example` dev credentials before any real deployment.
- **Confirmation gate & data-message binding (`agent/gate.py`, `agent/agent.py`):** Confirm tokens are single-use, expire after a short TTL, and are bound to `(user_id, session_id, cart_summary_hash)`. Any cart change invalidates the token. The agent ignores `data_received` packets whose `participant.identity` does not match the dispatched `user_id`. `place_order` requires an `idempotency_key`.
- **Deployment checklist:** Always set `APP_ENV=production` explicitly in production compose/deploy files (an unset `APP_ENV` defaults to `development`) and run `scripts/check-env --profile production` before starting services.
- **Still open:**
  - Email verification, password reset, MFA, OAuth login, and account lockout notifications.
  - Data export endpoint.
  - Full privacy policy and DPDP Act review.
  - Real MCP tool-description pinning (`SwiggyProvider` in M5).
  - Deployment hardening, monitoring, and alerts in M6.

### Hardening status

| Track | Scope | Status | Notes |
| --- | --- | --- | --- |
| **S3** | Auth, session rotation, CSRF/CSP/XSS, Redis rate limits & budgets, MultiFernet key rotation, `RedactingFilter`, `DELETE /api/auth/me`, Docker hardening | **Partial** | Core controls implemented & tested; email verification, password reset, MFA, data export, and DPDP review remain open |
| **P1** | Untrusted-data sanitization/delimiting, structured memory, tool allowlist/caps, spoken reply verification | **Partial** | `untrusted.py`, `memory.py`, `ToolDispatcher`, and `guard.py` implemented; live MCP tool-description pinning awaits M5 |
| **P2** | Structured taste preferences, `favorite_restaurants` / `favorite_dishes`, `/profile` UI, two-stage recommender & post-order memory | **Done (simulated)** | End-to-end with `MockFoodProvider` and in-memory/pgvector path; live Swiggy catalog & production embedding pipeline await M5 |
| **D1** | `Order`/`OrderItem` paise schema, `OrderStatus` enum, `scripts/db_constraints.sql` CHECKs + HNSW, cursor pagination, `/history` UI | **Done** | Deprecated `orders.total` / `order_items.price` scheduled for drop not before `2027-01-06` |

### Prompt injection defenses

- **Untrusted-data wrapper (`agent/untrusted.py`, `agent/prompts.py`):** Every third-party string (menu items, restaurant descriptions, tool results, tool descriptions, errors) passes through `sanitize_untrusted_text` / `wrap_untrusted_text`: NFKC normalization, stripping control/zero-width/bidi characters, collapsing whitespace, per-field length caps, homoglyph-aware injection detection (logging `field`, `reason`, and `length` only—never the full text), and `<untrusted_data>` delimiting. `build_prompt` keeps the stable `SYSTEM_PROMPT` first and dynamic data last.
- **Structured memory (`agent/memory.py`):** `StructuredMemory` and `parse_post_order_memory` enforce typed fields (`cuisines`, `spice_level`, `diet`, `budget_band`, `dislikes`, `usual_pairings`) with allowlists/bounded patterns, count/length limits, and `extra="forbid"`. No raw free-text summary enters the prompt.
- **Tool argument validation (`agent/tools/__init__.py`):** `ALLOWED_MODEL_TOOLS` explicitly excludes `place_order` (and deprecated `save_preferences` has been removed); it allows `search_restaurants`, `get_menu`, `add_to_cart`, `remove_from_cart`, `set_cart_item_quantity`, `get_cart`, `request_checkout`, `get_recommendations`, `get_last_order`, `get_usual_order`, `get_past_orders`, `get_pairings`, `save_favorite`, `set_preference`, and `get_preferences`. `ToolDispatcher` enforces `extra="forbid"` schemas, normalizes `null` quantity to `1`, rejects negatives/non-integers, caps quantity per item (`10`), distinct items per cart (`15`), and tool calls per turn (`5`), guards `add_to_cart` against diet/allergy/dislike conflicts (including fish allergy keywords and missing/inferred diet tags), wraps all tool outputs, and limits `request_checkout` to returning the deterministic summary.
- **Budget is per order (ranks and warns, never blocks):** `budget_min_paise` and `budget_max_paise` are not per-dish hard filters. Dishes within `budget_max_paise` rank first and dishes above it are marked `over_budget=true`, never hidden. Cart and checkout tools emit a one-time edge-triggered over-budget warning in integer paise without ever blocking adding or ordering.
- **Mock fixtures, course tags & recommendations (`agent/tools/mock_provider.py`, `agent/menu_match.py`, `agent/recommender.py`):** `MockFoodProvider` loads `agent/tests/fixtures/mock_menu.json` by default (`include_fixtures=True`; `fixtures_only=True` loads only fixtures), with structured `course` tags (`main`, `bread`, `rice`, `side`, `drink`, `dessert`) used by `get_menu` queries and `get_pairings` menu fallback. `get_recommendations` supports `new_only`, `restaurant_count`, `dishes_per_restaurant`, `cuisine`, `distinct_cuisines`, `spice`, `diet`, `max_price_rupees`, `exclude_already_offered`, and `reset_filters`. On `"show me more"` (`exclude_already_offered=True`), active `cuisine` and `max_price_rupees` stay in effect; on any new search without `exclude_already_offered=True`, omitting them drops them. If a cuisine search finds nothing, cuisine is relaxed in the same turn (never relaxing saved diet, allergies, or dislikes) and the tool explains what was changed.
- **Checkout-only mode after session limit (`agent/agent.py`):** If a session limit is hit while the cart has items, voice and chat stop and the agent publishes `agent_state="checkout_only"` with `checkout_only_expires_at` (`CHECKOUT_ONLY_DURATION_SECONDS = 300`), giving the user 5 minutes to confirm or cancel the existing cart before disconnecting.
- **Usual order & last order (`agent/menu_match.py`, `agent/recommender.py`):** `"My usual"` selects the most frequent identical item set among the last 10 non-`FAILED` orders (ties break to most recent; `SIMULATED` included), falling back to the most frequent restaurant + top 2 items (`restaurant_only`) or `none`. `get_usual_order` fetches a fresh live menu and matches stored items via exact ID → normalized fuzzy name (`Did you mean X?`) → `unavailable`, never adding to the cart automatically and never speaking stored prices. `get_last_order(repeat=...)` fetches the most recent `SIMULATED`/`PLACED` order and rechecks live availability, price, diet, and allergies when `repeat=True`. Missing allergen tags are marked `allergen_status=unknown` (never safe).
- **Reply check (`agent/guard.py`):** `verify_spoken_reply` replaces any spoken reply that states a mismatched total, claims an item not in the fetched cart, or echoes flagged untrusted text verbatim with `render_cart_summary(cart)`.
- **Deployment checklist:** Always set `APP_ENV=production` explicitly in production compose/deploy files (an unset `APP_ENV` defaults to `development`) and run `scripts/check-env --profile production` before starting services.
- **Still open:**
  - **Real MCP tool-description pinning** (hash/allowlist verification against live Swiggy MCP servers once wired).
  - **Storage & persistence design** for taste profiles and combo derivation (order history implemented).

---

## Swiggy access

- Prototyping on your own machine is free. Production access needs an application through the Builders Club (`mcp.swiggy.com/builders`), a demo, and Swiggy's review (~2 weeks).
- Authentication is OAuth 2.1 with PKCE and bearer tokens. Each customer logs in with their own Swiggy account, and the order is placed as that customer.
- Sessions can expire after a few days. On a `401`, prompt the user to log in again.
- The Python MCP SDK's OAuth client provider takes a redirect handler and a callback handler.
- If you need a custom redirect scheme allowlisted, email `builders@swiggy.in`.
- Rate limits are described inconsistently in the docs; confirm the numbers with Swiggy. A `429` comes with a `Retry-After` header.

### Develop without real orders

Use a local Swiggy MCP simulator while waiting for approval. Switching to the real server means changing `SWIGGY_MCP_FOOD_URL` and adding the OAuth login step. Skim the simulator's tool names against Swiggy's docs before relying on them, and test the real place-order step only with the gate fully enabled.

---

## Engineering rules

| Area | Don't | Do instead |
| --- | --- | --- |
| React lifecycle | Start the session, greeting, or order setup in a bare `useEffect`, or stop mic tracks on unmount with handlers attached | Use `useRef` single-flight flags. On unmount set `isUnmountedRef`, detach handlers, then disconnect and stop tracks |
| LLM setup | Use a safety or classifier model as the chat model, hard-code `max_tokens`, make 3–4 LLM calls on one turn | Check `/models` when you add a key, honour configured limits, one foreground call per turn, one background call after the order |
| Rate limits | Retry daily-token-limit `429`s or let backoff become a silent 20–60s gap | Back off only on per-minute limits and speak a short holding line on slow calls |
| One cart | Give the model overlapping carts plus a list of applied actions, or repeat chat history inside the context | Treat Swiggy's cart as the only cart, pass one pre-formatted summary, forbid model-side totals |
| Tool arguments | Trust raw arguments (`null` or negative quantity) | Wrap every Swiggy tool: `null` quantity becomes `1`, reject negatives, explicit add / remove / set. On mismatch, drop local state and re-fetch |
| Reply checking | Let the model speak totals or cart contents unchecked | Answer `"what's in my cart"` from the fetched cart, replace mismatched replies, re-confirm if the cart changed |
| Memory | Summarise the transcript alone | Add the verified order details from the order result |
| Logging | Leave `httpx` at `INFO` when using Prisma | Log one timing line per stage per turn (STT, first LLM token, each MCP call, first audio byte) |

---

## Speech quality for Indian menus

- **Keyword hints.** Pass dish names to GPT-Transcribe via `keywords` (e.g. restaurant's likely items, usual orders, common words like `paneer`, `parotta`, `biryani`). Keep the list focused so it doesn't force wrong matches.
- **Fuzzy matching.** Never trust the transcript literally. Match heard dish names against actual Swiggy menu items; if weak, ask `"Did you mean chicken 65 biryani?"` before touching the cart.
- **Pronunciation.** If Kokoro mispronounces a dish, add a custom phoneme override (**Verify** exact Kokoro-FastAPI syntax).
- **Short replies.** Keep spoken replies short and send them sentence by sentence.

---

## Day-one verification checklist

- [ ] Swiggy tool names, and whether the cart tool **adds** or **sets** quantity (test in the simulator).
- [x] The Python LiveKit OpenAI plugin accepts `gpt-transcribe`, and exposes keyword hints (`keywords` on `openai.STT` in `livekit-plugins-openai` 1.9.0).
- [x] Keyword hints can be changed per restaurant after the session starts (`openai.STT.update_options(keywords=...)`).
- [x] Silero VAD behaves as needed with a per-turn STT model in your plugin version. (Verified with `mode="vad"`, `min_words=0`, `min_duration=0.4`, `resume_false_interruption=True`, `false_interruption_timeout=1.5`, `aec_warmup_duration=0.5`)
- [x] Kokoro time to first audio on your CPU (if too slow, try Piper). (~2.48s cold, ~1.21s warm standalone; 1966ms median / 2738ms worst `llm_to_audio_ms` in M1)
- [ ] Kokoro-FastAPI custom pronunciation syntax.
- [x] Your OpenAI credits put the account on a paid tier for the speech models. (`gpt-transcribe` + `gpt-4o-mini` verified in M1)
- [ ] Swiggy rate limits and whether a cancel path exists.
- [ ] Accuracy of GPT-Transcribe on Indian-accented English with dish names (use your audio test set).

---

## Troubleshooting

| Symptom | Likely cause and fix |
| --- | --- |
| Duplicate greeting or two orders in dev | React StrictMode runs effects twice. Add `useRef` guards |
| Agent is silent for several seconds | Kokoro first-audio delay. Use a short first sentence, check chunk size, try Piper |
| Odd intonation in speech | Chunks too small. Increase chunk size |
| Dish names heard wrong | Add keyword hints, rely on fuzzy match, check the audio test set |
| `429` from the LLM | Do not retry daily limits. Back off only on per-minute limits |
| `401` from Swiggy | Token expired. Re-run the login flow |
| Browser cannot connect to LiveKit in Docker | UDP port mapping or ICE IP. Check `--node-ip 127.0.0.1` and ports `7881` and `7882/udp`, or use LiveKit Cloud |
| Agent says a total that does not match the cart | Reply check is missing. Replace with the deterministic summary |
| Orders not saved in dev | Run `./scripts/init.sh --ensure-secrets` (or `.\scripts\init.ps1 -EnsureSecrets`), then restart backend and agent |
| `placed_at is too far in the future` (422) | Sync system clocks between the agent and backend hosts (max 5-minute future skew) |
| Practice orders not saved | Check that the agent and backend `ORDERING_MODE` agree (both `simulated`) |

---

## Roadmap

| Milestone | Goal |
| --- | --- |
| M0 (Done) | Compose up, Kokoro speaks, LiveKit session works, agent echoes a greeting |
| M1 (Done) | Full voice loop with GPT-Transcribe, LLM, and Kokoro, no tools. Measure per-stage latency (median `6502ms` / worst `9215ms` end-of-speech to first audio across 14 turns) |
| M2 (Done, mocked) | Mock provider tools wrapped, cart flow end to end, menu fuzzy matching (keep `TOOL_TO_POOL` in `agent/latency.py` in sync with registered tool names) |
| M3 (Done, simulated) | Preferences and order history in Postgres, two-stage recommender |
| M4 (Done, simulated) | Confirmation gate with the Confirm button, checkout-only mode after session limit, tests (audio test set & voice QA still open) |
| M5 | Real Swiggy OAuth after approval, ordering still gated and off by default |
| M6 | Containerize the API and the worker, deploy close to users, add monitoring |

---

## License

To be decided. Note that Piper (a fallback TTS option) is GPL-3.0.
