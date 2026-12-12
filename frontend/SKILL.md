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

A light, airy, almost clinical-clean surface with a deep leaf-green ink and one warm spice accent. It should feel like a well-run restaurant pass: calm, precise, nothing decorative.

- Mood: calm, precise, warm only where it matters.
- Reference ideas that informed this (see section 14): turn-by-turn voice UIs that signal clearly whose turn it is with colour, copy and motion together; no avatar or face so attention stays on the exchange; confirmation read aloud and shown.
- Signature element: **the Plate**, a round rim (a thali seen from above) that is the voice indicator. It replaces the generic glowing orb. See section 6.
- Spend boldness in two places only: the Plate and the Confirm control. Everything else is quiet.

### Brand separation from Swiggy
Speak2Eat uses Swiggy's service but is not Swiggy. Do not use Swiggy orange (#FF5200 in its current brand book), its Gilroy typeface, or its logo. Swiggy's own sub-brands each take a distinct lead colour with orange as a supporting colour, which is a good reason to keep Speak2Eat visually separate. A plain text mention such as "Orders are placed through Swiggy" is fine. Check the Swiggy Builders Club terms before using any Swiggy logo.

---

## 3. Tokens (Tailwind CSS v4)

Put this in `frontend/src/index.css`. Semantic variables first, then expose them to Tailwind. Components use semantic names only (`bg-bg`, `text-ink`), never raw hex.

```css
@import "tailwindcss";

:root {
  --bg: #F6F7F4;        /* Chalk: page background */
  --surface: #FFFFFF;   /* Panels, sheets */
  --ink: #16382B;       /* Leaf: text and primary actions */
  --ink-soft: #4F6258;  /* Secondary text */
  --line: #DDE3DC;      /* Hairlines, input borders */
  --live: #E3A008;      /* Turmeric: live voice state ONLY */
  --live-ink: #16382B;  /* Text placed on --live */
  --go: #16382B;        /* Confirm button fill */
  --go-ink: #F6F7F4;
  --alert: #B8361F;     /* Chilli: cart changed, errors, destructive */
  --alert-soft: #F8E7E3;
}

@media (prefers-color-scheme: dark) {
  :root {
    --bg: #0E1A14;
    --surface: #15251D;
    --ink: #EAF0E9;
    --ink-soft: #9DB0A3;
    --line: #25382E;
    --live: #F0B429;
    --live-ink: #0E1A14;
    --go: #8FD5AE;
    --go-ink: #0E1A14;
    --alert: #F08A75;
    --alert-soft: #2E1C17;
  }
}

@theme inline {
  --color-bg: var(--bg);
  --color-surface: var(--surface);
  --color-ink: var(--ink);
  --color-ink-soft: var(--ink-soft);
  --color-line: var(--line);
  --color-live: var(--live);
  --color-live-ink: var(--live-ink);
  --color-go: var(--go);
  --color-go-ink: var(--go-ink);
  --color-alert: var(--alert);
  --color-alert-soft: var(--alert-soft);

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
- Leaf (`--ink`/`--go`) carries text, borders of focus, and the Confirm action.
- No gradients as decoration. No tinted-shadow glow. No pure `#000`.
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
- Shadows: almost none. Use one soft elevation only for the gate sheet, so it reads as sitting above the page.

### Main screen (the session)

Mobile:
```text
+-------------------------+
|  Speak2Eat       [menu] |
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
| Speak2Eat                        history  you |
|                                               |
|   ( Plate )        |  Cart                    |
|   Listening        |  items, total, payment   |
|   live caption     |                          |
|                    |  [Cancel] [Confirm order]|
|   Transcript       |                          |
+-----------------------------------------------+
```

Left column about 55%, cart column about 45%. The cart column is empty-state friendly (see section 8).

---

## 6. The Plate (voice indicator)

A circle outline (the rim of a plate seen from above) with a smaller inner circle. SVG or a single `<div>` with border-radius 999px. Size: 168px on mobile, 224px on desktop. 2px rim in `--ink` at rest.

Turn signalling must combine **colour, copy and motion** so the user never wonders whose turn it is. Always show the state as text under the Plate; never rely on colour alone.

