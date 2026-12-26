# Speak2Eat — Frontend Design Context

> Single-source design and engineering handoff for redesigning every Speak2Eat page without opening the codebase. Every token, class string, prop, state, and copy string below is taken directly from the repository (`frontend/src/**`, `frontend/SKILL.md`, `frontend/index.html`, `frontend/vite.config.ts`, `CLAUDE.md`, `README.md`). Where a CSS token is not defined in `frontend/src/index.css`, it is marked **not defined**.

---

## 1. Design Principles ("Quiet Kitchen")

**Intent & Tone**
- **Quiet Kitchen**: A warm beige light background with crisp white surfaces, neutral charcoal ink, and a burnt-orange accent (near-black surfaces with warm orange in dark mode). Calm, precise, nothing decorative—like a well-run restaurant pass.
- **Voice-first, never voice-only**: Anything the user must verify (items, quantities, total, delivery address, payment method) is shown on screen in real text.
- **Spend boldness in two places only**: **the Plate** (voice indicator) and **the Confirm order button** (`variant="go"`, 56px). Everything else stays quiet.
- **Signature element**: **The Plate** (`PlateIndicator`), a round rim (a thali seen from above) that replaces the generic glowing AI orb.

**Required Rules (`frontend/SKILL.md` & `CLAUDE.md`)**
- Use semantic tokens only (`bg-bg`, `text-ink`, etc.)—never raw hex values in components.
- Turmeric (`--live`) is **only** for the live voice state (`listening`) and active-turn indicator. Never use it as a general accent, link colour, or text colour on a light background.
- Chilli (`--alert`) is **only** for things that need attention: cart changed, live errors, destructive actions. Never decorative (past `FAILED` orders in history use neutral badges).
- Burnt orange (`--accent` / `--go`) is for primary actions, active states, and Confirm only — never for errors or live voice.
- Two-token line rule: `--line` is for decorative hairlines, dividers, `Panel`, `TopBar`, and `EmptyState`; `--line-strong` is for interactive control borders (`TextInput`, `Select`, unselected `Chip`, `Switch` off-state, secondary `Button`). `Skeleton` uses `--tint-strong`.
- Text-on-tint rule: text on `--tint` or `--tint-strong` is `--ink` (or `--accent-hover` if it must be orange); never `--accent` text on a tint.
- Pages sit on a plain flat `var(--bg)` with no decorative gradients or leaf art.
- Sentence case everywhere. No all-caps tracked eyebrow labels.
- Tabular numerals (`tabular-nums`) on all prices, totals, quantities, and countdowns.
- Money formatted via `Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 })` (or 2 decimals when `paise` prop is used).
- Cart and totals always come from the backend/agent (`s2e.cart`), never computed as client-side truth or from LLM text.
- Confirmation is a safety control: spoken `"yes"` never places an order; the user must tap **Confirm order** after hearing the summary.
- When **Confirm order** is disabled, display the reason in text directly above it.
- Minimum hit area: `44px` (`min-h-11` / `h-11 w-11`) for interactive controls; `56px` (`min-h-14` / `h-14 w-14`) for Confirm and primary voice/submit actions.
- Respect `prefers-color-scheme` (light + dark) and `prefers-reduced-motion`.
- Mobile-first at `360px` minimum width with zero horizontal scroll and `env(safe-area-inset-bottom)` padding on bottom bars/sheets.

**Forbidden (`frontend/SKILL.md` Avoid List & Brand Separation)**
- **Brand separation from Swiggy**: Do **not** use Swiggy orange (`#FF5200`), the Gilroy typeface, or the Swiggy logo. Plain text mentions (e.g. `"Practice mode: orders are simulated, nothing is sent to Swiggy."`) are allowed.
- No near-black background with acid-green/neon accent.
- No glowing gradient orb, sparkle icon, or avatar/face for the AI.
- No decorative gradients, no leaf art or decorative blobs, no pure `#000`.
- No identical rounded cards with drop shadows for every block (lists and transcript sit on `--bg`; only panels/sheets use `--surface`). `shadow-card` is allowed only on cards, panels, sheets, the secondary button, the switch thumb, and the tab indicator; no shadows elsewhere (beyond `shadow-glow` on the active Plate).
- No spaced em-dash labels, middle-dot meta strings (where avoidable), arrows appended to button text, or numbered `01 / 02 / 03` markers.
- No emoji as food art, stock photos of food, or decorative blobs.
- No scroll-triggered fade-ins, hover lift on cards, or looping decorative animations.
- No modals for non-critical messages; no toasts for blocking errors (errors are inline `Banner`s).
- No auto-capitalisation or hyphenation on dish names.

---

## 2. Design Tokens (`frontend/src/index.css`)

`frontend/src/index.css` imports Tailwind CSS v4 (`@import "tailwindcss";`) and maps CSS custom properties inside `@theme inline`.

### Colour Tokens

