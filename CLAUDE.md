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