| State (LiveKit agent state) | Rim | Inner | Motion | Label |
| --- | --- | --- | --- | --- |
| `disconnected` | 40% ink, flat | empty | none | Tap to start |
| `connecting` / `initializing` | dashed | empty | slow rotation | Connecting |
| `listening` | solid ink | `--live` fill, opacity follows mic level | rim scale follows mic level (max 1.06) | Listening |
| `thinking` | partial arc | empty | arc rotates | Thinking |
| `speaking` | solid ink | `--go` fill, softly | rim ripples with agent audio level | Speaking |
| awaiting confirm | solid ink | check mark | none | Waiting for your tap |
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
- Empty state: "Your cart is empty. Say what you feel like eating." Plain text, no illustration.

**Confirmation gate (`/checkout` route override, plus Home cart panel / mobile sheet)**
Sequence the UI must support:
1. Agent calls `request_checkout()`. On desktop and mobile, `/checkout` (`CheckoutPage.tsx`) overrides the inline-only sheet with a dedicated confirmation screen (`CheckoutSummary`, `ConfirmBar` with 56px `Confirm order`, `Cancel`, expiry countdown, `CartChangedAlert`, and order result) while keeping the exact same gate, focus, and single-use token rules; if cart or checkout payload is missing, `/checkout` redirects to `/`.
2. User taps **Confirm order**. Spoken "yes" alone never enables the placing step.
3. If the cart changed since the last summary the user heard, the view switches to the *cart changed* state: `--alert-soft` background, text "Your cart changed since I last read it out. Listen again, then confirm." Confirm stays disabled until the new summary has been read back.
4. On success: "Order placed" (or practice-mode status), the order reference, and "Saved to your history." (`history_saved` indicator).
5. On failure: say what happened and what to do (section 8).

Move keyboard focus into the sheet/heading when it opens and return it to the mic button when it closes. Trap focus while a `Sheet` is open.

**Practice-mode banner (`ORDERING_MODE=simulated`)**: a slim bar at the top of the session in neutral tokens (`bg-surface`, `text-ink`, `border-line`): "Practice mode: orders are simulated, nothing is sent to Swiggy." Derived from `s2e.status` `ordering_mode === "simulated"` only. Remove nothing else when it shows; the full flow stays usable.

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
| Ordering simulated | "Practice mode: orders are simulated, nothing is sent to Swiggy." |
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
- Support light and dark via `prefers-color-scheme`. Test both.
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
- Run `npm run build && npm run lint` before reporting done.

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

- Warm cream background with a terracotta or clay accent. That is the default look of generated pages and it also sits too close to Swiggy's orange and "salt" tint.
- Near-black background with one acid-green or neon accent.
- A glowing gradient orb or sparkle icon for the AI. Use the Plate.
- Identical rounded cards with the same grey shadow for every block.
- All-caps tracked eyebrow labels, spaced em-dash labels, middle-dot meta strings, arrows appended to button text.
- Numbered 01 / 02 / 03 markers where the content is not a sequence.
- Emoji as food illustration; stock photos of food; decorative blobs.
- Fade-and-slide entrance on every section; hover lift on every card.
- Modals for non-critical messages; toasts for blocking errors.
- Any colour, copy or motion that makes the cart look final before the gate has passed.

---

## 14. Research basis (for future revisions)

Short notes on what shaped these choices, so later edits keep the intent:
- Turn-by-turn voice UIs work best with no face or avatar; clear turn signalling combines colour, copy and motion; show progress so users know where they are. Source: "8 voice AI UX patterns" (uxdesign.cc).
- Voice-only users cannot scroll back, so important details are repeated in the next turn and are best also shown or sent as text. Same source. This is why the cart and total are always on screen.
- Swiggy's current brand guidance leads with orange and a light warm "salt" tint, uses the Gilroy typeface, and gives each sub-brand (Dineout, Instamart, Scenes) its own lead colour. Source: Swiggy brand guidelines PDFs on swiggy.com. This is why Speak2Eat avoids orange, cream and Gilroy.
- Premium AI-assistant concepts on design showcase sites lean heavily on glowing spheres and dark gradients, which is the cliche to avoid. That is the reason for the Plate.
- Revisit this section when the product gains new surfaces (payments, addresses, multi-language voice).