| CSS Variable | Tailwind Token | Light (`:root` / `[data-theme="light"]`) | Dark (`prefers-color-scheme: dark` / `[data-theme="dark"]`) | Meaning / Restriction |
| --- | --- | --- | --- | --- |
| `--bg` | `--color-bg` (`bg-bg`) | `#F6F1E7` | `#0F1113` | Beige / near-black plain flat page background |
| `--surface` | `--color-surface` (`bg-surface`) | `#FFFFFF` | `#1A1D20` | Panels, sheets, inputs, cards |
| `--ink` | `--color-ink` (`text-ink`) | `#221F1B` | `#F3F4F5` | Primary text, focus ring |
| `--ink-soft` | `--color-ink-soft` (`text-ink-soft`) | `#5E574E` | `#A3ABB2` | Secondary text, hints, interim transcript |
| `--line` | `--color-line` (`border-line`) | `#E4DDCF` | `#2C3136` | Decorative hairlines, dividers, `Panel`, `TopBar`, `EmptyState` |
| `--line-strong` | `--color-line-strong` (`border-line-strong`) | `#948A79` | `#6B747C` | Interactive control borders (`TextInput`, `Select`, `Chip`, `Switch`, secondary `Button`) |
| `--live` | `--color-live` (`bg-live`) | `#E3A008` | `#F0B429` | **RESTRICTED**: Turmeric — live voice state (`listening` / `Badge variant="live"`) ONLY |
| `--live-ink` | `--color-live-ink` (`text-live-ink`) | `#1F2428` | `#0F1113` | Text placed on `--live` |
| `--accent` | `--color-accent` (`bg-accent`) | `#C2410C` | `#F2793A` | Burnt orange primary/active fill |
| `--accent-hover` | `--color-accent-hover` (`hover:bg-accent-hover`) | `#A8360A` | `#FF8D52` | Primary/Confirm hover fill; orange text on tint |
| `--accent-ink` | `--color-accent-ink` (`text-accent-ink`) | `#FFFFFF` | `#0F1113` | Text placed on `--accent` |
| `--go` | `--color-go` (`bg-go`) | `#C2410C` | `#F2793A` | Confirm button fill & speaking Plate inner fill |
| `--go-ink` | `--color-go-ink` (`text-go-ink`) | `#FFFFFF` | `#0F1113` | Text placed on `--go` |
| `--alert` | `--color-alert` (`text-alert`, `border-alert`) | `#C4262E` | `#FF7B7F` | **RESTRICTED**: Chilli — cart changed, live errors, destructive actions ONLY |
| `--alert-soft` | `--color-alert-soft` (`bg-alert-soft`) | `#FBE6E7` | `#2E1618` | Background for alert banners & danger buttons |
| `--tint` | `--color-tint` (`bg-tint`) | `#F9E1D2` | `#2A1A12` | Soft tint for info banners, badges, unselected chips |
| `--tint-strong` | `--color-tint-strong` (`bg-tint-strong`) | `#F3CBB1` | **not implemented** | Selected operator card, `Skeleton` blocks |
| `--online` | `--color-online` (`text-online`, `bg-online`) | `#15803D` | **not implemented** | Header online status dot & text |
| `--mark-bars` | `--color-mark-bars` (`stroke-mark-bars`) | `#1F2428` | **not implemented** | `BrandMark` bars (theme-independent) |
| `--mark-u` | `--color-mark-u` (`stroke-mark-u`) | `#FFFFFF` | **not implemented** | `BrandMark` U-shape and stem (theme-independent) |

> **Note:** Dark mode tokens are **not yet implemented** in `frontend/src/index.css` (light tokens only).

### Radius, Layout, Typography & Other CSS Variables

| Category | CSS Variable | Value in `index.css` | Notes |
| --- | --- | --- | --- |
| Font family | `--font-sans` | `"Bricolage Grotesque", "Noto Sans", ui-sans-serif, system-ui, sans-serif` | Applied to `html` |
| Radius (field) | `--radius-field` | `10px` | Inputs, small controls, menu items, address rows |
| Radius (panel) | `--radius-panel` | `20px` | `Panel`, `Sheet`, `UserMenu` dropdown |
| Radius (pill) | `--radius-pill` | `999px` | `Button`, `IconButton`, `Badge`, `Switch`, `AddressChip`, chips |
| Container | `--container-page` | `1120px` | Exposed as `max-w-page` |
| Spacing tokens | — | **not defined** | Uses Tailwind default 4px scale (`gap-1`..`gap-8`, `px-4`, `sm:px-8`, `p-5`) |
| Font size tokens | — | **not defined** | Uses Tailwind default scale (`text-xs`..`text-3xl`) |
| Line height tokens | — | **not defined** | Uses Tailwind default line heights (`leading-relaxed` in `TranscriptList`) |
| Font weight tokens | — | **not defined** | Uses Tailwind utilities (`font-medium`, `font-semibold`) |
| Motion / animations | `--dur-fast`, `--dur-base`, `--ease-out`, `--animate-dance`, `--animate-toast-in`, `--animate-toast-out` | `150ms`, `220ms`, `cubic-bezier(0.16, 1, 0.3, 1)` | Plus `@keyframes typing-dot` for chat typing indicator |
| Z-index tokens | `--z-tab`, `--z-bar`, `--z-menu`, `--z-sheet` | `10`, `20`, `30`, `40` | Exposed in `index.css` |

---

## 3. Typography

- **Font Stack**: `"Bricolage Grotesque", "Noto Sans", ui-sans-serif, system-ui, sans-serif` (`--font-sans` in `index.css`, applied to `html`).
- **Loading (`frontend/index.html`)**: Preconnects to `https://fonts.googleapis.com` and `https://fonts.gstatic.com` (`crossorigin`), loads Google Fonts stylesheet:
  `https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,400..600&family=Noto+Sans:wght@400;500;600&display=swap`
  (`display=swap` enabled).

### Type Scale in Use (Codebase vs `SKILL.md`)

| Role | Classes Used in Code | `SKILL.md` Target | Weight | Where Used |
| --- | --- | --- | --- | --- |
| Page title | `text-3xl font-semibold tracking-tight` (or `text-2xl sm:text-3xl`) | `32-40 / 1.1`, `-0.015em` | `600` (`font-semibold`) | `LoginPage` (`h1`), `HistoryPage` (`h1`), `ProfilePage` (`h1`), `OperatorPage` (`h2`), `KitPage` (`h1`) |
| Brand / TopBar wordmark | `text-lg font-semibold tracking-tight text-ink` (`Speak2` + `text-accent` `Eat`) | — | `600` | `TopBar` (`Speak2Eat`) |
| Section / Panel title | `text-xl font-semibold` or `text-2xl font-semibold` or `text-lg font-semibold` | `20-24 / 1.25` | `600` | `CartPanel`, `Sheet`, `OperatorCard` (`text-xl`); `CheckoutSummary` (`text-2xl`); `OrderHistoryList`, `ProfilePage` panels (`text-lg`); `ProfilePage` form sections (`text-base`) |
| Body | `text-base` (`leading-relaxed` in transcript) | `16 / 1.5`, `~65ch` max | `400` | `TranscriptList` (`max-w-[65ch]`), `CartLine`, `ConnectStep` |
| UI label / caption / helper | `text-sm font-medium` or `text-sm text-ink-soft` or `text-xs` | `13-14 / 1.4` | `500` (`font-medium`) | `Field` label/hint/error, `PlateIndicator` label, `AddressChip`, `UserMenu` items, `Badge` (`text-xs`) |

### Number & Money Styling
- `Money` (`src/components/ui/Money.tsx`): Always applies `tabular-nums`.
  - When `amount` (rupees) is passed: `new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 })` (e.g. `₹340`, `₹1,23,456`).
  - When `paise` is passed: divides by `100` and formats with `minimumFractionDigits: 2, maximumFractionDigits: 2` (e.g. `₹140.00`).
- Quantities (`×2`), item counts (`3 items`), and countdowns (`Expires in 1:59`) use `tabular-nums`.

---

## 4. Layout System

