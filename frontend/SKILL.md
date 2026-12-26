---
name: speak2eat-frontend-design
description: Design system and build rules for every Speak2Eat frontend page, screen and component (React 19, TypeScript, Vite, Tailwind CSS v4, LiveKit). Use this whenever creating, restyling or reviewing any Speak2Eat UI - the voice stage, live transcript, cart panel, confirmation gate, taste profile, order history, Swiggy login, onboarding, landing page, empty or error states - even if the user only says "add a page", "make a component", "style this" or "make it look better". Also use it for copywriting inside the UI.
---

# Speak2Eat frontend design

Premium, simple, calm. The product is a voice conversation that ends in a real order, so the interface has one job: make it obvious who is speaking, what is in the cart, and when the user's tap is required. Everything else stays quiet.

Read this whole file before designing. Then follow the workflow in section 12.

---

## 1. Product analysis (what the design must serve)

| Question | Answer from the project README |
| --- | --- |
| What is it? | A voice agent that remembers taste, recommends one or two dishes, builds a Swiggy cart, reads it back, and orders only after an explicit confirmation. |
| Who uses it? | Indian users speaking Indian-accented English, likely on a phone, often hands busy, often hungry and impatient. |
| Primary job of the UI | Show the live voice state, the live transcript, the cart, and the Confirm / Cancel gate. |
| Highest-stakes moment | Confirmation. A wrong order is a real order to a real restaurant, and there is no cancel path. The Confirm button is a safety control, not a marketing button. |
| Trust risks | Voice leaves the device (hosted STT). The model must never be the source of totals. Orders may be disabled (`ORDERING_MODE=disabled`). Swiggy sessions expire (401). |
| Secondary screens | Taste profile, order history, Swiggy account connect, settings and privacy. |
| Constraints | Voice-first but never voice-only: anything that must be checked (items, total, payment) is shown on screen too. |

