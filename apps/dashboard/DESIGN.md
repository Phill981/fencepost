# Fencepost visual system (v2)

The system of record for how the dashboard, the marketing site, the auth
screens and the docs look. The palette is unchanged — every hue in
`src/lib/styles/tokens.css` (cream, panel, ink, rule, sage accent, warn,
block, the dark counterparts and the categorical chart ramp) was validated for
contrast and colour-blindness and stays as it is. What changed is everything
around the colours: typography, surfaces, depth, density, motion.

## What was dated (v1, 2025)

- Monospace used as a _voice_: eyebrows, table headers, labels, legends,
  tab labels, the wordmark. Mono now means "data" only.
- Uppercase, letter-spaced eyebrows and group labels.
- Boxed cards: filled `--bg-panel` rectangles with a full `--rule` border,
  4px radius and no depth; stat tiles that read as spreadsheet cells.
- Tables with every row ruled, 32px rows, tinted header band.
- A 200px left rail with a flat solid active block, keyboard hints on every
  row, a 2012 admin-template silhouette.
- Form controls at 28px with hairline borders; native radios in the policy
  matrix; a checkbox pretending to be a mode switch.
- No whitespace rhythm on the marketing site (56px sections), equal cards
  everywhere, a flat hero.
- No micro-motion beyond a hover border change.

## Direction

Modern, calm, developer-grade: Linear / Vercel / Resend / Clerk — but warm.
Cream paper and sage instead of black and blue. Depth comes from layered
surfaces and soft light, not from borders.

### Typography

Inter Variable for everything that is language; JetBrains Mono only for code,
keys, IDs and data values (numbers in tables, routes, ASNs, family names).

| token            | size | use                                      |
| ---------------- | ---- | ---------------------------------------- |
| `--text-display` | 64px | marketing hero only, 600, `-0.03em`      |
| `--text-3xl`     | 40px | marketing h2, 600, `-0.025em`            |
| `--text-2xl`     | 28px | page titles, stat values, 600, `-0.02em` |
| `--text-xl`      | 22px | section/panel titles, 600, `-0.015em`    |
| `--text-lg`      | 18px | marketing body / lead, 400               |
| `--text-md`      | 15px | app body                                 |
| `--text-sm`      | 13px | secondary, table cells, controls         |
| `--text-xs`      | 12px | captions, badges                         |

Mixed case everywhere. One weight pair: 600 for headings and emphasis, 500 for
controls and labels, 400 for body. Numbers use `font-variant-numeric:
tabular-nums`.

### Surfaces and depth

Three layers, all on the cream page:

- **page** `--bg` with soft radial glows (`.glow-bg`) in sage and warm hues
  behind hero/auth/CTA areas — no grid texture.
- **card** `.panel` / `.card`: `--surface` (white in light, lifted panel in
  dark), `1px` border at `--border` (ink at 8% alpha), `--radius-lg` (14px)
  and `--shadow-sm` (two-stop, ink-tinted). Dark mode adds a 1px inner
  highlight (`--highlight`) instead of a heavier shadow.
- **inset** `.panel-inset`: `--bg-panel` wells inside cards for tables,
  code and secondary groups, `--radius` (10px), no shadow.

Elevation: `--shadow-sm` cards, `--shadow-md` hover lift / popovers,
`--shadow-lg` drawers, modals and the hero window. Scrims blur
(`backdrop-filter: blur(6px)`).

Radii: `--radius-sm` 6 (kbd, swatches), `--radius` 10 (controls, insets),
`--radius-lg` 14 (cards), `--radius-xl` 20 (hero window, CTA band),
`--radius-pill` for badges, chips, toggles and segmented controls.

### Controls

One component set, defined once in `app.css` and used as classes so every
screen (and the 97 scoped style blocks) inherit it:

- `.btn` 34px, `--radius`, 500; variants `.btn-primary` (sage fill),
  default = secondary (surface + border), `.btn-ghost`, `.btn-danger`,
  sizes `.btn-sm` 28px and `.btn-lg` 42px. Hover lifts 1px with
  `--shadow-sm`, press returns to 0 — 150ms.
- `.input` / `select.input` 36px, `--radius`, focus ring = 3px accent at 25%.
- `.badge` pills with a soft tint of their colour and a dot; `.chip` pills
  for filters. Tints come in two kinds: `--*-soft` is opaque (mixed on
  `--surface`) for badges, tags and pills, so a badge keeps its contrast on
  a hovered or active row; `--*-tint` is translucent for nav pills,
  callouts, rings and row highlights. Text on either uses `--*-text`, one
  shade darker (lighter in dark mode) than the state colour, which is what
  keeps 12px badge text at AA.