- **Breakpoints**: Tailwind v4 defaults — `sm` (`640px`) and `md` (`768px`). Mobile-first starting at `360px`.
- **Max Widths**:
  - `max-w-page` (`1120px`) in `AppShell`, `TopBar`, and `PracticeBanner`.
  - `max-w-md` (`LoginPage`, `RequireAuth`/`App` loading skeletons, `VoicePanel` controls, `AddressChip` desktop).
  - `max-w-lg` (`Sheet` dialog panel).
  - `max-w-xl` (`CheckoutPage`).
  - `max-w-2xl` (`HistoryPage`, `ProfilePage`).
  - `max-w-6xl` (`KitPage` dev gallery).
- **TopBar (`src/components/TopBar.tsx`)**:
  - Floating rounded bar (`bg-surface rounded-panel border border-line shadow-card`, `px-4 pt-[max(1rem,env(safe-area-inset-top))] sm:px-8`), ~80px (`lg:min-h-20`) on desktop.
  - `>= 1024px`: single row with `BrandMark`, divider, inline SVG sun + `useGreeting` (title + subtitle), divider, `AddressChip`, `useOnlineStatus` (`Online`/`Reconnecting`/`Offline`), divider, and `UserMenu` 48px `Avatar`.
  - `640–1023px`: single row hiding the first divider and greeting subtitle.
  - `< 640px`: Row 1 `BrandMark` left, status dot (no text) + `Avatar` right; Row 2 full-width `AddressChip`; greeting hidden.
- **Home Grid (`src/App.tsx`)**:
  - `grid grid-cols-1 gap-8 pb-20 md:grid-cols-[55fr_45fr] md:items-start md:pb-0`
  - Left (`55%`): `VoicePanel` + privacy notice footer.
  - Right (`45%`, `hidden md:flex flex-col gap-6`): `CartPanel` + `OrderHistoryList`.
- **Sticky Mobile Cart Bar (`src/components/MobileCartBar.tsx`)**:
  - `fixed inset-x-0 bottom-0 z-20 border-t border-line bg-surface px-4 pt-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))] md:hidden`.
  - Home grid adds `pb-20 md:pb-0` so content is not occluded by the bar.
- **Sheet Behaviour (`src/components/ui/Sheet.tsx`)**:
  - Backdrop `fixed inset-0 z-50 flex items-end sm:items-center justify-center sm:p-4` with `bg-ink/40` overlay.
  - On mobile (`< sm`), anchors to the bottom (`items-end`, `rounded-t-panel`) with `pb-[max(1.25rem,env(safe-area-inset-bottom))]`.
  - On `sm:+`, centers vertically (`sm:items-center`, `sm:rounded-panel`, `max-w-lg`).
  - Locks `document.body.style.overflow = "hidden"`, traps `Tab`/`Shift+Tab`, closes on `Escape` or backdrop click, and restores focus to the trigger element on close.

---

## 5. Component Inventory

### UI Primitives (`frontend/src/components/ui/`)

| Component | File | Props | Variants / Sizes | States & Look (Tailwind Classes) |
| --- | --- | --- | --- | --- |
| `Button` | `src/components/ui/Button.tsx` | `variant?`, `size?`, `loading?`, `disabled?`, `type?`, `ref?`, `children`, `...ButtonHTMLAttributes` | **Variants**: `primary` (`bg-accent text-accent-ink hover:bg-accent-hover`), `secondary` (`bg-surface text-ink border border-line-strong shadow-card hover:bg-tint/60`), `tint` (`bg-tint text-ink border border-tint-strong hover:bg-tint-strong`), `ghost` (`bg-transparent text-ink hover:bg-tint/60`), `go` (`bg-go text-go-ink hover:bg-accent-hover`), `danger` (`bg-alert-soft text-alert border border-alert hover:opacity-90`). **Sizes**: `sm` (`min-h-11 px-4 text-sm font-medium`), `md` (`min-h-11 px-5 text-base font-medium`), `lg` (`min-h-14 px-6 text-base font-semibold`). Default size is `lg` when `variant="go"`, else `md`. | Base: `relative inline-flex items-center justify-center rounded-pill transition-[opacity,background-color] duration-150 ease-out cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink disabled:opacity-50 disabled:cursor-not-allowed`. `loading`: sets `aria-busy="true"`, disables button, hides label with `invisible`, centers `<Spinner size="sm" />`. |
| `IconButton` | `src/components/ui/IconButton.tsx` | `aria-label` (required), `variant?`, `size?`, `loading?`, `disabled?`, `children` | **Variants**: `primary` (`bg-accent text-accent-ink hover:bg-accent-hover`), `secondary` (`bg-surface text-ink border border-line-strong hover:bg-bg`), `ghost` (`bg-transparent text-ink hover:bg-tint/60`), `danger` (`bg-alert-soft text-alert border border-alert hover:opacity-90`). **Sizes**: `md` (`h-11 w-11 min-h-11 min-w-11`), `lg` (`h-14 w-14 min-h-14 min-w-14`). | `inline-flex items-center justify-center rounded-pill transition-opacity duration-150 ease-out cursor-pointer shrink-0 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink disabled:opacity-50 disabled:cursor-not-allowed`. |
| `Badge` | `src/components/ui/Badge.tsx` | `variant?`, `children`, `className?` | **Variants**: `neutral` (`bg-bg text-ink border border-line`), `tint` (`bg-tint text-ink border border-tint-strong`), `practice` (`bg-tint text-ink border border-line font-semibold`), `live` (`bg-live text-live-ink`), `alert` (`bg-alert-soft text-alert`). | `inline-flex items-center gap-1.5 rounded-pill px-2.5 py-0.5 text-xs font-medium`. |
| `Banner` | `src/components/ui/Banner.tsx` | `variant?`, `title?`, `action?`, `children`, `className?` | **Variants**: `info` (`bg-tint text-ink border border-tint-strong`, `role="status"`), `alert` (`bg-alert-soft text-alert border border-alert`, `role="alert"`). | `flex flex-wrap items-center justify-between gap-3 rounded-field px-4 py-3 text-sm`. Optional `title` in `font-semibold`. |
| `Switch` | `src/components/ui/Switch.tsx` | `checked`, `onCheckedChange`, `label?`, `aria-label?`, `disabled?`, `className?` | Single size (`min-h-11 min-w-11` hit area; track `h-7 w-12`, thumb `h-5 w-5`). | `role="switch"`. Track: `bg-accent border-accent` (checked) or `bg-line-strong border-line-strong` (unchecked). Thumb: `bg-accent-ink` + `translate-x-6` (checked) or `bg-surface` + `translate-x-0.5` (unchecked). `duration-150 ease-out motion-reduce:transition-none`. |
| `Sheet` | `src/components/ui/Sheet.tsx` | `open`, `onClose`, `title`, `children`, `className?` | Single modal/bottom-sheet | Backdrop `fixed inset-0 z-50` + `bg-ink/40`. Panel: `relative w-full max-w-lg rounded-t-panel sm:rounded-panel bg-surface border border-line px-5 pt-5 pb-[max(1.25rem,env(safe-area-inset-bottom))] text-ink`. Header has `text-xl font-semibold text-ink` + `IconButton` Close (`X` SVG). |
| `Money` | `src/components/ui/Money.tsx` | `amount?` (rupees), `paise?` (integer paise), `className?` | — | `<span className="tabular-nums ...">`. Formats `en-IN` `INR`. |
| `Panel` | `src/components/ui/Panel.tsx` | `children`, `...HTMLAttributes<HTMLDivElement>` | — | `bg-surface border border-line rounded-panel p-5`. |
| `Field` | `src/components/ui/Field.tsx` | `label`, `htmlFor?`, `hint?`, `error?`, `className?`, `children` | — | `flex flex-col gap-1.5`. Label `text-sm font-medium text-ink`; hint `text-sm text-ink-soft`; error `role="alert" text-sm text-alert`. Provides `FieldContext` (`inputId`, `describedBy`, `hasError`). |
| `TextInput` | `src/components/ui/TextInput.tsx` | `invalid?`, `ref?`, `...InputHTMLAttributes` | — | `w-full min-h-12 px-3.5 py-2.5 rounded-field bg-surface text-ink text-base placeholder:text-ink-soft border transition-colors duration-150 ease-out focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink disabled:opacity-50 disabled:cursor-not-allowed`. Border: `border-alert` if invalid, else `border-line-strong`. |
| `Select` | `src/components/ui/Select.tsx` | `invalid?`, `leadingIcon?`, `ref?`, `children` | — | `min-h-12 rounded-field bg-surface text-ink border`. Border: `border-alert` if invalid, else `border-line-strong`. |
| `Chip` | `src/components/ui/Chip.tsx` | `selected?`, `onSelect?`, `onRemove?`, `disabled?` | — | Selected: `bg-accent text-accent-ink border-accent`; unselected: `bg-tint text-ink border-line-strong`. |
| `EmptyState` | `src/components/ui/EmptyState.tsx` | `title`, `description?`, `action?`, `className?` | — | `flex flex-col items-start gap-2 py-4`. Title `text-base font-medium text-ink`; description `text-sm text-ink-soft`. |
| `Skeleton` | `src/components/ui/Skeleton.tsx` | `label?`, `className?` (default `h-4 w-full`) | — | `block rounded-field bg-tint-strong animate-pulse motion-reduce:animate-none`. Adds `role="status" aria-label={label}` when `label` is provided, else `aria-hidden="true"`. |
| `Spinner` | `src/components/ui/Spinner.tsx` | `size?` (`sm` `h-4 w-4`, `md` `h-5 w-5`, `lg` `h-6 w-6`), `label?`, `className?` | `sm`, `md`, `lg` | `inline-block shrink-0 rounded-pill border-current border-t-transparent animate-spin motion-reduce:animate-none border-2`. |

