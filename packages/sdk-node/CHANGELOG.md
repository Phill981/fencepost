# Changelog: @fencepost/node

## Unreleased

Security fixes. The first entry changes behaviour for every install behind a
proxy: read it before upgrading.

### Changed

- **Client IP without `trustedProxies` is the socket peer only.** No
  `X-Forwarded-For` or platform header is read any more. Before, a request
  without `ip` used the leftmost `x-forwarded-for` entry, which any client can
  set. Behind a proxy, load balancer or CDN, set `trustedProxies`, or every
  visitor gets the proxy's address (README "Client IP and proxies").
- **Platform presets need a matching source.** `cloudflare`, `vercel`, `fly`
  and `netlify` headers count only when the peer is in the platform's
  published ranges (`packages/testdata/platform-ranges.json`), the peer is a
  trusted proxy, or there is no socket address (edge/serverless). Before, any
  peer could set them.
- **Next.js adapter**: without `trustedProxies` it uses `["vercel"]` on Vercel
  (`VERCEL=1`) and `["netlify"]` on Netlify (`NETLIFY=true` or its edge
  runtime); anywhere else it warns once and sends no client IP until
  `trustedProxies` is set (it used to take the leftmost `x-forwarded-for`).
- **Paths are normalised** (shared vectors `packages/testdata/paths.json`):
  percent-escapes decoded except `%2F`, `%25`, `%3F`, `%23` and control
  characters, `//` collapsed, `.` / `..` resolved. The decision API, the
  `routes` filter, the verdict cache and events all use the normalised path,
  so `/%62log/x`, `//blog//x` and `/a/../blog/x` can no longer slip past a
  `/blog/*` rule. A Web Bot Auth signed request still sends the exact path its
  signature covers.
- **`routes` matches case-insensitively** (`/BLOG/x` is under `/blog/*`).
- **Verdict cache per route**: the key is `ip`, `ua`, method and normalised
  path (it was `ip` + `ua`), so a verdict for `/` is never reused for a route
  with its own rule, honeypot, challenge or charge. The query is not part of
  the key; repeat requests for one page stay cached.
- **Challenge page**: the return address is always a same-origin path
  (`//evil.com`, `/\evil.com` and targets with control characters return to
  `/`), and the inline configuration is escaped for the script element (`<`,
  `>`, `&`, U+2028, U+2029).
- **License disk cache** (`cachePath`) is written owner-only (`0600`) through
  a temp file and a rename; it holds the license JWT.
- **Cloudflare Worker template**: the license fetch has a 5 s timeout, the
  first requests wait for it at most 500 ms together (a hanging license API no
  longer stalls the site), a failed fetch is retried at most every 30 s, and
  paths are normalised and routes matched case-insensitively.
