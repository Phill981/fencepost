# Brand assets

Copied from the logo package in `fencepost-logo/` at the repository root (direction B,
"filter": a fence with a gap, one dot passing through).

- `lockup.svg` — mark + wordmark, `mark.svg` — mark only. Both are the light-background
  originals; `$lib/components/Logo.svelte` inlines them and swaps the two fills for the
  theme tokens (`--ink` for fence and letters, `--accent` for the dot), which reproduces the
  package's dark-background variant in dark mode.
- Favicons and app icons live in `static/` (`favicon.svg`, `favicon.ico`, 16/32/48 PNGs,
  `apple-touch-icon.png`, `icon-192.png`, `icon-512.png`, `site.webmanifest`).

Rules from the package: keep a clear space of one rail height around the logo; the mark is
never smaller than 16 px (below 24 px prefer the app icon); do not change colours,
proportions or the spacing between mark and wordmark.