### Feature & Layout Components (`frontend/src/components/`)

| Component | File | Props & Data | States & Look |
| --- | --- | --- | --- |
| `AppShell` | `src/components/AppShell.tsx` | `center?`, `right?`, `banner?`, `onLogoClick?`, `children` | `min-h-screen bg-bg text-ink`. Renders `banner`, `TopBar`, and `<main className="mx-auto flex max-w-page flex-col gap-8 px-4 py-6 pb-[calc(1.5rem+env(safe-area-inset-bottom))] sm:px-8">`. |
| `TopBar` | `src/components/TopBar.tsx` | `center?`, `right?`, `userName?`, `onLogoClick?` | Floating `bg-surface rounded-panel border border-line shadow-card` bar with `BrandMark`, `useGreeting` sun block, `center` (`AddressChip`), `useOnlineStatus` (`aria-live="polite"`), and `right` (`UserMenu`). |
| `PracticeBanner` | `src/components/PracticeBanner.tsx` | `room?: Room \| null` | Reads `useAgentStatus(room)`. Renders only when `orderingMode === "simulated"`. Wrapper `mx-auto max-w-page px-4 pt-3 sm:px-8` containing `<Banner variant="info">Practice mode: orders are simulated, nothing is sent to Swiggy.</Banner>`. |
| `AddressChip` | `src/components/AddressChip.tsx` | None (uses `useAddresses` + `AddressSheet`) | Pill button (`min-h-12 rounded-pill border border-tint-strong bg-tint py-1.5 pr-2 pl-3.5`). `text-accent` filled map-pin + `"Delivering to"` (`text-xs text-ink-soft`) + truncating `"Loading address"`, `"Add delivery address"`, or `"<Label> · <Line1>, <City>"` (`text-sm font-semibold text-ink`) + round `bg-surface` chevron (`rotate-180` when open, `motion-reduce:transition-none`). `aria-haspopup="dialog"`, `aria-expanded`, `aria-label="Delivery address: <Label>, <Line1>, <City>. Change"`. Opens `AddressSheet`. |
| `UserMenu` | `src/components/UserMenu.tsx` | `displayName`, `email`, `operatorLabel?`, `isPracticeMode?`, `onSwitchOperator`, `onLogout`, `onDeleteAccount`, `isDeleting?` | Trigger: 48px round `Avatar` (`bg-tint border-tint-strong text-ink text-sm font-medium`, initials from first two words of `displayName` or first letter of `email`), `aria-haspopup="menu"`, `aria-expanded`, `aria-label="Account menu for <displayName>"`. Dropdown (`role="menu"`): shows `displayName` + `email` header, `"Food app: <operatorLabel> (practice)"` row, `"Switch operator"`, `"Sign out"`, and `"Delete my data"` (`text-alert hover:bg-alert-soft`). `"Delete my data"` opens a `Sheet` requiring current password + `"Confirm delete"` (`variant="danger"`). |
| `VoicePanel` | `src/components/VoicePanel.tsx` | `footer?: ReactNode` | `<section className="flex flex-col items-center gap-6 py-4">`. Supports voice and chat ordering in one LiveKit session: entry state (`Start voice session` + `Continue with chat`), voice mode (`PlateIndicator`, `End session`, `Switch to chat`, `Show transcript` `Switch`), chat mode (`ChatComposer`, suggestion chips, typing indicator, `Switch to voice`, `End chat`), session-limit notice, and `checkout_only` countdown after hitting a session limit with items in the cart. |
| `PlateIndicator` | `src/components/PlateIndicator.tsx` | `state: VoiceState` (`"disconnected" \| "connecting" \| "listening" \| "thinking" \| "speaking" \| "error"`) | Outer circle `h-42 w-42 sm:h-56 sm:w-56 rounded-full border-2 transition-transform duration-200 ease-out` (`168px` mobile, `224px` desktop). Inner circle `h-24 w-24 sm:h-32 sm:w-32 rounded-full transition-all duration-200 ease-out`. Label `<p className="text-sm font-medium text-ink">` below. |
| `TranscriptList` | `src/components/TranscriptList.tsx` | `entries: TranscriptEntry[]` (`{id, speaker: "You" \| "Speak2Eat", text, final}`) | `border-t border-line pt-4`. Heading `"Transcript"` (`text-sm font-medium text-ink-soft`). Scrollable `role="log" aria-live="polite" max-h-72 overflow-y-auto pr-1`. Auto-scrolls if within `24px` of bottom. Empty text: `"Tap Start to talk. What you say and what Speak2Eat replies will appear here."`. Entries: `max-w-[65ch] text-base leading-relaxed`, speaker bold (`text-ink`), text `text-ink` if `final` else `text-ink-soft`. |
| `CartPanel` | `src/components/CartPanel.tsx` | `cart: CartState \| null`, `onCheckout?`, `onHistory?`, `className?` | `<Panel className="flex flex-col gap-4">`. Header `"Your cart"` + item count (`tabular-nums`). `sr-only aria-live="polite"` summary. `Banner variant="alert"` if `changed_since_heard`. Empty: `EmptyState` `"Your cart is empty. Say what you'd like."` + `"Add items to review your order."` + disabled `Review order` (`variant="go" size="lg"`, `aria-label="Review order from cart"`). Populated: `divide-y divide-line` list (`name`, `×qty`, `Money`), `CartTotals` (`Subtotal`, `Delivery & fees`, `Total`), enabled `Review order` button, and `"Order history"` (`variant="secondary" size="sm"`). |
| `MobileCartBar` | `src/components/MobileCartBar.tsx` | `cart: CartState \| null`, `onCheckout?` | Sticky bottom bar (`md:hidden`). Pill button (`min-h-12`): `bg-go text-go-ink` when `hasItems`, else `border border-line bg-bg text-ink`. Label: `"<N> item(s) · ₹<total> · Review order"` when populated, `"Cart"` when empty + `"Open"`. Opens `Sheet` titled `"Cart and history"` with segmented `tablist` (`Cart` / `History`, active `bg-ink text-bg`; known inconsistency vs `Tabs`) rendering `CartPanel` or `OrderHistoryList`. |
| `OrderHistoryList` | `src/components/OrderHistoryList.tsx` | `className?`, `onNavigateHome?`, `showHeading?` | `<section aria-label="Order history">`. Loading: 3 `Skeleton`s (`h-12 w-full`). Error: `Banner variant="alert"` `"Unable to load order history."` + `"Retry"`. Empty: `EmptyState` `"No orders yet. Your first one will show up here."` + `"Back to home"`. Populated: `divide-y divide-line` expandable rows (`min-h-11`, `hover:bg-surface`), each showing `en-IN` IST date/time, provider `Badge`, optional `"Practice"` `Badge` (`status === "SIMULATED"`), status `Badge` (`"Placed"` / `"Failed"`), `Money` (`paise`), `restaurant_name`, truncated item summary, and expandable per-item breakdown. Cursor `"Load more"` button retains focus. |
| `OperatorCard` | `src/components/OperatorCard.tsx` | `operator`, `isSelected?`, `isFocused?`, `isDisconnecting?`, `onChoose`, `onDisconnect?`, `onKeyDown?`, `cardRef?` | Radio card (`role="radio"`): selected `border-go bg-tint-strong`, unselected `border-line bg-surface hover:bg-tint/40`. Neutral logo tile (`border-line bg-bg`), `operator.label` (`text-xl font-semibold text-ink`), `<Badge variant="tint">Practice</Badge>`, radio dot (`border-go bg-go` + `bg-go-ink`), and optional `Disconnect` (`ghost`). |
| `ConnectStep` | `src/components/ConnectStep.tsx` | `operator`, `open`, `isLoading`, `error`, `onClose`, `onSubmit` | `Sheet` titled `"Connect <label>"`. Form with mock credential `TextInput` (`placeholder="e.g. practice-token"`), `Cancel` (`ghost`), `Connect` (`primary`). |
| `RequireAuth` | `src/components/RequireAuth.tsx` | `children` | Shows centered loading `Skeleton`s (`"Checking session"`) while `useCurrentUser().isPending`, `LoginPage` if `!user`, else `children`. |

