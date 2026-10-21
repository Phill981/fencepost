# Shared SDK test data

Every Fencepost SDK (Node with the Next.js adapter and the Cloudflare Worker
template, Python, Go, Ruby, PHP) runs these files in its own test suite, so
the languages cannot drift apart. Change a file here and every suite has to
agree; a behaviour that only one SDK implements is a bug.

| file | pins |
| --- | --- |
| `client-ip.json` | the client IP behind proxies (`trustedProxies` and friends): presets, platform headers and the resolution rules, including the default without configuration (socket peer only) |
| `platform-ranges.json` | where each platform preset's header may come from |
| `paths.json` | path normalisation (decide, `routes`, verdict cache, events), the challenge page's safe return address, the case-insensitive `routes` filter and a hostile return address for the script-escaping check |

## Updating the platform ranges

`platform-ranges.json` is data the SDKs embed (`PLATFORM_RANGES` /
`PlatformRanges`); each suite fails until its copy equals the file.

1. Fetch the sources listed under `sources` for each platform. Cloudflare
   publishes `https://www.cloudflare.com/ips-v4` and `.../ips-v6` (also
   `https://api.cloudflare.com/client/v4/ips`). Fly's proxy reaches an app over
   its private network; Vercel and Netlify publish no proxy ranges, which is
   why their lists are empty (their header then counts only without a socket
   address or through a trusted proxy).
2. Replace the `ranges` list, keep the order the platform publishes, and set
   `updated` to the date.
3. Copy the same list into every SDK: `packages/sdk-node/src/clientip.ts`,
   `packages/sdk-python/src/fencepost/clientip.py`,
   `packages/sdk-go/clientip.go`, `packages/sdk-ruby/lib/fencepost/client_ip.rb`,
   `packages/sdk-php/src/ClientIp.php`.
4. Run every SDK suite (they compare their table with this file and check
   that each range parses), add a CHANGELOG line per SDK, release.

A platform that adds or drops ranges between releases only matters for
installs that use that preset with a socket peer (Cloudflare in front of a
Node, Python, Go, Ruby or PHP origin); a peer outside the list falls back to
the peer itself, never to a header, so an outdated list fails safe.

## Extending the path vectors

Add a case to `paths.json` (`normalize`, `returnTo` or `routes`) and make
every SDK pass it. Only use `routes` patterns of the grammar all SDKs share
(exact paths and a trailing `/*`).
