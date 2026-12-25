# Bravo's Gest — Design System

## Register

Product. This is a daily operations tool (POS, inventory, invoicing, payroll, accounting). The interface is an instrument: restrained, dense where it matters, quiet in color, and readable at a glance. Visual preview: `design-system.html`.

Direction: **minimal sober**. Neutral gray surfaces, thin borders, flat depth, one sans family for everything, brand color reserved for actions and active state.

## Color System

All colors are CSS custom properties in `Frontend/src/index.css` (`:root` for light, `.dark` for dark) and exposed to Tailwind as `brand`, `secondary`, `accent`, `surface`, `content`, `border`, `ring` (`Frontend/tailwind.config.js`).

### Brand accent (runtime-overridable)

The brand scale is regenerated at runtime from the business's `color_acento` in `Frontend/src/lib/color.js`, which sets `--brand-50…900`, `--ring` and `--brand-contrast`. Defaults:

| Token | Hex | OKLCH |
| --- | --- | --- |
| `--brand-500` | `#527e5d` | `oklch(55.1% 0.071 151)` |
| `--brand-600` | `#3e674a` | `oklch(47.5% 0.066 153)` |
| `--brand-700` | `#30523b` | `oklch(40.5% 0.056 154)` |

### Status hues (fixed)

| Token | Hex | OKLCH | Role |
| --- | --- | --- | --- |
| `--secondary-500` | `#7a9650` | `oklch(63.5% 0.102 127)` | Success / positive badge |
| `--secondary-600` | `#607a3d` | `oklch(54.4% 0.092 128)` | Success text |
| `--accent-500` | `#c97145` | `oklch(63.9% 0.126 46)` | Warning / attention |
| `--accent-600` | `#ac5831` | `oklch(55.4% 0.122 44)` | Warning text |
| red-700 / red-500 | Tailwind | — | Danger / destructive |

### Neutrals — light

| Token | Hex | OKLCH | Role |
| --- | --- | --- | --- |
| `--surface` | `#f5f6f7` | `oklch(97.3% 0.002 248)` | App background |
| `--surface-card` | `#ffffff` | `oklch(100% 0 90)` | Cards, modals, inputs |
| `--surface-elevated` | `#f9fafb` | `oklch(98.5% 0.002 248)` | Secondary panels |
| `--surface-sunken` | `#edeff1` | `oklch(95.1% 0.003 248)` | Table heads, wells, segmented bg |
| `--on-surface` | `#1b1e20` | `oklch(23.3% 0.006 237)` | Primary text (16.8:1 on card) |
| `--on-muted` | `#545b60` | `oklch(46.7% 0.012 239)` | Secondary text (6.9:1 on card) |
| `--on-subtle` | `#6a7178` | `oklch(54.5% 0.014 248)` | Hints, metadata (4.9:1 on card) |
| `--border-default` | `#e2e5e8` | `oklch(92.0% 0.005 248)` | Dividers, card edges |
| `--border-strong` | `#c9ced2` | `oklch(84.9% 0.008 242)` | Inputs, secondary buttons |

### Neutrals — dark

| Token | Hex | OKLCH |
| --- | --- | --- |
| `--surface` | `#101213` | `oklch(18.0% 0.004 229)` |
| `--surface-card` | `#171a1b` | `oklch(21.5% 0.005 220)` |
| `--surface-elevated` | `#1d2122` | `oklch(24.4% 0.006 214)` |
| `--surface-sunken` | `#0c0e0f` | `oklch(16.2% 0.004 229)` |
| `--on-surface` | `#ebedee` | `oklch(94.5% 0.003 229)` |
| `--on-muted` | `#9ea5aa` | `oklch(71.8% 0.011 239)` |
| `--on-subtle` | `#848b91` | `oklch(63.3% 0.012 244)` |
| `--border-default` | `#2a2f31` | `oklch(30.1% 0.008 224)` |
| `--border-strong` | `#3c4245` | `oklch(37.5% 0.009 229)` |

Theme switching is class-based (`.dark` on `<html>`, set before paint by `Frontend/public/theme-boot.js`, stored in `localStorage.theme`).

## Typography

One family for the whole product, plus a mono for codes and credentials:

- **Sans / display:** `IBM Plex Sans` (400, 500, 600, 700), fallback `system-ui, -apple-system, Segoe UI, sans-serif` — `font-sans` and `font-display` both resolve to it.
- **Mono:** `IBM Plex Mono` (400, 500), fallback `ui-monospace, SFMono-Regular, Menlo, monospace` — `font-mono`.
- Loaded from Google Fonts in `Frontend/index.html`.