---

## 6. Page-by-Page Specification

### `/login` (Rendered by `RequireAuth` when unauthenticated — `src/pages/LoginPage.tsx`, plain `bg-bg`, no illustration or leaf art, left column vertically centred)
- **Purpose**: Email + password sign-in and account registration.
- **Wireframe**:
```text
+---------------------------------------+
|  Speak2Eat                            |
|  Voice food ordering that remembers   |
|  what you like.                       |
|  +---------------------------------+  |
|  | [ Sign in ]  [ Create account ] |  |
|  | (optional alert Banner)         |  |
|  | Email                           |  |
|  | [ you@example.com             ] |  |
|  | Password                        |  |
|  | [                             ] |  |
|  | At least 10 characters.         |  |
|  | [     Sign in / Create account ]|  |
|  +---------------------------------+  |
+---------------------------------------+
```
- **Components**: `Panel`, `Banner`, `Field`, `TextInput`, `Button` (`variant="primary" size="lg"`).
- **States & Copy**:
  - **Tabs**: `"Sign in"` / `"Create account"` (`role="tablist" aria-label="Account access"`).
  - **Validation errors**: `"Enter a valid email address."`, `"Enter your password."`, `"Password must be at least 10 characters."`, `"Password must be 128 characters or fewer."`
  - **API errors**: `429` -> `"Too many attempts, try again in a minute."`; login `400/401` -> `"Invalid email or password."`; register `409` -> `"Unable to create account with those details."`
  - **Loading**: Submit button shows `Spinner` (`loading={isSubmitting}`) and disables inputs.

