# Fencepost crawler table (`bots.json`)

A versioned, machine-readable table of AI crawlers, AI agents, and the search
engine bots they are often confused with. It powers the
[Fencepost](https://fencepost.dev) decision API and SDK fast paths, and it is
published here as a standalone asset: use it in your own robots.txt tooling,
WAF rules, or analytics.

**PRs are welcome.** If an operator ships a new crawler, renames a UA token,
or starts publishing IP ranges, open a pull request against `bots.json` —
schema validation runs in CI, so you will know immediately if an entry is
malformed.

## Layout

```jsonc
{
  "version": "v2026.10.14.1",   // v<YYYY.MM.DD>.<same-day sequence>
  "families": [ ... ],          // AI crawlers and agents, one entry per UA token
  "search_engines": [ ... ],    // classic search crawlers (don't block these blindly!)
  "raw_tools": [ ... ]          // generic HTTP tooling UAs: unverified automation
}
```

### Families

One entry **per UA token**, even for operators that run several bots. That
way each token carries exactly one `purpose`, and a site can say "block
training crawlers, allow search indexing, rate-limit live agents" without
regex gymnastics.

| Field | Meaning |
| --- | --- |
| `id` | Stable key, `<operator>:<token>`, lowercase. Never recycled. |
| `operator` | Who runs the bot. |
| `name` | Canonical bot name as the operator spells it. |
| `ua_tokens` | Substrings that identify the bot in a `User-Agent` header. |
| `purpose` | `training` (bulk collection for model training), `search` (AI search / answer indexing), or `agent` (live, user-triggered fetches). |
| `verify` | How the operator lets you verify provenance: `ip` (published IP ranges), `rdns` (forward-confirmed reverse DNS), `wba` (Web Bot Auth / signed requests), `none` (no published verification — UA string only). |
| `ip_ranges` | Snapshot of the operator's published CIDRs at this `version`. Empty if the operator publishes none. |
| `ip_ranges_url` | Where the operator publishes ranges, if anywhere. The updater polls this. |
| `doc_url` | The operator's own documentation for the bot. `null` when the operator has not published any (we never guess URLs). |

Notes on a few entries:

- `google:google-extended` and `apple:applebot-extended` are **robots.txt
  opt-out tokens**, not distinct fetchers — traffic arrives under other UAs.
  They are listed so tooling that generates robots.txt policies can reason
  about them; their `verify` is `none`.
- `amazon:amazonbot` crawls for both search and Alexa answers; the table
  classifies it as `search`.
- Entries like Timpi, Omgili, ImagesiftBot, PanguBot and iaskspider have
  little or no public documentation; purposes reflect observed behaviour and
  default to `training`.

### Search engines

Same shape as families (minus `purpose`), plus `rdns_suffixes`: the DNS
suffixes a forward-confirmed reverse DNS lookup must land on. These bots
drive real referral traffic — Fencepost verifies them so spoofers can't
borrow Googlebot's name, but verified search engines should normally be
allowed.

### Raw tools

`raw_tools` lists generic HTTP tooling UAs (`curl`, `python-requests`,
`Scrapy`, ...). They are not operators and carry no purpose or verification:
anything matching these tokens is simply *unverified automation*. SDKs
classify them locally without a network round-trip.

## Versioning

`version` is `v<YYYY.MM.DD>.<n>` — the publication date plus a same-day
sequence number. Any change to the table (new family, changed ranges) bumps
the version and adds a [CHANGELOG](CHANGELOG.md) entry. SDKs fetch tables by
version, so a version string always identifies exactly one table.

## The updater

This directory is also a Python project (managed with [uv](https://docs.astral.sh/uv/))
containing the updater that keeps `ip_ranges` fresh:

```sh
uv sync
uv run python -m fencepost_bots.updater --file bots.json --dry-run  # show the diff
uv run python -m fencepost_bots.updater --file bots.json            # write + changelog
```

It fetches every `ip_ranges_url`, normalizes the operator's prefix format to
CIDR strings, diffs against the current table, bumps the version when
something changed, and prepends a CHANGELOG entry. Fetch failures for one
operator never block updates for the others.

### Hydrated ranges

The `ip_ranges` arrays in `bots.json` hold real published ranges, last pulled
2026-10-15 (see the `version` field and [CHANGELOG](CHANGELOG.md) for the
exact snapshot). Sources currently polled: OpenAI (GPTBot, ChatGPT-User,
OAI-SearchBot), Google (Googlebot / GoogleOther), Microsoft (Bingbot),
Perplexity (PerplexityBot, Perplexity-User), Apple (Applebot), DuckDuckGo
(DuckDuckBot / DuckAssistBot — one shared list), and Common Crawl (CCBot).
Anthropic does not publish an IP range file, so its entries stay empty. To
refresh, run the updater:

```sh
uv run python -m fencepost_bots.updater --file bots.json
```

Development:

```sh
uv run ruff check .
uv run pytest
```

## Contributing

- Keep entries alphabetically grouped by operator and one UA token per
  family entry.
- Only add `doc_url` / `ip_ranges_url` values that really exist — leave them
  `null` rather than guessing.
- Run `uv run pytest` before opening a PR; the schema tests are the
  contract.