- `.switch` — a real `<input type="checkbox">` drawn as a 36×20 toggle.
- `.radio` — a real `<input type="radio">` drawn as a 18px ring with a sage
  dot (policy matrix).
- `.tabs` / `.tab` — pill tabs in a `--bg-panel` track; the active tab is a
  white pill with `--shadow-sm`. Underline tabs are gone.
- `.seg` — segmented control (time range).
- `table.data` — 40px rows, no vertical rules, 1px row dividers at
  `--border`, mixed-case 12px/500 header on the surface, sticky header in
  scroll wells, hover tint, `.num` right-aligned tabular mono.

### App shell

- Sidebar 240px: wordmark, grouped nav (Monitor · Control · Grow · Account)
  with 18px inline SVG icons (`src/lib/components/Icon.svelte`), active item
  as a soft sage pill with a 600 label, `g x` hints shown on hover only.
- Top bar 56px, sticky, translucent (`backdrop-filter`): site switcher as a
  styled select with a site glyph on the left; docs link, theme, and the
  account menu as an avatar (initials) with org + email.
- Page header below the top bar: 28px title, segmented range control,
  refresh and page actions. No border; the content area is 32px padded on a
  12-column grid with 20px gaps.
- Stat tiles: label 13px/500, 32px tabular value, delta as a tinted pill,
  sparkline to the right, no inner borders.
- Drawers slide in with `--shadow-lg` over a blurred scrim; modals scale
  from 0.98 — 200ms, `cubic-bezier(.2,.8,.2,1)`.

### Marketing

- Sections 112px apart; `.wrap` 1120px, `.wrap-wide` 1240px.
- Hero: display headline, 18px lead, the decision stream as a floating
  window (`.window` chrome with three dots, `--radius-xl`, `--shadow-lg`,
  sage glow behind).
- Feature cards in a bento grid (2 wide + 1, 1 + 2 wide) instead of six
  equal cards; integration tabs as pill tabs; screenshots in a browser frame;
  comparison table zebra + sticky header; pricing cards with the highlighted
  plan raised; FAQ as accordion rows; closing CTA band with gradient glow.

- Marketing sub-pages (Radar, Agencies, GDPR, guides, bot directory): the
  same hero (eyebrow, display or 3xl headline, 18px lead) on `.glow-bg`,
  sections 96px apart, then content in `.panel` cards. Honesty blocks
  ("what this tool cannot know", "not built yet", "not in place yet") are
  `.panel-inset` wells or panels with a 3px top/left bar in `--warn`; the
  matching "can know" panel takes the bar in `--accent`.
- Verdict card (Radar): one `.panel` with a row of large `.badge` pills
  (allow/block/warn/ink) as the tally, a sentence per finding, then the
  filterable `table.data` with `.seg` filters below it.
- Directory facts: a `dl` in a two-column grid inside a card, the default
  policy as a single large badge in a side card; code via the docs'
  `CodeBlock`.
- Landing additions: the category framing (three reaction cards + a
  `.panel-inset` comparison), two audience pitch cards with check lists,
  the ecosystem grid (install command in a `--bg-panel` well with a ghost copy
  button) and a row of free-tool link cards.

### Auth and onboarding

Centred 420px card on a glow background; the wizard is a card with a
horizontal stepper (numbered dots connected by a line) above the form.

### Docs

Docs shell: left nav with small-caps-free group labels, active page as a
soft pill; right "On this page" rail with an active-section marker; code
blocks with a language tag and a copy button in a titlebar; callouts as
tinted rows with a 3px accent bar.

### Motion

Entrance fades 250ms, hover lifts 150ms, drawers/modals 200ms. Every
animation respects `prefers-reduced-motion` (global rule in `app.css`) and
the landing "Pause animations" control.

### Dark mode

Designed, not inverted: surfaces are lifted (`#282826` over `#1e1e1c`),
shadows are near-invisible and replaced by the 1px inner highlight, glows
are dimmer, borders use ink at 10% so they stay visible.

## Checks

- `tests/e2e/specs/a11y.spec.ts` must stay green in both themes and both
  languages (contrast ≥ AA, visible focus rings).
- Accessible names of buttons, links, headings and form fields are unchanged.
- Tour anchors (`data-tour=…`) are unchanged.
- Chart drawing (`StackedBar`, `LineChart`, `Histogram`, `Sparkline`,
  `MiniStack`) is untouched; only their chrome (head, legend, tooltip)
  follows the new system.