### `/operator` (Rendered by `App.tsx` when `!selectedOperator || showOperatorPicker` — `src/pages/OperatorPage.tsx`)
- **Purpose**: Select and connect a food delivery app (`Swiggy` / `Zomato` mock).
- **Wireframe**:
```text
+-----------------------------------------------+
| [!] Practice mode. Orders are not sent to     |
|     Swiggy.                                   |
| Speak2Eat                   [Back to session] |
|-----------------------------------------------|
| Choose your food app                          |
| Connect an app to browse menus and build your |
| cart in practice mode.                        |
|                                               |
| +--------------------+ +--------------------+ |
| | Swiggy   [Practice]| | Zomato   [Practice]| |
| | Connected·Selected | | Not connected      | |
| | [Continue...] [Dis]| | [Connect]          | |
| +--------------------+ +--------------------+ |
+-----------------------------------------------+
```
- **Components**: `AppShell`, `Banner`, `OperatorCard`, `ConnectStep` (`Sheet`), `Skeleton`, `Button`.
- **States**:
  - **Loading**: Two `Skeleton` cards (`h-40 rounded-panel`).
  - **Error**: `Banner variant="alert"` with `"Retry"` button.
  - **Practice banner**: `Banner variant="info"` `"Practice mode: You can try the full ordering flow with sample menu and orders."`
  - **Connect sheet**: `ConnectStep` opens `Sheet` `"Connect Swiggy"` / `"Connect Zomato"`.

### `/` (Home — `src/App.tsx` `HomeSessionView`)
- **Purpose**: Live voice ordering session with Plate indicator, optional transcript, cart, and recent order history.
- **Wireframe (Mobile `< 768px`)**:
```text
+-------------------------------+
| (PracticeBanner if simulated) |
| Speak2Eat      [Swiggy][User] |
| [ Asha · Home, 12 MG Road.. ] |
|-------------------------------|
|          ( Plate )            |
|         Tap to start          |
|   [ Start voice session ]     |
|   ( ) Show transcript         |
|   Privacy notice: hosted...   |
|-------------------------------|
| [0 items · ₹0 · Cart   Open ] | <- fixed bottom
+-------------------------------+
```
- **Wireframe (Desktop `>= 768px`, `55fr / 45fr`)**:
```text
+-----------------------------------------------+
| (PracticeBanner if simulated)                 |
| Speak2Eat   [Asha · Home...]   [Swiggy][User] |
|-----------------------------------------------+
|                     | +---------------------+ |
|      ( Plate )      | | Your cart   0 items | |
|     Tap to start    | | Your cart is empty. | |
|  [Start voice sess] | | [  Review order   ] | |
|  ( ) Show transcript| | [  Order history  ] | |
|   Privacy notice... | +---------------------+ |
|                     | Order history           |
|  (TranscriptList)   | [expandable order rows] |
+-----------------------------------------------+
```
- **Components**: `AppShell`, `PracticeBanner`, `AddressChip`, `Badge`, `UserMenu`, `VoicePanel`, `PlateIndicator`, `TranscriptList`, `CartPanel`, `OrderHistoryList`, `MobileCartBar`.
- **States**:
  - **Practice mode**: `PracticeBanner` (`variant="info"`, `"Practice mode: orders are simulated, nothing is sent to Swiggy."`) when `s2e.status` `ordering_mode === "simulated"`.
  - **Voice states**: `disconnected`, `connecting`, `listening`, `thinking`, `speaking`, `error` (with `Banner variant="alert"`).
  - **Cart states**: Empty (`Review order` disabled), Populated (`Review order` enabled), `changed_since_heard` (`Banner variant="alert"`).
  - **Privacy footer**: `"Privacy notice: hosted speech-to-text sends your voice to OpenAI during a session. Speak2Eat stores your account email, preferences, and orders until you delete them (transcripts are not stored by default). Use “Delete my data” above to erase all stored data at any time."`

### `/checkout` (`src/pages/CheckoutPage.tsx`)
- **Purpose**: Dedicated confirmation gate screen after `request_checkout()`. Redirects to `/` via `onBackToVoice()` if `orderResult` is absent and `cart`, `cart.items.length === 0`, or `checkout` is missing.
- **Wireframe**:
```text
+---------------------------------------+
| (PracticeBanner if simulated)         |
| Speak2Eat                             |
|---------------------------------------|
| Back to voice                         |
| (CartChangedAlert if changed)         |
| (OrderResult Banner if present)       |
| +-----------------------------------+ |
| | Confirm order            [Swiggy] | |
| | I read this out loud. Check it... | |
| | Restaurant / provider: ...        | |
| | Masala Dosa ×2               ₹280 | |
| | Subtotal / Delivery & fees / Total| |
| | Delivery address: ...             | |
| | Payment method: Pay on delivery   | |
| +-----------------------------------+ |
| +-----------------------------------+ |
| | Expires in 1:59                   | |
| | (disabledReason if disabled)      | |
| | [   Confirm order   ] [ Cancel ]  | |
| +-----------------------------------+ |
+---------------------------------------+
```
- **Components**: `AppShell`, `PracticeBanner`, `Panel`, `Badge`, `Banner`, `Money`, `Button`.
- **States & Copy**:
  - **Cart changed** (`cart.changed_since_heard || cart.summary_hash !== checkout.summary_hash`): `Banner variant="alert"` `"Your cart changed since I last read it out. Listen again, then confirm."` + `Confirm order` disabled with same reason text above button.
  - **Expired** (`expires_at - nowMs <= 0`): `"Confirmation expired"`, reason `"Confirmation expired. Ask to check out again."`, both `Confirm order` and `Cancel` disabled.
  - **Sending**: `Confirm order` shows `Spinner` + `"Placing order"`, both buttons disabled.
  - **Order results**:
    - `placed`: `Banner variant="info"`, title `"Order confirmed"` (if `orderingMode === "live"`) or `"Practice order placed"`, body `"Order reference: <ref>. Saved to your history."` / `"Could not be saved to your history."`
    - `ordering_disabled`: `Banner variant="alert"`, title `"Practice mode: nothing was ordered"`, body `"Practice mode: nothing was ordered."`
    - `timeout` / `failed` / `rejected`: `Banner variant="alert"`, title `"Order timed out"` / `"Order could not be placed"` / `"Confirmation not accepted"`, plus `"Try again"` button.