Design consequences:
1. Voice state is the hero. The cart is the second most important thing. Chrome is third.
2. The cart on screen comes from the backend (Swiggy's cart), never from the model's words and never from client-side math.
3. The Confirm control is the one place the design is allowed to be loud.
4. Failure states (expired login, rate limit, cart changed, ordering disabled) are designed screens, not afterthoughts.

---

## 2. Design direction: "Quiet kitchen"

A warm beige light background with crisp white surfaces, neutral charcoal ink, and a burnt-orange accent (or near-black surfaces with warm orange in dark mode). It should feel like a well-run restaurant pass: calm, precise, nothing decorative.

- Mood: calm, precise, warm only where it matters.
- Reference ideas that informed this (see section 14): turn-by-turn voice UIs that signal clearly whose turn it is with colour, copy and motion together; no avatar or face so attention stays on the exchange; confirmation read aloud and shown.
- Signature element: **the Plate / glowing mic disc**, a round voice indicator with soft concentric rings, `--shadow-glow` when active, and equaliser bars when listening. See section 6.
- Spend boldness in two places only: the Plate and the Confirm control. Everything else is quiet.

### Brand separation from Swiggy
Speak2Eat uses Swiggy's and Zomato's services but is not either brand. Do not use Swiggy orange (#FF5200) as a general UI accent or Gilroy typeface. Swiggy and Zomato operator logos are allowed inside the operator picker only.

---

## 3. Tokens (Tailwind CSS v4)

Put this in `frontend/src/index.css`. Semantic variables first, then expose them to Tailwind. Components use semantic names only (`bg-bg`, `text-ink`), never raw hex.

```css
@import "tailwindcss";

:root {
  --bg: #F6F1E7;        /* Beige: page background */
  --surface: #FFFFFF;   /* Panels, sheets */
  --ink: #221F1B;       /* Warm charcoal text */
  --ink-soft: #5E574E;  /* Secondary text */
  --line: #E4DDCF;      /* Soft hairlines, dividers, panel borders */
  --line-strong: #948A79; /* Interactive control borders */
  --live: #E3A008;      /* Turmeric: live voice state ONLY */
  --live-ink: #1F2428;  /* Text placed on --live */
  --accent: #C2410C;    /* Burnt orange accent */
  --accent-hover: #A8360A;
  --accent-ink: #FFFFFF;
  --go: #C2410C;        /* Confirm button fill */
  --go-ink: #FFFFFF;
  --alert: #C4262E;     /* Chilli: cart changed, errors, destructive */
  --alert-soft: #FBE6E7;
  --tint: #F9E1D2;      /* Soft orange tint: selected cards, info banners, badges */
  --tint-strong: #F3CBB1;
  --online: #15803D;    /* Header online status dot & text */
  --mark-bars: #1F2428;
  --mark-u: #FFFFFF;
  --shadow-card: 0 2px 10px -2px rgb(34 31 27 / 0.06), 0 1px 3px 0 rgb(34 31 27 / 0.04);
  --shadow-glow: 0 0 0 8px rgb(227 160 8 / 0.14), 0 10px 28px -4px rgb(227 160 8 / 0.35);
  --z-bar: 20;
  --z-menu: 30;
  --z-sheet: 40;
  --z-tab: 10;
  --dur-fast: 150ms;
  --dur-base: 220ms;
  --ease-out: cubic-bezier(0.16, 1, 0.3, 1);
}

/* Dark mode tokens are not yet implemented in frontend/src/index.css (light tokens only). */

@theme inline {
  --color-bg: var(--bg);
  --color-surface: var(--surface);
  --color-ink: var(--ink);
  --color-ink-soft: var(--ink-soft);
  --color-line: var(--line);
  --color-line-strong: var(--line-strong);
  --color-live: var(--live);
  --color-live-ink: var(--live-ink);
  --color-accent: var(--accent);
  --color-accent-hover: var(--accent-hover);
  --color-accent-ink: var(--accent-ink);
  --color-go: var(--go);
  --color-go-ink: var(--go-ink);
  --color-alert: var(--alert);
  --color-alert-soft: var(--alert-soft);
  --color-tint: var(--tint);
  --color-tint-strong: var(--tint-strong);
  --color-online: var(--online);
  --color-mark-bars: var(--mark-bars);
  --color-mark-u: var(--mark-u);
  --shadow-card: var(--shadow-card);
  --shadow-glow: var(--shadow-glow);

  --font-sans: "Bricolage Grotesque", "Noto Sans", ui-sans-serif, system-ui, sans-serif;

  --radius-field: 10px;   /* inputs, small controls */
  --radius-panel: 20px;   /* cart, sheets, panels */
  --radius-pill: 999px;   /* chips, primary buttons, the Plate */
}

html { background: var(--bg); color: var(--ink); font-family: var(--font-sans); }
```

Colour rules:
- **Turmeric (`--live`) is for the live voice state and the active-turn indicator only.** Never use it as a general accent, link colour, or text colour on a light background.
- **Chilli (`--alert`) is for things that need attention: cart changed, errors, ordering disabled.** Never decorative.
- Burnt orange (`--accent`/`--go`) is for primary actions, active states, and Confirm only — never for errors or live voice.
- Two-token line rule: `--line` is for decorative hairlines, dividers, `Panel` borders, `TopBar`, and `EmptyState`; `--line-strong` is for interactive control borders (`TextInput`, `Select`, unselected `Chip`, `Switch` off-state, secondary `Button`). `Skeleton` uses `--tint-strong`.
- Text-on-tint rule: text on `--tint` or `--tint-strong` is `--ink` (or `--accent-hover` if it must be orange); never `--accent` text on a tint.
- Pages sit on a plain flat `var(--bg)` with no decorative gradients, illustrations, or leaf art. Use `--shadow-glow` for the active mic disc only.
- Before shipping any new colour pairing, run a contrast check. Body text 4.5:1 minimum, large text and UI boundaries 3:1.

---

## 4. Typography

One family: **Bricolage Grotesque** (Google Fonts, variable with optical-size, width and weight axes). Load it with a real fallback stack (set above) and `font-display: swap`. Use the optical-size axis so small UI text and large headlines both look right.

| Role | Size / line-height | Weight | Notes |
| --- | --- | --- | --- |
| Display (landing only) | 56-64 / 1.05 | 600 | Tracking -0.02em |
| Page title | 32-40 / 1.1 | 600 | Tracking -0.015em |
| Section title | 20-24 / 1.25 | 600 | |
| Body | 16 / 1.5 | 400 | Max line length about 65 characters |
| UI label, caption | 13-14 / 1.4 | 500 | Sentence case. No all caps |
| Prices, totals, quantities | Match context | 500-600 | `font-variant-numeric: tabular-nums` always |

Rules:
- Sentence case everywhere. No tracked-out all-caps labels.
- Do not put a small label above every heading. Add a label only when it carries information.
- Do not highlight one word in a headline with a different colour or italic.
- Money: `new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 })`. This gives the correct Indian grouping.
- Dish names can include non-English words. Never apply auto-capitalisation or hyphenation to them.

---

## 5. Layout and spacing

- Base unit 4px. Common steps: 8, 12, 16, 24, 32, 48, 64.
- Mobile first (360px wide minimum), then expand. Content max-width 1120px, centred, generous side padding (16 on mobile, 32 on desktop).
- Left-aligned text everywhere except the Plate and its state label, which are centred.
- Use whitespace instead of borders to group. Use a hairline (`border-line`) only where it carries meaning, for example separating line items from the total.
- Not everything is a card. Panels (cart, gate sheet) are surfaces; lists and transcript are plain text on the page background.
- Radius is a hierarchy, not one value: field 10px, panel 20px, pill 999px. Do not apply one radius to everything.
- Shadows: use `--shadow-card` (`shadow-card`) only on cards, panels, sheets, the secondary button, the switch thumb, and the tab indicator; no shadows elsewhere (beyond `--shadow-glow` on the active Plate).

### Main screen (the session)

Mobile:
```text
+-------------------------+
| [Speak2Eat      •  BI ] |
| [pin Delivering to.. v] |
|                         |
|         ( Plate )       |
|        Listening        |
|   "one paneer wrap..."  |  live caption, 1 to 2 lines
|                         |
|  Transcript (scrolls)   |
|                         |
|  [ Cart: 2 items  Rs 340 ]  <- opens the cart sheet
|  [        mic         ] |
+-------------------------+
```

Desktop:
```text
+-----------------------------------------------+
| Speak2Eat | sun Greeting | [Delivering] | • |BI|
|                                               |
|   ( Plate )        |  Cart                    |
|   Listening        |  items, total, payment   |
|   live caption     |                          |
|                    |  [Cancel] [Confirm order]|
|   Transcript       |                          |
+-----------------------------------------------+
```

Left column about 55%, cart column about 45%. The cart column is empty-state friendly (see section 8).
- **Entry state (no session):** Plate ("Tap to start") + `"Start voice session"` (`go`, `lg`) and `"Continue with chat"` (`secondary`, `lg`, chat icon), stacked full-width on mobile and inline on desktop when space allows.
- **Voice mode:** Plate + `"End session"` (`secondary`, `md`) + `"Switch to chat"` (`ghost`, `sm`). The `"Conversation"` header sits above the log with the `"Show transcript"` `Switch` (`s2e.transcript`, default `false`) on the right.
- **Chat mode:** No Plate rendered. `"Conversation"` header has `"Switch to voice"` (`ghost`, `sm`) and `"End chat"` (`secondary`, `sm`) on the right with a hairline below; log is always visible (single `"Speak2Eat:"` typing indicator with three bouncing dots, static at three opacities for reduced motion), static suggestion chips (`"Something light"`, `"My usual"`, `"Under 300 rupees"`) when empty, and a 500-char auto-growing textarea composer with a 56px `go` send `IconButton`.
- **Header/log rules:** Hide the `"Conversation"` header when there is no session. Switching voice/chat keeps one LiveKit session and conversation log; switching to chat mutes/unpublishes the mic, and switching to voice requests mic permission only then.

---

## 6. The Plate (voice indicator)

A glowing golden mic disc with soft concentric rings and equaliser bars when listening (`--live` and `--shadow-glow` when active). Size: 168px on mobile, 224px on desktop.

Turn signalling must combine **colour, copy and motion** so the user never wonders whose turn it is. Always show the state as text under the Plate; never rely on colour alone.

| State (LiveKit agent state) | Rim | Inner | Motion | Label |
| --- | --- | --- | --- | --- |
| `disconnected` | 40% ink, flat | empty | none | Tap to start |
| `connecting` / `initializing` | dashed | empty | slow rotation | Connecting |
| `listening` | solid ink | `--live` fill, opacity follows mic level | rim scale follows mic level (max 1.06) | Listening |
| `thinking` | partial arc | empty | arc rotates | Thinking |
| `speaking` | solid ink | `--go` fill, softly | rim ripples with agent audio level | Speaking |
| awaiting confirm | solid ink | check mark | none | Waiting for your tap |
| `checkout_only` | — (voice/chat ended) | — | countdown timer | 5 minutes to confirm or cancel the existing cart after hitting a session limit |
| error / expired login | `--alert` | empty | none | Needs attention |

Details:
- If `thinking` lasts more than 3 seconds, change the label to a short holding line such as "Checking the menu". The agent also speaks a holding line on slow calls.
- Drive scale and opacity from audio level with `requestAnimationFrame`, not from React state on every frame.
- With `prefers-reduced-motion`, drop rotation and ripple. Keep the state label and a static fill change.
- The mic control sits below: one large round button (56px minimum) to start or end the session, plus a clear muted state. If push-to-talk is ever added, it is a separate mode with its own label.

---

## 7. Component recipes

**Primary button (Confirm order)**
- Pill, `bg-go text-go-ink`, 56px tall, full width on mobile, label "Confirm order".
- Disabled until the gate allows it. When disabled, show the reason in text directly above it (for example "Listen to the summary first"). Never leave a silent disabled button.
- Loading state: label becomes "Placing order" and the button is non-interactive.

**Secondary button (Cancel)**: text button, `text-ink`, underline on hover, 44px minimum hit area, sits beside or below Confirm, never styled to compete with it.

**Cart panel**
- Source of truth is the backend cart. Show a quiet skeleton ("Updating cart") between a voice change and the re-fetched cart. Never edit the cart locally.
- Each line: dish name, quantity, price (tabular numbers). Total on its own line, slightly larger. Payment method on the line below.
- No quantity steppers unless they send a command through the agent and wait for the re-fetched cart.
- Empty state: "Your cart is empty. Say what you'd like." with hint "Add items to review your order."
- Primary action: **Review order** (`variant="go" size="lg"`), which opens `/checkout` (and never triggers `Confirm order` automatically).

**Confirmation gate (`/checkout` route override, plus Home cart panel / mobile sheet)**
Sequence the UI must support:
1. Agent calls `request_checkout()`. On desktop and mobile, `/checkout` (`CheckoutPage.tsx`) overrides the inline-only sheet with a dedicated confirmation screen (`CheckoutSummary`, `ConfirmBar` with 56px `Confirm order`, `Cancel`, expiry countdown, `CartChangedAlert`, and order result) while keeping the exact same gate, focus, and single-use token rules; if cart or checkout payload is missing, `/checkout` redirects to `/`.
2. User taps **Confirm order**. Spoken "yes" alone never enables the placing step.
3. If the cart changed since the last summary the user heard, the view switches to the *cart changed* state: `--alert-soft` background, text "Your cart changed since I last read it out. Listen again, then confirm." Confirm stays disabled until the new summary has been read back.
4. On success: "Order placed" (or practice-mode status), the order reference, and "Saved to your history." (`history_saved` indicator).
5. On failure: say what happened and what to do (section 8).

Move keyboard focus into the sheet/heading when it opens and return it to the mic button when it closes. Trap focus while a `Sheet` is open.

**Practice-mode banner (`ORDERING_MODE=simulated`)**: a slim bar at the top of the session in tint tokens (`bg-tint`, `text-ink`, `border-tint-strong`) with a flask icon and title `"Practice mode"`: "You're ordering in a simulated environment. No real order will be placed." Derived from `s2e.status` `ordering_mode === "simulated"` only. Remove nothing else when it shows; the full flow stays usable.

**TopBar (header)**
- Floating bar (`bg-surface rounded-panel border border-line shadow-card`, `px-4 pt-[max(1rem,env(safe-area-inset-top))] sm:px-8` inside `max-w-page`), light theme only.
- `>= 1024px`: single row (~92–96px, `lg:min-h-24`): `BrandMark` (`Speak2` in `text-ink`, `Eat` in `text-accent`) + `onLogoClick`, divider, IST time-based icon + greeting (`Good morning/afternoon/evening[, FirstName]! 👋` + `Craving something delicious today?` with curved `--warm-stroke` underline), Fun Fact / Craving now card (`bg-tint`, local `food-bowl.svg` with accent strokes, overlapping `--warm` sparkle badge, 2 lines with bold `text-accent` key phrase), divider, compact `AddressChip` (`bg-tint border-tint-strong rounded-pill`, `text-accent` pin, `"Delivering to"` + label only e.g. `"Home"`, plain chevron), divider, and 48px `bg-tint` `Avatar` button with bottom-right status indicator (distinct shape per state + `sr-only` text for `Online`, `Reconnecting`, `Offline`; no visible `"Online"` text).
- `640–1023px`: two-row layout so nothing crowds — Row 1 holds `BrandMark`, compact greeting (with emoji, no subtitle), `AddressChip`, and `Avatar` with status dot; Row 2 shows the Fun Fact / Craving now card spanning full width below.
- `< 640px`: Row 1 has `BrandMark` left and `Avatar` (with bottom-right status dot) right; Row 2 has full-width `AddressChip`; Row 3 shows the Fun Fact / Craving now card full width with no horizontal scroll at 360px; greeting text is hidden.
- `UserMenu` menu header shows `displayName` + `email`, then `"Food app: <Operator> (practice)"` above `"Switch operator"`, `"Sign out"`, and `"Delete my data"`. Approved header-only overrides: `shadow-card` on the floating bar, `bg-tint` on `AddressChip`/`Avatar`, `text-accent` on `"Eat"`, and `--online` green status dot on the bottom-right of the avatar with a screen-reader label (no `"Online"` text). No `--live` or `--alert` in the header.
- **Approved Home header exceptions**: waving hand emoji after the greeting name, curved accent stroke (`--warm-stroke`) under the greeting subtitle, local food bowl image (`frontend/src/assets/food-bowl.svg`) with small accent strokes, sparkle icon inside the overlapping `"Fun Fact"` / `"Craving now"` badge (`--warm` / `--warm-ink` — never `--live`).
- **Approved animation exception (header insight card)**: auto-rotates through up to 3 cards every 5 seconds with a short fade (fixed height so the header never jumps; no rotation with 1 card). Pauses on hover, keyboard focus, hidden tab, or via the 44px pause/play control. Under `prefers-reduced-motion`, auto-rotation is disabled and previous/next controls are shown. Rotations are not announced via `aria-live`.

**Transcript**
- Plain text on the page background. User lines right-aligned or marked "You", agent lines left-aligned or marked "Speak2Eat". Pick one convention and keep it.
- Interim speech shows in `--ink-soft` and firms up when final.
- Dish names heard with low confidence get a small inline question (see fuzzy match): "Did you mean chicken 65 biryani?" with two plain buttons, "Yes" and "No".
- `aria-live="polite"` on the transcript container.

**Chips (taste profile)**: pill, 1px `--line` border, 36px tall, selected state fills `--ink` with `--bg` text. Used for cuisines, diet, dislikes. Spice level and budget use a segmented control, not chips.

**Inputs**: 48px tall, `radius-field`, 1px `--line` border, label above, helper text below. Focus ring 2px `--ink` with 2px offset.

**Order history (`/history` route override, Home sidebar, and mobile Sheet History tab)**: `HistoryPage` (`/history`) overrides the Home-only sidebar with a dedicated `AppShell` + `PracticeBanner` + `Back to voice` (`min-h-11`) page reusing `OrderHistoryList` with no shadows. Each row shows `en-IN` date and time (`Asia/Kolkata`), `restaurant_name`, item names as `"2 × Masala dosa"` (plain text only, never HTML), and the `Money` total (`en-IN` INR, `tabular-nums`). Show a neutral `"Practice"` badge only when the row's `status` is `SIMULATED` (never from the current mode). `FAILED` and unknown statuses use neutral badges (chilli is reserved for live errors). Never display `idempotency_key` or provider internals. Support loading `Skeleton`, error `Banner` with `Retry`, `EmptyState` with a link back to Home, cursor-based `"Load more"` keeping focus on the button, and `aria-live="polite"` status announcements.

**Taste profile (`/profile` route, `ProfilePage.tsx`)**:
- Structured editors only (no free-text prompt injection surface): `Diet` (chips), `Allergies` (chips), `Spice` (segmented control), `Cuisines` (chips), `Budget` (segmented presets), and `Dislikes` (validated lowercase alphanumeric/hyphen input + `Add`/remove chips).
- `Favorite restaurants` and `Favorite dishes` sections show saved/order-derived items with `min-h-11` `Remove` actions; `Wipe taste data` opens a focus-trapped `Sheet` (`Escape` closes and restores focus).
- Show `Skeleton` loaders on initial fetch, inline `Banner` errors with `Retry`, and `aria-live="polite"` feedback on save/wipe.

**Toasts**: sparing. Only for completed user actions ("Preferences saved"). Errors that block progress are inline, not toasts.

---

## 8. Content and copy

Voice of the product: plain, warm, short. Sentence case. Active verbs. Name things by what the user understands.

- Same action, same word, everywhere: "Confirm order" on the button, "Order confirmed" in the status line, "Order confirmed" in history.
- Say prices as the user hears them: "Rs 340" is fine in speech, use the rupee symbol in the UI.
- Errors say what happened and what to do. They do not apologise at length and are never vague.

| Situation | Copy |
| --- | --- |
| First visit, mic needed | "Speak2Eat needs your microphone to hear your order." |
| Privacy line (show before first mic use, link to settings) | "Your voice is sent to OpenAI to turn it into text. It is not stored by Speak2Eat." (Confirm the storage claim against actual behaviour before publishing.) |
| Mic blocked | "Microphone is blocked. Allow it in your browser settings, then tap to start." |
| Swiggy login expired (401) | "Your Swiggy login expired. Log in again to keep ordering." with button "Log in to Swiggy" |
| Slow tool call | "Checking the menu" (label), agent speaks a short holding line |
| Rate limited (429) | "Swiggy is busy. Trying again in a few seconds." Only when it is a per-minute limit |
| Cart changed | "Your cart changed since I last read it out. Listen again, then confirm." |
| Ordering simulated | "You're ordering in a simulated environment. No real order will be placed." |
| Order failed | "The order did not go through. Nothing was charged. Check your cart and try again." Only say "Nothing was charged" if that is verified for the failure type. |
| Empty history | "No orders yet. Your first one will show up here." |
| Connection lost | "Connection lost. Reconnecting." then "Back online." |

---

## 9. Motion

- One orchestrated moment: when the session starts, the Plate rim draws in once. Nothing else animates on page load.
- All other motion answers a user action or a state change: sheet opens, cart updates, Plate state changes.
- Durations 150-250ms, ease-out. Sheets slide 12px and fade; nothing bounces.
- No scroll-triggered fade-ins, no hover lift on every card, no looping decorative animation.
- Respect `prefers-reduced-motion` everywhere. Keep information (labels, fills) when motion is removed.

---

## 10. Accessibility and quality floor

- Keyboard reachable: mic, Confirm, Cancel, chips, history. Visible focus ring everywhere.
- Hit areas 44px minimum; Confirm and mic 56px.
- State is never colour-only: Plate label, cart-changed text, and error text always accompany colour.
- Screen readers: transcript `aria-live="polite"`; the confirmation sheet is `role="dialog"` with `aria-modal="true"`, a title, and the summary read in order; price and total use real text, not images.
- Support light and dark via `prefers-color-scheme`. Test both. (Known gap: dark mode tokens are not implemented in `index.css`.)
- Works at 360px wide with no horizontal scroll. Test with browser zoom at 200%.
- Safe-area insets for the bottom controls on phones (`env(safe-area-inset-bottom)`).
- Voice-first does not mean voice-only. Anything the user must verify is visible as text.

---

## 11. Implementation notes (React 19, TypeScript, LiveKit)

- Stack already in the repo: Vite, Tailwind v4 (`@tailwindcss/vite`), `livekit-client`, `@livekit/components-react`, `@tanstack/react-query`, `oxlint`. Do not add a UI kit or CSS-in-JS.
- Take the voice state from `useVoiceAssistant()` in `@livekit/components-react` (states include disconnected, connecting, initializing, listening, thinking, speaking). Verify the state names against the installed version before wiring the Plate.
- **React StrictMode runs effects twice in dev.** Start the LiveKit session, greeting and any order setup behind `useRef` single-flight flags. On unmount set an `isUnmountedRef`, detach handlers, then disconnect and stop mic tracks. This prevents duplicate greetings and duplicate orders.
- Server data (preferences, history, practice-mode flag) goes through react-query hooks in `src/api.ts`. The cart and gate state come from the agent via LiveKit data messages, not from react-query polling.
- The Confirm tap sends a data message to the agent or backend. Never put any "place order" call directly behind a button that skips the gate.
- Keep components small and in `src/components/`; one file per component; props typed; no default prop values that hide missing data.
- Run `npm run build && npm run lint && npm test` (use `npm.cmd` on Windows) before reporting done.

---

## 12. Workflow for any new Speak2Eat page or component

1. **Name the job.** One sentence: what does this screen let the user do, and what is the riskiest thing on it?
2. **Pick from this system.** Tokens (3), type (4), layout (5), recipes (7). If something is missing, extend the system here and say so; do not invent one-off styles.
3. **Plan briefly.** List the screen's states (empty, loading, ready, error, disabled) and sketch the layout as ASCII before coding.
4. **Build mobile first**, then desktop. Include every state from step 3.
5. **Write the copy** with the table in section 8. Reuse existing words for existing actions.
6. **Critique.** Remove one decorative thing. Check the avoid list (section 13). Check light and dark, 360px, keyboard, reduced motion.
7. **Report** in two sentences: what was built, and any assumption (for example a state you guessed).

### Definition of done
- [ ] Uses semantic tokens only; no raw hex in components
- [ ] All states designed: empty, loading, ready, error, disabled
- [ ] Turmeric used only for live voice state; chilli only for attention
- [ ] Cart and totals come from the backend, not computed or typed by the client
- [ ] Confirm cannot be triggered without the gate conditions, and shows why when disabled
- [ ] Passes keyboard, focus, contrast, reduced-motion and 360px checks
- [ ] Copy is sentence case, active, consistent with existing action names
- [ ] Build and lint pass

---

## 13. Avoid list (common generic-design tells)

- Never use Swiggy orange (`#FF5200`), Gilroy, or the Swiggy logo outside the operator picker (Speak2Eat intentionally uses a beige light background `#F6F1E7` with a burnt-orange accent `#C2410C`).
- Near-black background with one acid-green or neon accent.
- Sparkle icons for the AI.
- All-caps tracked eyebrow labels, spaced em-dash labels, middle-dot meta strings, arrows appended to button text.
- Numbered 01 / 02 / 03 markers where the content is not a sequence.
- Emoji as food art; stock photos of food; decorative blobs or leaf art.
- Fade-and-slide entrance on every section; hover lift on every card.
- Modals for non-critical messages; toasts for blocking errors.
- Any colour, copy or motion that makes the cart look final before the gate has passed.

---

## 14. Research basis (for future revisions)

Short notes on what shaped these choices, so later edits keep the intent:
- Turn-by-turn voice UIs work best with no face or avatar; clear turn signalling combines colour, copy and motion; show progress so users know where they are. Source: "8 voice AI UX patterns" (uxdesign.cc).
- Voice-only users cannot scroll back, so important details are repeated in the next turn and are best also shown or sent as text. Same source. This is why the cart and total are always on screen.
- Swiggy's current brand guidance leads with `#FF5200` orange and uses the Gilroy typeface. Speak2Eat deliberately uses a darker burnt orange (`#C2410C` / `#F2793A`) with neutral charcoal ink so it stays visually distinct from Swiggy.
- Premium AI-assistant concepts on design showcase sites lean heavily on glowing spheres and dark backdrops, which is the cliche to avoid. That is the reason for the Plate.
- Revisit this section when the product gains new surfaces (payments, addresses, multi-language voice).
