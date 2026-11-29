# Speak2Eat

A voice food ordering agent that remembers what you like, recommends what to eat, and places the order through the Swiggy MCP servers after an explicit confirmation.

**Status:** Scaffolded & booting. Core infrastructure, database schema, FastAPI health endpoint, LiveKit voice agent session wiring, and Vite + Tailwind frontend are in place; business logic, Swiggy MCP tool wrappers, recommender, and confirmation gate are stubbed with `TODO`s.

---

## What it does

1. The user talks to the app in plain Indian-accented English.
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
├── .env.example                    # Environment template (copy to .env; never commit .env)
├── .gitignore
├── scripts/
│   ├── init.sh                     # Bash one-command setup (macOS/Linux/Git Bash)
│   └── init.ps1                    # PowerShell one-command setup (Windows)
├── backend/
│   ├── pyproject.toml
│   ├── prisma/
│   │   └── schema.prisma           # 6 models + pgvector extension
│   ├── app/
│   │   ├── main.py                 # FastAPI app + GET /health
│   │   ├── settings.py             # Pydantic settings (ORDERING_ENABLED defaults to false)
│   │   ├── api/                    # routes: livekit.py (POST /api/livekit/token), auth.py, preferences.py, orders.py
│   │   ├── services/               # preferences.py, orders.py
│   │   ├── db/                     # session.py (Prisma client), repositories.py
│   │   └── swiggy_auth/            # oauth.py (OAuth 2.1 + PKCE), token_store.py (Fernet)
│   └── tests/
│       ├── test_health.py
│       └── test_livekit_token.py
├── agent/
│   ├── pyproject.toml
│   ├── agent.py                    # AgentSession wiring (Silero VAD, OpenAI STT/LLM, Kokoro TTS)
│   ├── tools/                      # Swiggy MCP tool wrappers and agent tools
│   ├── gate.py                     # confirmation gate and checkout state
│   ├── menu_match.py               # fuzzy match of heard dish names to menu items
│   ├── recommender.py              # pgvector ranking and filters
│   ├── guard.py                    # cheap regex domain guard and yes/no fast paths
│   ├── memory.py                   # one consolidated post-order memory update
│   └── tests/
│       └── test_imports.py
├── frontend/
│   ├── package.json
│   ├── vite.config.ts              # React + @tailwindcss/vite
│   ├── index.html
│   └── src/
│       ├── main.tsx
│       ├── App.tsx
│       ├── index.css               # @import "tailwindcss";
│       └── api.ts                  # backend API client stub
└── tests/
    └── audio/                      # recorded test orders (30 to 50)
```

### Data model

Defined in `backend/prisma/schema.prisma` (`postgresqlExtensions` with `vector`):

| Table | Model | Key columns |
| --- | --- | --- |
| `users` | `User` | `id`, `created_at` |
| `preferences` | `Preference` | `user_id`, `cuisines`, `spice_level`, `diet`, `budget`, `dislikes` |
| `orders` | `Order` | `id`, `user_id`, `swiggy_order_ref`, `status`, `total`, `placed_at` |
| `order_items` | `OrderItem` | `id`, `order_id`, `name`, `quantity`, `price` |
| `swiggy_tokens` | `SwiggyToken` | `user_id`, `encrypted_token`, `expires_at` |
| `dish_embeddings` | `DishEmbedding` | `id`, `user_id`, `dish_name`, `embedding` (`vector(512)`) |

HNSW index for cosine similarity search on `dish_embeddings`:

```sql
CREATE INDEX IF NOT EXISTS ix_dish_embeddings_embedding_hnsw
  ON dish_embeddings USING hnsw (embedding vector_cosine_ops);
```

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

   Copy `.env.example` to `.env` (never commit `.env`):

   ```bash
   cp .env.example .env
   ```

   Fill in `OPENAI_API_KEY`, `OPENAI_CHAT_MODEL`, and `TOKEN_ENCRYPTION_KEY` (generate one with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`). Keep `ORDERING_ENABLED=false` until the confirmation gate is tested end to end.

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

   Also create the HNSW index if not already applied:

   ```bash
   docker compose exec db psql -U app -d voicefood -c "CREATE INDEX IF NOT EXISTS ix_dish_embeddings_embedding_hnsw ON dish_embeddings USING hnsw (embedding vector_cosine_ops);"
   ```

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

# Frontend typecheck, build & lint
cd frontend && npm run build && npm run lint
```

Testing strategy:

- **Unit tests:** quantity normalization, the confirmation gate (including "cart changed since last summary"), fuzzy menu matcher, yes/no fast path with negation.
- **Audio test set:** record 30–50 real orders in `tests/audio/` from Indian, British, and American speakers, including dish names. Compute WER with `jiwer` to compare STT options.
- **No real orders in tests:** run against a local Swiggy MCP simulator and keep `ORDERING_ENABLED=false` by default.

---

## Voice agent wiring

Configured in `agent/agent.py`:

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

---

## Safety: the confirmation gate

Orders reported through Swiggy MCP have no sandbox and no cancel tool (**Verify** in current docs), so a wrong order is a real order to a real restaurant.

Rules:

- The model never sees the place-order tool. It can only call `request_checkout()`, which returns the cart summary.
- Ordering is off unless `ORDERING_ENABLED=true`.
- A spoken `"yes"` is not enough. The user must also tap **Confirm** in the app, sent to the backend or agent as a data message.
- Immediately before placing, re-fetch the cart. If it differs from the last summary the user heard, read out the corrected cart and ask again.
- Log every placed order reference.

```python
async def place_order(state):
    if not settings.ordering_enabled:
        return "Ordering is disabled in this environment."
    cart = await swiggy.get_cart()                      # always re-fetch
    if summary_hash(cart) != state.last_heard_summary_hash:
        state.awaiting_confirm = True
        return render_cart_summary(cart)                # read back and ask again
    if not state.ui_confirmed:
        return "Waiting for you to tap Confirm."
    return await swiggy.place_order(cart)
```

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
- [ ] Silero VAD behaves as needed with a per-turn STT model in your plugin version.
- [x] Kokoro time to first audio on your CPU (if too slow, try Piper). (~2.48s cold, ~1.21s warm for a short greeting)
- [ ] Kokoro-FastAPI custom pronunciation syntax.
- [ ] Your OpenAI credits put the account on a paid tier for the speech models.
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

---

## Roadmap

| Milestone | Goal |
| --- | --- |
| M0 (Done) | Compose up, Kokoro speaks, LiveKit session works, agent echoes a greeting |
| M1 | Full voice loop with GPT-Transcribe, LLM, and Kokoro, no tools. Measure per-stage latency |
| M2 | Swiggy simulator tools wrapped, cart flow end to end, menu fuzzy matching |
| M3 | Preferences and order history in Postgres, recommender with pgvector |
| M4 | Confirmation gate with the Confirm button, full tests, audio test set results |
| M5 | Real Swiggy OAuth after approval, ordering still gated and off by default |
| M6 | Containerize the API and the worker, deploy close to users, add monitoring |

---

## License

To be decided. Note that Piper (a fallback TTS option) is GPL-3.0.