### `/history` (`src/pages/HistoryPage.tsx`)
- **Purpose**: Dedicated order history page.
- **Components**: `AppShell`, `PracticeBanner`, `Button` (`"Back to voice"`), `OrderHistoryList` (`showHeading={false}`).
- **States**: Loading (`Skeleton`), Error (`Banner` + `"Retry"`), Empty (`"No orders yet. Your first one will show up here."` + `"Back to home"`), Populated (expandable rows + `"Load more"`).

### `/profile` (`src/pages/ProfilePage.tsx`)
- **Purpose**: Structured taste preferences, favorite restaurants/dishes, and taste data wipe.
- **Components**: `AppShell`, `PracticeBanner`, `Button`, `Skeleton`, `Banner`, `Field`, `TextInput`, `Panel`, `EmptyState`, `Money`, `Sheet`.
- **Sections**: `Diet` (chips), `Allergies` (chips), `Spice level` (segmented control), `Cuisines` (chips, max 5), `Budget per order` (segmented presets + min/max ₹ inputs), `Dislikes` (validated `/^[a-z0-9][a-z0-9\s-]{0,29}$/`, max 8), `Save preferences` (`aria-live="polite"` `"Preferences saved"`), `Favorite restaurants`, `Favorite dishes`, and `Delete my taste data` (opens confirmation `Sheet`).

### `/_kit` (`src/pages/KitPage.tsx`, `import.meta.env.DEV` only)
- **Purpose**: Dev-only preview of all UI primitives in `[data-theme="light"]` and `[data-theme="dark"]`.

---

## 7. Voice and Cart States

### PlateIndicator States (`src/components/PlateIndicator.tsx`)

| `VoiceState` | Outer / Middle Rings (`h-42 w-42 sm:h-56 sm:w-56` / `h-34 w-34 sm:h-46 sm:w-46`, `rounded-pill border`) | Inner Disc (`h-26 w-26 sm:h-34 sm:w-34 rounded-pill`) | Motion | Visible Label |
| --- | --- | --- | --- | --- |
| `disconnected` (idle) | `border-ink/15` / `border-ink/25` | `bg-surface text-ink border-2 border-ink/40 shadow-card` | None | `Tap to start` |
| `connecting` | `border-ink/15` / `border-ink/25` | `bg-surface text-ink border-2 border-ink/40 shadow-card` + dashed spinner ring (`border-dashed border-ink`) | `motion-safe:animate-spin` | `Connecting` |
| `listening` | `border-live/25` / `border-live/45` | `bg-live text-live-ink border-2 border-live shadow-glow` + `EqualiserBars` (`bg-live/80`) | `motion-safe:animate-pulse` on bars | `Listening` |
| `thinking` | `border-ink/15` / `border-ink/25` | `bg-surface text-ink border-2 border-ink/40 shadow-card` + arc spinner ring (`border-ink/25 border-t-ink`) | `motion-safe:animate-spin` | `Thinking` |
| `speaking` | `border-go/25` / `border-go/45` | `bg-go/15 text-ink border-2 border-go` | None | `Speaking` |
| `error` | `border-alert/25` / `border-alert/45` | `bg-alert-soft text-alert border-2 border-alert` | None | `Needs attention` (`text-alert`) |

### Cart Changed & Confirm (56px) States
- **Changed since heard**: Triggered when `cart.changed_since_heard === true` (in `CartPanel` and `CheckoutPage`) or `cart.summary_hash !== checkout.summary_hash` (in `CheckoutPage`). Shows `Banner variant="alert"` with `"Your cart changed since I last read it out. Listen again, then confirm."`. In `ConfirmBar`, `Confirm order` is disabled and the exact same message is rendered directly above the button.
- **Confirm button (56px)**: `Button variant="go" size="lg"` (`min-h-14 px-6 text-base font-semibold bg-go text-go-ink rounded-pill`). Full width on mobile (`w-full sm:flex-1`). Label is `"Confirm order"`, changing to `"Placing order"` with `loading={isSending}` (`Spinner` + `aria-busy="true"`) while sending.

---

## 8. Accessibility

- **Focus styles**: Every interactive element uses `focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink`.
- **ARIA usage**:
  - `TranscriptList`: `role="log" aria-live="polite"`.
  - `CartPanel` & `OrderHistoryList`: `sr-only` `aria-live="polite"` status announcements; `OrderRow` uses `aria-expanded`.
  - `ProfilePage`: `aria-live="polite"` save feedback; `role="group"` + `aria-pressed` on chips and segments.
  - `Banner`: `role="alert"` (`alert` variant), `role="status"` (`info` variant).
  - `Switch`: `role="switch"`, `aria-checked`, `aria-labelledby` / `aria-label`.
  - `Sheet`: `role="dialog"`, `aria-modal="true"`, `aria-labelledby`.
  - `Field` + `TextInput`: `aria-invalid`, `aria-describedby` linking hint and error (`role="alert"`).
  - `UserMenu`: `aria-haspopup="menu"`, `aria-expanded`, `aria-controls`, `role="menu"`, `role="menuitem"`.
  - `MobileCartBar` & `LoginPage`: `role="tablist"`, `role="tab"`, `aria-selected`, `role="tabpanel"`.
- **Keyboard behaviour**:
  - `Sheet`: Traps `Tab`/`Shift+Tab` among visible focusables, closes on `Escape`, locks body scroll, restores focus to `document.activeElement` on close.
  - `UserMenu`: Focuses first menuitem on open; `ArrowDown`/`ArrowUp` wrap, `Home`/`End` jump, `Escape` closes and restores focus to trigger, `Tab` closes.
  - `Switch`: Toggles on `Space` and `Enter` (native `<button>`).
  - `ProfilePage` dislike input: `Enter` adds dislike without submitting the form.
- **Reduced motion**: `PlateIndicator` uses `motion-safe:animate-spin` and `motion-safe:scale-*`; `Switch` uses `motion-reduce:transition-none`; `Skeleton` and `Spinner` use `motion-reduce:animate-none`.
- **Dark mode**: Not yet implemented in `frontend/src/index.css` (light tokens only).
- **Contrast**: Body text uses `--ink` (`#221F1B` on `#F6F1E7` light; `#F3F4F5` on `#0F1113` dark) and `--ink-soft`; `--live-ink` is paired on `--live`; `--accent-ink`/`--go-ink` on `--accent`/`--go`; `--alert` on `--alert-soft`.

---

## 9. Constraints a Redesign Must Keep