Scale (as used by the components):

| Role | Size | Weight | Line-height | Tracking |
| --- | --- | --- | --- | --- |
| Hero / login headline | 2.25rem → 2.6rem (36–42px) | 600 | 1.1 | -0.03em |
| Page title (`.page-header h1`) | 1.5rem → 1.65rem | 600 | 1.2 | -0.02em |
| Modal / form title | 1rem | 600 | 1.35 | normal |
| Metric (`.metric-value`) | 1.5rem | 600 | 1.15 | -0.02em, tabular |
| Body | 0.875rem (14px) | 400 | 1.5 | normal |
| Label (`.label`) | 0.8125rem (13px) | 500 | 1.4 | normal |
| Table header (`.th`) | 0.75rem (12px) | 500 | 1.4 | normal |
| Hint / metadata | 0.75rem (12px) | 400 | 1.5 | normal |
| Badge / micro | 0.6875rem (11px) | 500 | 1.4 | normal |

Rules: `text-wrap: balance` on h1–h3, `text-wrap: pretty` on page subtitles, tabular numerals on prices, metrics, quantities and codes (`.tabular`), headings never use a decorative face.

## Spacing Scale

Tailwind's 4px base unit. Steps used across the product: `1` 4px, `2` 8px, `3` 12px, `4` 16px, `5` 20px, `6` 24px, `8` 32px. Page sections are `space-y-6` (24px); card padding `p-5` (20px) / `p-4` (16px); control gaps `gap-2` / `gap-3`.

## Component Tokens

- **Radius:** `--radius-md` = `calc(0.625rem - 2px)` (8px) for cards, buttons, inputs, modals; `rounded` (4px) for badges, chips, segment items; `rounded-sm` for skeletons.
- **Depth:** flat by default. Borders carry the structure; shadows only lift overlays. `--shadow-soft: 0 1px 2px rgba(16,24,32,0.04)`; `--shadow-md: 0 2px 6px rgba(16,24,32,0.07)`; `--shadow-lg: 0 12px 32px -16px rgba(16,24,32,0.21)`. Dark variants in `.dark`.
- **Focus:** `outline: 2px solid rgb(var(--ring))`, `outline-offset: 2px` on `:focus-visible`; inputs switch to a 2px `brand-500/20` ring.
- **Surfaces:** `.card` = `bg-surface-card` + 1px `border-border`, no shadow; `.card-flat` = `surface-elevated`; `.table-container` = card with `rounded-lg`; table head = `surface-sunken`.
- **No decoration:** no grain, no radial gradients, no glass blur, no gradient overlays.

## Button System

All buttons share `.btn-base`: inline-flex, `rounded-md`, weight 500, `transition-colors 150ms`, disabled at 50% with no pointer events.

| Class | Surface | Text | Border |
| --- | --- | --- | --- |
| `.btn-primary` | `brand-600` → hover `brand-700` | `var(--brand-contrast)` | `brand-600` |
| `.btn-secondary` | `surface-card` → hover `surface-elevated` | `content` | `border-strong` |
| `.btn-ghost` | transparent → hover `surface-hover` | `content-muted` → `content` | none |
| `.btn-danger` | `red-700` → hover `red-600` | white | `red-700` |
| `.btn-icon` | transparent, 32×32 | `content-muted` | none |

Sizes: default `px-4 py-2.5`; `.btn-sm` `text-xs px-3 py-1.5`. Touch (pointer: coarse): min-height 44px, icon buttons 40×40.

## Motion

Durations: 100ms row hover, 150ms color/background transitions, 180ms `scale-in`, 250ms `fade-in` and `slide-up` (easing `cubic-bezier(0.16, 1, 0.3, 1)`). `prefers-reduced-motion: reduce` collapses all animation and transition durations.

## Anti-References

- Not warm cream paper, not a serif editorial look, not textured or grainy.
- Not gradient-lit headers, not glows, not glassmorphism or backdrop blur.
- Not heavy drop shadows or floating cards.
- Not purple/blue SaaS gradients; the brand hue comes from each business's own accent color.
- Not oversized radii or pill buttons everywhere.

## Not yet tokenized

- Component-level font sizes are written as Tailwind arbitrary values (`text-[1.5rem]`, `text-[13px]`, `text-[11px]`) rather than named scale tokens.
- Spacing uses Tailwind's built-in scale directly, not named semantic tokens.
- Status badge tints use Tailwind's `/10` `/25` alpha modifiers on the status hue tokens.