- **LiveKit Data Topics (`src/hooks/useCart.ts`, `useCheckout.ts`, `useAgentStatus.ts`, `livekitData.ts`)**:
  - All incoming packets must verify `isAgentParticipant(participant, localIdentity)`.
  - `s2e.cart`: Agent → User. `{version, provider, items:[{id,name,qty,price}], subtotal, fees, total, summary_hash, changed_since_heard}`. Strictly monotonic `version` (`parsed.version <= latestVersionRef.current` is ignored). Money values are integer paise.
  - `s2e.status`: Agent → User. `{ordering_mode, agent_state, scenario?, message?, checkout_only_expires_at?}`. Drives `PracticeBanner` (`ordering_mode === "simulated"`), `session_limit` notice, and `checkout_only` countdown (300s after session limit with items in cart).
  - `s2e.chat`: User → Agent. `{type:"chat", session_id, message_id, text}`.
  - `s2e.chat_reply`: Agent → User. `{session_id, in_reply_to, message_id, text, final}`.
  - `s2e.mode`: User → Agent. `{type:"mode", session_id, mode:"voice"|"chat"}`.
  - `s2e.checkout`: Agent → User. `{confirm_token, session_id, expires_at, summary_hash, summary_text}`.
  - `s2e.request_checkout`: User → Agent (`reliable: true`, `destinationIdentities: [agentIdentity]`). `{type:"request_checkout"}`.
  - `s2e.confirm`: User → Agent. `{type:"confirm", confirm_token, session_id}`.
  - `s2e.cancel`: User → Agent. `{type:"cancel", session_id}`.
  - `s2e.order_result`: Agent → User. `{status, message, order_ref, history_saved?}`. Invalidates `ORDERS_QUERY_KEY` on `status === "placed"`.
- **Confirm Flow**: Never place an order without `s2e.checkout` + user tap on `Confirm order` sending `s2e.confirm`. Must block confirmation when `cart.changed_since_heard`, `cart.summary_hash !== checkout.summary_hash`, or `expires_at <= now`.
- **Transcript Switch**: Must default to `false` (off) and persist to `window.localStorage` under key `"s2e.transcript"`.
- **Practice Badge / Banner**: `PracticeBanner` shows `"Practice mode: orders are simulated, nothing is sent to Swiggy."` only when `s2e.status` `ordering_mode === "simulated"` using neutral tokens (`bg-surface text-ink border-line`). `OrderHistoryList` shows `"Practice"` badge only when `order.status === "SIMULATED"`.
- **Security & CSP (`vite.config.ts`)**: Strict CSP (`script-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`). LiveKit token stays in memory only (no `localStorage`/`sessionStorage`), no `dangerouslySetInnerHTML`, all transcript/menu/order text rendered as plain text.
- **React & Lint/Test Rules**:
  - `npm.cmd run build && npm.cmd run lint && npm.cmd test` on Windows (`npm run` on macOS/Linux) must pass (`tsc -b && vite build`, `oxlint`, `vitest run`).
  - `.oxlintrc.json`: `react/rules-of-hooks: error`, `react/only-export-components: warn`.
  - React 19 `StrictMode` is enabled in `main.tsx`: LiveKit session lifecycle in `VoiceSessionProvider` must keep `useRef` single-flight guards (`isConnectingRef`, `isUnmountedRef`) and clean up listeners/tracks on unmount.

---

## 10. Known Gaps, Inconsistencies & Hardcoded Values

### `SKILL.md` vs Actual Code
1. **Checkout route vs inline Sheet**: `SKILL.md` originally described confirmation as a `Sheet`, later amended to note `/checkout` (`CheckoutPage.tsx`) overrides it. `CartPanel` and `MobileCartBar` navigate to `/checkout` via `window.history.pushState`.
2. **History placement**: `SKILL.md` originally placed history in Home/mobile Sheet; `HistoryPage` (`/history`) adds a dedicated route linked from `UserMenu` and `CartPanel` while keeping `OrderHistoryList` on Home desktop and `MobileCartBar` mobile `History` tab.
3. **`MobileCartBar` tablist**: `MobileCartBar.tsx` active tab uses `bg-ink text-bg`, unlike `Tabs.tsx` (`bg-accent text-accent-ink`).
4. **`PlateIndicator` missing states & audio-level motion**: `SKILL.md` specifies `initializing`, `awaiting confirm` (check mark inner), holding line label after 3s of `thinking` (`"Checking the menu"`), and `requestAnimationFrame` audio-level scaling/rippling. `PlateIndicator.tsx` currently implements only `disconnected`, `connecting`, `listening`, `thinking`, `speaking`, `error`.
5. **Transcript inline fuzzy-match prompt**: `SKILL.md` describes `"Did you mean chicken 65 biryani?"` with `"Yes"` / `"No"` buttons; `TranscriptList.tsx` does not implement this yet.
6. **Cart empty copy & payment method**: `SKILL.md` says `"Your cart is empty. Say what you feel like eating."` and asks for payment method on the line below total in `CartPanel`. `CartPanel.tsx` says `"Your cart is empty. Say what you'd like."` and omits payment method (only `CheckoutPage.tsx` shows `"Payment method: Pay on delivery"`).
7. **Delete taste data button & confirm**: `ProfilePage.tsx` uses `variant="secondary" className="text-alert"` for `"Delete my taste data"` and default `variant="primary"` for `"Confirm delete"` in the `Sheet` (unlike `UserMenu.tsx`, which uses `variant="danger"`).
8. **Chip hit area on `/profile`**: `ProfilePage.tsx` `chipClasses` uses `min-h-9` (36px) and `segmentClasses` uses `min-h-10` (40px), slightly below `SKILL.md`'s 44px (`min-h-11`) minimum hit area floor.

### Hardcoded Values That Should Be Tokens
- **Z-index layers**: `z-20` (`MobileCartBar`), `z-30` (`UserMenu`), `z-50` (`Sheet`) — `--z-bar`/`--z-menu`/`--z-sheet` exist in `index.css` but are not all wired via utilities.
- **Opacity-modified colours**: `bg-ink/40` (`Sheet` backdrop), `bg-tint/60` (`Button`/`IconButton` ghost hover), `border-ink/40` & `border-ink/25` (`PlateIndicator`).
- **Motion durations/easings**: `duration-150 ease-out` (`Button`, `IconButton`, `Switch`, `TextInput`, `MobileCartBar`, `OrderHistoryList`, `LoginPage`), `duration-200 ease-out` (`PlateIndicator`).
- **Plate dimensions**: `h-42 w-42 sm:h-56 sm:w-56` (168px / 224px) and `h-24 w-24 sm:h-32 sm:w-32` (96px / 128px).
