import type { Translation } from '../types';

/** Landing page (/) and the pricing page chrome. */
export const en = {
	'home.title': 'Fencepost — The 1-line EU-native AI bot defender',
	'home.description':
		'Fencepost: the 1-line EU-native AI bot defender. Zero DNS friction, zero GDPR headaches, total control over how AI models consume your site — allow, cache, delay, block or charge per crawler and per route.',
	'home.eyebrow': 'The 1-line EU-native AI bot defender',
	'home.h1a': "Know what's crawling you.",
	'home.h1b': 'Then decide.',
	'home.sub':
		'Zero DNS friction. Zero GDPR headaches. Total control over how AI models consume your site — every bot by name, a decision per family and per route, enforced from one middleware line that fails open.',
	'home.problem.take.title': 'They take',
	'home.problem.take.body':
		'AI training crawlers copy your articles, docs and prices into models that never send a visitor back.',
	'home.problem.inflate.title': 'They inflate',
	'home.problem.inflate.body':
		'Automated traffic skews pageviews, conversion rates and the “users” your analytics reports.',
	'home.problem.cost.title': 'They cost',
	'home.problem.cost.body':
		'Every crawl is compute, egress and a hosting bill you pay for someone else’s product.',
	'home.openDashboard': 'Open the dashboard',
	'home.seeDetection': 'How detection works',
	'home.facts': 'Product facts',
	'home.stat.families': 'crawler families in the operator table',
	'home.stat.layers': 'detection layers — never one signal alone',
	'home.stat.p99': 'decision time on the fast path',
	'home.stat.timeout': 'hard timeout — then the request is allowed through',
	'home.stat.sdks': 'SDKs and templates: Node, Python, Go, Ruby, PHP, Worker',
	'home.stat.retention': 'raw retention — IP prefixes only, User-Agents hashed',

	'home.how': 'How it works',
	'home.howLead':
		'Three steps, in this order. The middleware ships with your next deploy; everything after that happens in the dashboard.',
	'home.step1': 'Install one line',
	'home.step1Body':
		'One package, one middleware line, shipped with your next deploy. The SDK classifies every request locally against the fast-path table and asks the decision API only for the unknowns — no DNS change, nothing in front of your origin, nothing of ours in your critical path.',
	'home.step2': 'Monitor: every bot by name',
	'home.step2Body':
		'The versioned operator table identifies GPTBot, ClaudeBot, Bytespider and {n} other families on their very first request, verified against published IP ranges, reverse DNS or a Web Bot Auth signature. For the first 7 days every rule only records what it would have done.',
	'home.step3': 'Decide per family and route, then enforce',
	'home.step3Body':
		'Allow, limit, cache, tarpit, block or charge — per family group, with route rules on top. When the log looks right, flip a route from monitor to enforce in the dashboard. The SDK follows within about two minutes, no redeploy.',

	'home.detect.title': 'The detection stack',
	'home.detect.lead':
		'Detection is a layered score, not a single rule. Five layers add weighted evidence to a 0–100 automation score and a best-guess family; your policy turns that into a verdict.',
	'home.detect.p1.title': 'Never one signal alone',
	'home.detect.p1.body':
		'Each layer adds documented weights to the score. The HTTP/2 fingerprint, for example, tops out at +50 — below the 60 edge of “likely automation” — so no single late signal can block on its own.',
	'home.detect.p2.title': 'Ordered by cost',
	'home.detect.p2.body':
		'Identity and network checks run on every request in microseconds; behaviour, fingerprints and reputation only when the cheap layers are inconclusive. The SDK’s fast-path answers most known bots without a network call.',
	'home.detect.p3.title': 'Monitor → enforce',
	'home.detect.p3.body':
		'Every site starts in monitor mode: the score is computed, the verdict is recorded, nothing is blocked. Flip a route to enforce when the log shows what you expect — in the dashboard, no redeploy.',

	'home.demo.title': 'What would happen to this request?',
	'home.demo.lead':
		'Pick a request and watch the layers fire. The weights are the documented seed weights, the families come from the real operator table, the policy is the shipped default — computed in your browser, not a live decision.',
	'home.demo.stackLabel': 'The five detection layers',
	'home.demo.layer.identity.title': 'Declared identity',
	'home.demo.layer.identity.body':
		'User-Agent token against the operator table, published IP ranges, forward-confirmed reverse DNS, Web Bot Auth signatures (RFC 9421, Ed25519).',
	'home.demo.layer.network.title': 'Network',
	'home.demo.layer.network.body':
		'Datacenter ranges, raw-tool User-Agents, missing Accept-Language, Accept and Referer headers.',
	'home.demo.layer.behaviour.title': 'Behaviour',
	'home.demo.layer.behaviour.body':
		'Request rate per source, honeypot paths, HTML-to-asset ratio, metronomic timing — counters in Redis, fail-open.',
	'home.demo.layer.late.title': 'Late layers',
	'home.demo.layer.late.body':
		'JA4 TLS fingerprint, HTTP/2 fingerprint and the opt-in client challenge — only when layers 1–3 leave the score below 60.',
	'home.demo.layer.reputation.title': 'Shared reputation',
	'home.demo.layer.reputation.body':
		'Decayed aggregates per network prefix and fingerprint from every consenting site — only while the score is still unsure.',
	'home.demo.state.skippedIdentity': 'not run — a declared identity answered',
	'home.demo.state.skippedScore': 'not run — score after layers 1–3 already {n}',
	'home.demo.state.neutral': 'no signal',
	'home.demo.pick': 'Pick a request',
	'home.demo.preset.gptbot': 'GPTBot, verified',
	'home.demo.preset.spoofed': 'GPTBot from a Hetzner IP',
	'home.demo.preset.googlebot': 'Googlebot',
	'home.demo.preset.wba': 'ChatGPT-User, signed',
	'home.demo.preset.requests': 'python-requests',
	'home.demo.preset.headless': 'Headless browser',
	'home.demo.preset.reputation': 'Known-bad network',
	'home.demo.preset.human': 'A person on Safari',
	'home.demo.ua': 'User-Agent',
	'home.demo.ipLabel': 'Source IP',
	'home.demo.route': 'Route',
	'home.demo.ip.inside': 'inside OpenAI’s published ranges',
	'home.demo.ip.outside': 'outside every published range',
	'home.demo.ip.rdns': 'reverse DNS confirms googlebot.com',
	'home.demo.ip.wba': 'Signature-Agent: chatgpt.com',
	'home.demo.ip.datacenter': 'datacenter range',
	'home.demo.ip.residential': 'residential ISP, all headers present',
	'home.demo.sig.verifiedIp':
		'UA token matches; IP inside the operator’s published ranges → verified',
	'home.demo.sig.impersonator':
		'UA claims GPTBot; IP outside OpenAI’s published ranges → impersonator',
	'home.demo.sig.verifiedRdns':
		'Forward-confirmed reverse DNS to googlebot.com → verified search engine',
	'home.demo.sig.wba':
		'Valid Web Bot Auth signature from chatgpt.com’s key directory → verified regardless of IP',
	'home.demo.sig.rawTool': 'Raw tool User-Agent',
	'home.demo.sig.datacenter': 'Source IP in a datacenter range',
	'home.demo.sig.noLang': 'No Accept-Language header',
	'home.demo.sig.noReferer': 'No Referer header',
	'home.demo.sig.rate120': '≥ 120 requests per minute from one source',
	'home.demo.sig.assets': '≥ 10 HTML requests, no assets fetched',
	'home.demo.sig.timing': 'Metronomic inter-request timing',
	'home.demo.sig.ja4Rotation': 'One JA4 fingerprint, more than 5 User-Agents in 10 minutes',
	'home.demo.sig.h2Library': 'Browser User-Agent on a Go/curl HTTP/2 fingerprint',
	'home.demo.sig.h2Match': 'HTTP/2 fingerprint matches the claimed browser',
	'home.demo.sig.rep70': 'Shared reputation of the /24 at 70 or above',
	'home.demo.score': 'Automation score',
	'home.demo.band.human': 'human',
	'home.demo.band.unsure': 'unsure',
	'home.demo.band.likely': 'likely automation',
	'home.demo.band.confirmed': 'confirmed',
	'home.demo.family': 'Family',
	'home.demo.verified': 'verified',
	'home.demo.unverified': 'unverified',
	'home.demo.policy': 'Policy',
	'home.demo.ruleLabel': 'block AI training',
	'home.demo.modeLabel': 'Mode',
	'home.demo.would': 'would {action} — recorded, request passed',
	'home.demo.reason.search':
		'Verified search engines are allowed by default, whatever the other rules say.',
	'home.demo.reason.rule': 'Route rule /blog/*: block AI training crawlers.',
	'home.demo.reason.default': 'Site default for this group: allow.',
	'home.demo.reason.unverified':
		'Site default for unverified automation: limit (HTTP 429 with Retry-After).',
	'home.demo.reason.spoofed':
		'A spoofed family never inherits the real operator’s allowance: blocked.',
	'home.demo.reason.human':
		'Score in the human band: allowed, nothing recorded beyond the sampled event.',
	'home.demo.note':
		'Illustration with the documented seed weights and the default policy — not a live decision.',
	'home.demo.docs': 'How detection works',
	'home.v.allow': 'allow',
	'home.v.limit': 'limit',
	'home.v.block': 'block',

	'home.stream.time': 'time',
	'home.stream.family': 'family',
	'home.stream.route': 'route',
	'home.stream.layer': 'layer',
	'home.stream.score': 'score',
	'home.stream.layer.fastpath': 'fast-path',
	'home.stream.layer.identity': 'identity',
	'home.stream.layer.network': 'network',
	'home.stream.layer.behaviour': 'behaviour',
	'home.stream.layer.ja4': 'JA4 · HTTP/2',
	'home.stream.layer.reputation': 'reputation',

	'home.whoShowsUp': 'Who shows up',
	'home.legend': 'Chip colors by crawler purpose',
	'home.legendTraining': 'training',
	'home.legendSearch': 'search',
	'home.legendAgent': 'agent',
	'home.botStats': '{families} families · {search} verified search engines · {raw} raw tools',
	'home.browse': 'Browse the directory',
	'home.tableNote': 'The operator table is versioned, refreshed daily, and open source.',

	'home.tour.title': 'The dashboard, screen by screen',
	'home.tour.lead':
		'Real screens from the Demo Site of the simulation lab: the traffic is simulated, the screens are the product.',
	'home.tour.tabs': 'Dashboard screens',
	'home.tour.open': 'Open in the dashboard',
	'home.tour.caption': 'Demo Site · simulated traffic · light and dark follow your theme',
	'home.tour.overview.title': 'Overview',
	'home.tour.overview.body':
		'The ten-second answer: requests, automated share, blocked and unverified automation with the change against the previous window; classification over time; the top families with trend, verified share and the action in force.',
	'home.tour.overview.alt':
		'Overview screen with four stat tiles, a stacked bar chart of traffic classes over 24 hours, a top-families table and a verification line chart.',
	'home.tour.traffic.title': 'Traffic',
	'home.tour.traffic.body':
		'Every sampled request, filterable by family, class, action, route, country and flag, with saved views. The drawer shows the policy that fired and every signal: User-Agent, verification, TLS fingerprint, score, decision latency.',
	'home.tour.traffic.alt':
		'Traffic screen with a filterable request table and an open request drawer listing the policy that fired and the signals of one GPTBot request.',
	'home.tour.policies.title': 'Policies',
	'home.tour.policies.body':
		'Site defaults as one matrix of family group × action — allow, limit, cache, tarpit, block, charge. Route rules with their own mode, an allowlist, and a plain-language diff before anything is published. Monitor mode is dashed: nothing is blocked until you say so.',
	'home.tour.policies.alt':
		'Policies screen showing the site-defaults matrix of six family groups against six actions in monitor mode, and the pay-per-crawl price panel.',
	'home.tour.bots.title': 'Bots',
	'home.tour.bots.body':
		'One row per operator family: purpose, verification, requests, trend and the action for that family. Above the table, recommendations from consenting similar sites — what most of them do differently — with one-click apply.',
	'home.tour.bots.alt':
		'Bots screen with a recommendations panel and a table of families: GPTBot, ClaudeBot, PerplexityBot, Googlebot and Bytespider with verification badges and action dropdowns.',
	'home.tour.visibility.title': 'AI visibility',
	'home.tour.visibility.body':
		'Which AI search engines and assistants read the site, which routes they index and how fresh their copy is. A “blocked but valuable” callout names crawlers your policy withholds that would cite you, next to the visits AI assistants refer.',
	'home.tour.visibility.alt':
		'AI visibility screen with tiles for AI search requests, crawlers seen, routes indexed and visits from AI assistants, a blocked-but-valuable callout and a line chart.',
	'home.tour.benchmarks.title': 'Benchmarks',
	'home.tour.benchmarks.body':
		'Your automated, verified, unverified and blocked shares against the median and the p25–p75 band of similar consenting sites — never fewer than 5 sites from 3 organisations, your own excluded. Below: where traffic comes from, which networks and which TLS fingerprints.',
	'home.tour.benchmarks.alt':
		'Benchmarks panel comparing five shares with the median of consenting sites, above tables of countries, networks and JA4 fingerprints.',
	'home.tour.monetize.title': 'Pay-per-crawl',
	'home.tour.monetize.body':
		'Beta. Verified AI crawlers on a charge rule get HTTP 402 with your crawler-price until they send a matching crawler-max-price. A ledger per family shows charged, declined and would-charge counts. Settlement is not live: nothing is billed, nothing is settled.',
	'home.tour.monetize.alt':
		'Pay-per-crawl screen with a beta banner, tiles for would-be billing, charged and declined requests, a three-step explanation, the price rules and a ledger by crawler family.',
	'home.tour.portfolio.title': 'Portfolio',
	'home.tour.portfolio.body':
		'Every site of your organisations on one screen: mode, requests, automated, blocked and verified shares with their change, trend, top family and the alerts of the last 24 hours. Click a row to open that site; export a white-label client report.',
	'home.tour.portfolio.alt':
		'Portfolio screen with six totals and a table of four sites showing mode, requests, automated and blocked shares, trend, top family and alerts.',

	'home.int.title': 'One line in your stack',
	'home.int.lead':
		'The same six behaviours in every SDK — extract, fast-path, decide, enforce, report, refresh-license — so the install is a single middleware line wherever you run.',
	'home.int.tabs': 'SDKs and tools',
	'home.int.docs': 'Read the docs',
	'home.int.next.note':
		'@fencepost/node ships the Next.js middleware and a core createFencepost() for any Node server. Monitor by default; the dashboard’s per-route mode wins.',
	'home.int.worker.note':
		'For sites without a code path to change: a Worker template that calls the same decision API and forwards to your origin. The key stays a wrangler secret, out of the config.',
	'home.int.python.note':
		'One add_middleware for FastAPI, Starlette and Django ASGI. Route patterns, mode and on_error as keyword arguments.',
	'home.int.go.note':
		'Stdlib net/http middleware. fp.Decide never panics and waits at most 25 ms for the API.',
	'home.int.ruby.note':
		'Rack middleware for Rails, Sinatra and Hanami — one use line in config.ru.',
	'home.int.php.note':
		'PSR-15 middleware for Slim; a Laravel middleware class and a Symfony listener are in the docs.',
	'home.int.cli.note':
		'Before you install anything: the free log analyzer reads nginx, Apache, Caddy and Vercel logs offline and prints who crawled you, with an impersonator banner.',
	'home.int.mcp.note':
		'Ask your traffic and change policies from Claude Desktop or Claude Code. Every write shows a preview and asks first — or run it read-only.',
	'home.int.f1.title': 'Six behaviours, every SDK',
	'home.int.f1.body':
		'Extract, fast-path, decide, enforce, report, refresh-license — so the docs and the Install screen stay uniform and a verdict means the same thing everywhere.',
	'home.int.f2.title': 'Fail-open on the request path',
	'home.int.f2.body':
		'No SDK ever raises: 25 ms deadline, then allow (or allow-flagged). Reporting is fire-and-forget; cached tables keep known bots filtered for up to 24 h without the API.',
	'home.int.f3.title': 'Kill switch',
	'home.int.f3.body':
		'FENCEPOST_MODE=off takes the SDK out of the path entirely. Monitor never enforces; enforce follows the dashboard’s per-route mode.',

	'home.beyond.title': 'Beyond blocking',
	'home.beyond.lead':
		'Control first. Once you see your traffic clearly, the same data answers questions blocking never could.',
	'home.beta': 'beta',
	'home.beyond.analytics.title': 'Bot-free analytics',
	'home.beyond.analytics.body':
		'The Analytics check screen exports human-only traffic as CSV or JSON to put next to GA4 or Plausible, and the SDKs can tag each request with its traffic class so your own analytics can filter.',
	'home.beyond.analytics.link': 'Analytics check',
	'home.beyond.visibility.title': 'AI visibility',
	'home.beyond.visibility.body':
		'Which AI search engines and assistants read the site, what they read, how fresh their copy is, which valuable crawlers your policy withholds — and the visits AI assistants refer back.',
	'home.beyond.visibility.link': 'AI visibility',
	'home.beyond.llms.title': 'robots.txt and llms.txt',
	'home.beyond.llms.body':
		'Both are generated from the active policy, so polite crawlers and AI assistants get the same answer your middleware enforces. llms.txt keeps your own links and summary; its “Allowed for AI” section is rebuilt from the policy.',
	'home.beyond.llms.link': 'Policies docs',
	'home.beyond.ppc.title': 'Pay-per-crawl',
	'home.beyond.ppc.body':
		'Verified AI crawlers on a charge rule get HTTP 402 with a crawler-price header until they send a matching crawler-max-price (the Cloudflare header convention). A ledger shows what would be billed. Beta: settlement is not live, nothing is settled yet.',
	'home.beyond.ppc.link': 'Pay-per-crawl',
	'home.beyond.report.title': 'Public bot report',
	'home.beyond.report.body':
		'An opt-in, anonymised report of who crawls your site at /r/<token>, with a link preview when you share it. Shares only — no routes, IPs or exact counts — and revocable at once.',
	'home.beyond.report.link': 'What it publishes',
	'home.beyond.agency.title': 'Portfolio and white-label',
	'home.beyond.agency.body':
		'Every client site on one screen with mode, shares, trend and alerts, and printable client reports under your display name, logo and accent colour.',
	'home.beyond.agency.link': 'Portfolio',

	'home.trust.title': 'Trust & compliance',
	'home.trust.lead':
		'Built from Vienna for teams that need a GDPR-clean vendor. Every claim here names what the code does today; what is not in place yet is listed on the trust page.',
	'home.trust.region.title': 'EU data region by default',
	'home.trust.region.body':
		'Each site is eu or us (opt-in). The license names the region; events are written only to that region’s store and read only from it. The region locks once data exists.',
	'home.trust.stored.title': 'What is stored',
	'home.trust.stored.body':
		'Metadata only: the /24 or /48 prefix, never the IP; a 64-bit hash of the User-Agent; path without query; no bodies, no cookies, no auth headers.',
	'home.trust.retention.title': '30-day retention',
	'home.trust.retention.body':
		'Raw events expire after 30 days; hourly rollups are kept 13 months; shared-reputation entries expire after 6 hours.',
	'home.trust.docs.title': 'DPA and SOC 2-lite docs',
	'home.trust.docs.body':
		'An Art. 28 DPA template and security docs structured like the SOC 2 criteria, available on request. No certification: the docs say what exists and what does not.',
	'home.trust.signin.title': 'Sign-in',
	'home.trust.signin.body':
		'Single-use magic link (15 minutes) or GitHub, optional TOTP second factor, server-side sessions you can end everywhere.',
	'home.trust.hardening.title': 'Session hardening',
	'home.trust.hardening.body':
		'CSRF token on every cookie-authenticated change, HttpOnly/SameSite/Secure cookies, rate limits on sign-in and the API, expiring management tokens, an audit log.',
	'home.trust.failopen.title': 'Fail-open availability',
	'home.trust.failopen.body':
		'An outage of Fencepost never takes your site down: 25 ms deadline, then allow. Cached tables keep known bots filtered for up to 24 h.',
	'home.trust.company.title': 'Operated from Austria',
	'home.trust.company.body':
		'{company}, an Austrian company under the GDPR. Impressum, terms and privacy policy in German and English.',
	'home.trust.linksLabel': 'Trust and legal pages',
	'home.trust.linkTrust': 'Trust & security',
	'home.trust.linkPrivacy': 'Privacy & data',
	'home.trust.linkPolicy': 'Privacy policy',

	'home.who.title': 'Who it is for',
	'home.who.lead':
		'Teams of one to ten engineers with a site or API they care about and no appetite for an enterprise contract.',
	'home.who.metricLabel': 'What the dashboard shows',
	'home.who.publishers.title': 'Publishers and media',
	'home.who.publishers.body':
		'Block AI training crawlers on /articles/* while search and AI answer engines keep indexing; limit the scrapers that never identify themselves; price verified crawlers once pay-per-crawl leaves beta.',
	'home.who.publishers.metric': 'Blocked share · AI-assistant referrals · top families',
	'home.who.docs.title': 'Docs sites and SaaS',
	'home.who.docs.body':
		'Keep docs readable for the AI assistants that send users back, catch unverified automation on /api/* and /pricing, and see which assistants actually refer sign-ups.',
	'home.who.docs.metric': 'AI visibility: routes indexed · visits from AI assistants',
	'home.who.shop.title': 'E-commerce',
	'home.who.shop.body':
		'Rate-limit catalogue scrapers by behaviour and fingerprint, keep Googlebot untouched, and export bot-free traffic so conversion rates stop being diluted.',
	'home.who.shop.metric': 'Automated share on /products/* · Analytics check: human share',
	'home.who.agencies.title': 'Agencies',
	'home.who.agencies.body':
		'One portfolio across every client site, mode and alerts at a glance, white-label client reports with your name and logo, and a public report link for the pitch.',
	'home.who.agencies.metric': 'Portfolio: sites in monitor · alerts 24 h · client report',

	'home.cmp.title': 'How it compares',
	'home.cmp.lead':
		'Generic categories, no vendor names, no invented numbers. Where another approach is stronger, the table says so.',
	'home.cmp.capability': 'Capability',
	'home.cmp.col.robots': 'robots.txt alone',
	'home.cmp.col.cdn': 'CDN bot management',
	'home.cmp.col.toll': 'Pay-per-crawl tollbooth',
	'home.cmp.col.fp': 'Fencepost',
	'home.cmp.row.see.label': 'Sees every crawler by name',
	'home.cmp.row.see.robots': 'No — a text file sees nothing',
	'home.cmp.row.see.cdn': 'Yes, for traffic routed through the CDN',
	'home.cmp.row.see.toll': 'Only the crawlers that come through the gate',
	'home.cmp.row.see.fp':
		'Yes — every request, in your middleware, verified where the operator allows it',
	'home.cmp.row.enforce.label': 'Enforces, not just asks',
	'home.cmp.row.enforce.robots': 'No — robots.txt is a request that polite crawlers honour',
	'home.cmp.row.enforce.cdn': 'Yes',
	'home.cmp.row.enforce.toll': 'Yes, at the gate',
	'home.cmp.row.enforce.fp': 'Yes — allow, limit, cache, tarpit, block, charge',
	'home.cmp.row.dns.label': 'Works without a DNS or CDN change',
	'home.cmp.row.dns.robots': 'Yes',
	'home.cmp.row.dns.cdn': 'No — your traffic must route through them',
	'home.cmp.row.dns.toll': 'Usually a proxy or a CDN integration',
	'home.cmp.row.dns.fp': 'Yes — one package, metadata only',
	'home.cmp.row.route.label': 'Per-route policy, changed without a redeploy',
	'home.cmp.row.route.robots': 'Path rules, voluntary',
	'home.cmp.row.route.cdn': 'Rules in their console',
	'home.cmp.row.route.toll': 'Per content set, typically',
	'home.cmp.row.route.fp':
		'Rules in code, actions flipped in the dashboard within about two minutes',
	'home.cmp.row.monitor.label': 'Monitor before enforcing',
	'home.cmp.row.monitor.robots': 'Not applicable',
	'home.cmp.row.monitor.cdn': 'Often a log-only mode',
	'home.cmp.row.monitor.toll': 'Rarely',
	'home.cmp.row.monitor.fp':
		'Default for the first 7 days; every rule shows what it would have done',
	'home.cmp.row.search.label': 'Verified search engines kept safe',
	'home.cmp.row.search.robots': 'If you maintain the list',
	'home.cmp.row.search.cdn': 'Yes',
	'home.cmp.row.search.toll': 'Depends on the product',
	'home.cmp.row.search.fp':
		'Always allowed by default, verified by reverse DNS and published ranges',
	'home.cmp.row.failopen.label': 'When the vendor is down',
	'home.cmp.row.failopen.robots': 'Nothing changes',
	'home.cmp.row.failopen.cdn': 'Your site is behind them',
	'home.cmp.row.failopen.toll': 'Depends on the integration',
	'home.cmp.row.failopen.fp': 'Fail-open: 25 ms timeout, then the request passes',
	'home.cmp.row.region.label': 'EU data region',
	'home.cmp.row.region.robots': 'Not applicable',
	'home.cmp.row.region.cdn': 'Depends on plan and vendor',
	'home.cmp.row.region.toll': 'Varies',
	'home.cmp.row.region.fp': 'EU by default, US opt-in, enforced on every write and read',
	'home.cmp.row.ppc.label': 'Pay-per-crawl',
	'home.cmp.row.ppc.robots': 'No',
	'home.cmp.row.ppc.cdn': 'Some offer it, on their network',
	'home.cmp.row.ppc.toll': 'The core product',
	'home.cmp.row.ppc.fp': 'Beta: HTTP 402 with crawler-price; no settlement yet',
	'home.cmp.row.depth.label': 'Detection depth',
	'home.cmp.row.depth.robots': 'None',
	'home.cmp.row.depth.cdn': 'Deep — years of fingerprint data across their whole network',
	'home.cmp.row.depth.toll': 'Identity of the crawlers that pay',
	'home.cmp.row.depth.fp':
		'Five layers with published seed weights and shared reputation; raises the cost of scraping, not a wall',
	'home.cmp.row.price.label': 'How you buy',
	'home.cmp.row.price.robots': 'Free',
	'home.cmp.row.price.cdn': 'Bundled with the CDN plan or an enterprise contract',
	'home.cmp.row.price.toll': 'Revenue share or contract',
	'home.cmp.row.price.fp': 'Free tier, paid from €19 a month, credit card, no sales call',
	'home.cmp.note':
		'A determined scraper with residential proxies and a real browser gets through any of these. Fencepost identifies the large majority that never try that hard and records exactly who did what.',

	'home.pricing': 'Pricing',
	'home.pricingLead':
		'Decisions are what you pay for — one classified request is one decision. Every tier includes the full operator table and the fail-open middleware.',
	'home.mostTeams': 'Most teams',
	'home.tag.Free': 'For side projects',
	'home.tag.Starter': 'For solo founders',
	'home.tag.Growth': 'For growing SaaS teams',
	'home.tag.Scale': 'For larger SMBs and agencies',
	'home.seeDetails': 'See details',
	'home.fullPricing': 'Full pricing & comparison',

	'home.questions': 'Questions',
	'home.faq.googleQ': 'Does it block Google?',
	'home.faq.googleA':
		'No. Googlebot, Bingbot, Applebot and the other verified search engines are checked by reverse DNS and published ranges and allowed by default on every route, whatever the other rules say. A “Googlebot” from a datacenter that fails verification is a different family — and that one is blocked.',
	'home.faq.storedQ': 'Where is my data stored, and what exactly?',
	'home.faq.storedA':
		'In the data region of the site — EU by default, US only if you opt in — enforced on every write and read. Stored per request: the /24 or /48 prefix, a hash of the User-Agent, path, method and the decision. Never bodies, never cookies, never raw IPs. Raw events expire after 30 days.',
	'home.faq.tryQ': 'Can I try it without blocking anything?',
	'home.faq.tryA':
		'Yes — that is the default. Every site spends its first 7 days in monitor mode: every verdict is recorded as “would have”, nothing is enforced, and the free tier needs no card. Even before installing, the log analyzer CLI reads an existing access log offline.',
	'home.faq.ppcQ': 'How does pay-per-crawl work?',
	'home.faq.ppcA':
		'Verified AI crawlers on a route with a charge rule get HTTP 402 and a crawler-price header; a crawler that retries with a matching crawler-max-price gets the page and lands in the ledger. It is a beta: the header convention is Cloudflare’s, there is no IETF standard yet, and settlement is not live — nothing is billed or paid.',
	'home.honestQ': 'Will this stop every scraper?',
	'home.honestA':
		'No. A determined scraper with residential proxies and a real browser can still get through. Fencepost identifies the large majority that never try that hard, makes the rest pay a real cost in time and effort, and records exactly who did what — which is what you need to act.',
	'home.allQuestions': 'All questions',
	'home.ctaTitle': "See who's crawling you by tonight.",
	'home.ctaBody':
		'Install in monitor mode over coffee. The dashboard fills within minutes, and nothing is blocked until you decide.',
	'home.readDocs': 'Read the docs',

	'pricing.title': 'Pricing — Fencepost',
	'pricing.description':
		'Fencepost pricing: free monitoring and known-crawler blocking, paid tiers from €19/mo. Metered overage with a spend cap you set, 14-day Growth trial, no card.',
	'pricing.h1': 'Pricing',
	'pricing.sub':
		'Decisions are what you pay for — one classified request is one decision. Every tier includes the full operator table and fail-open middleware.',
	'pricing.plans': 'Plans',
	'pricing.compare': 'Feature comparison',
	'pricing.everything': 'Everything, by tier',
	'pricing.feature': 'Feature',
	'pricing.yes': 'included',
	'pricing.no': 'not included',
	'pricing.cta':
		'Start in monitor mode on the free tier — see your own traffic before you decide anything.'
};

export const de: Translation<typeof en> = {
	'home.title': 'Fencepost – Der EU-native KI-Bot-Schutz in einer Zeile',
	'home.description':
		'Fencepost: der EU-native KI-Bot-Schutz in einer Zeile. Keine DNS-Umstellung, kein DSGVO-Kopfzerbrechen, volle Kontrolle darüber, wie KI-Modelle Ihre Website nutzen – zulassen, cachen, bremsen, blockieren oder kassieren, je Crawler und je Route.',
	'home.eyebrow': 'Der EU-native KI-Bot-Schutz in einer Zeile',
	'home.h1a': 'Wissen, wer Sie crawlt.',
	'home.h1b': 'Dann entscheiden.',
	'home.sub':
		'Keine DNS-Umstellung. Kein DSGVO-Kopfzerbrechen. Volle Kontrolle darüber, wie KI-Modelle Ihre Website nutzen – jeder Bot mit Namen, eine Entscheidung je Familie und je Route, durchgesetzt mit einer Middleware-Zeile, die im Zweifel durchlässt.',
	'home.problem.take.title': 'Sie nehmen',
	'home.problem.take.body':
		'KI-Trainings-Crawler kopieren Ihre Artikel, Doku und Preise in Modelle, die nie einen Besucher zurückschicken.',
	'home.problem.inflate.title': 'Sie verzerren',
	'home.problem.inflate.body':
		'Automatisierter Traffic verfälscht Seitenaufrufe, Conversion-Raten und die „Nutzer“, die Ihre Analytics ausweist.',
	'home.problem.cost.title': 'Sie kosten',
	'home.problem.cost.body':
		'Jeder Crawl ist Rechenzeit, Traffic und eine Hosting-Rechnung, die Sie für das Produkt eines anderen bezahlen.',
	'home.openDashboard': 'Zum Dashboard',
	'home.seeDetection': 'So funktioniert die Erkennung',
	'home.facts': 'Fakten zum Produkt',
	'home.stat.families': 'Crawler-Familien in der Betreiber-Tabelle',
	'home.stat.layers': 'Erkennungsebenen – nie ein Signal allein',
	'home.stat.p99': 'Entscheidungszeit auf dem Fast Path',
	'home.stat.timeout': 'harter Timeout – danach wird die Anfrage durchgelassen',
	'home.stat.sdks': 'SDKs und Vorlagen: Node, Python, Go, Ruby, PHP, Worker',
	'home.stat.retention': 'Rohdaten-Aufbewahrung – nur IP-Präfixe, User-Agents gehasht',

	'home.how': 'So funktioniert es',
	'home.howLead':
		'Drei Schritte, in dieser Reihenfolge. Die Middleware geht mit Ihrem nächsten Deployment live; alles danach passiert im Dashboard.',
	'home.step1': 'Eine Zeile installieren',
	'home.step1Body':
		'Ein Paket, eine Middleware-Zeile, mit dem nächsten Deployment ausgeliefert. Das SDK klassifiziert jede Anfrage lokal anhand der Fast-Path-Tabelle und fragt die Entscheidungs-API nur bei Unbekanntem – keine DNS-Änderung, nichts vor Ihrem Origin, nichts von uns in Ihrem kritischen Pfad.',
	'home.step2': 'Überwachen: jeder Bot mit Namen',
	'home.step2Body':
		'Die versionierte Betreiber-Tabelle erkennt GPTBot, ClaudeBot, Bytespider und {n} weitere Familien schon bei der ersten Anfrage – verifiziert über veröffentlichte IP-Bereiche, Reverse-DNS oder eine Web-Bot-Auth-Signatur. In den ersten 7 Tagen protokolliert jede Regel nur, was sie getan hätte.',
	'home.step3': 'Je Familie und Route entscheiden, dann durchsetzen',
	'home.step3Body':
		'Zulassen, drosseln, Cache, Tarpit, blockieren oder berechnen – je Familiengruppe, mit Routenregeln darüber. Passt das Protokoll, stellen Sie eine Route im Dashboard von Überwachen auf Durchsetzen. Das SDK folgt innerhalb von etwa zwei Minuten, ohne neues Deployment.',

	'home.detect.title': 'Der Erkennungs-Stack',
	'home.detect.lead':
		'Erkennung ist ein geschichteter Score, keine einzelne Regel. Fünf Ebenen liefern gewichtete Belege für einen Automatisierungs-Score von 0–100 und eine wahrscheinlichste Bot-Familie; Ihre Richtlinie macht daraus eine Entscheidung.',
	'home.detect.p1.title': 'Nie ein Signal allein',
	'home.detect.p1.body':
		'Jede Ebene addiert dokumentierte Gewichte zum Score. Der HTTP/2-Fingerprint etwa bringt höchstens +50 – unter der Grenze von 60 für „wahrscheinlich Automatisierung“ –, sodass kein einzelnes spätes Signal allein blockieren kann.',
	'home.detect.p2.title': 'Nach Kosten geordnet',
	'home.detect.p2.body':
		'Identitäts- und Netzwerkprüfungen laufen bei jeder Anfrage in Mikrosekunden; Verhalten, Fingerprints und Reputation nur, wenn die günstigen Ebenen kein klares Bild ergeben. Der Fast Path des SDK beantwortet die meisten bekannten Bots ohne Netzwerkaufruf.',
	'home.detect.p3.title': 'Überwachen → Durchsetzen',
	'home.detect.p3.body':
		'Jede Website startet im Überwachungsmodus: Der Score wird berechnet, die Entscheidung protokolliert, nichts blockiert. Stellen Sie eine Route auf Durchsetzen, sobald das Protokoll zeigt, was Sie erwarten – im Dashboard, ohne neues Deployment.',

	'home.demo.title': 'Was passiert mit dieser Anfrage?',
	'home.demo.lead':
		'Wählen Sie eine Anfrage und sehen Sie, welche Ebenen anschlagen. Die Gewichte sind die dokumentierten Startgewichte, die Familien stammen aus der echten Betreiber-Tabelle, die Richtlinie ist die ausgelieferte Standardrichtlinie – berechnet in Ihrem Browser, keine Live-Entscheidung.',
	'home.demo.stackLabel': 'Die fünf Erkennungsebenen',
	'home.demo.layer.identity.title': 'Deklarierte Identität',
	'home.demo.layer.identity.body':
		'User-Agent-Token gegen die Betreiber-Tabelle, veröffentlichte IP-Bereiche, bestätigtes Reverse-DNS, Web-Bot-Auth-Signaturen (RFC 9421, Ed25519).',
	'home.demo.layer.network.title': 'Netzwerk',
	'home.demo.layer.network.body':
		'Rechenzentrums-Bereiche, User-Agents von Roh-Tools, fehlende Accept-Language-, Accept- und Referer-Header.',
	'home.demo.layer.behaviour.title': 'Verhalten',
	'home.demo.layer.behaviour.body':
		'Anfragerate je Quelle, Honeypot-Pfade, Verhältnis HTML zu Assets, metronomisches Timing – Zähler in Redis, fail-open.',
	'home.demo.layer.late.title': 'Späte Ebenen',
	'home.demo.layer.late.body':
		'JA4-TLS-Fingerprint, HTTP/2-Fingerprint und die optionale Client-Challenge – nur, wenn die Ebenen 1–3 den Score unter 60 lassen.',
	'home.demo.layer.reputation.title': 'Geteilte Reputation',
	'home.demo.layer.reputation.body':
		'Abklingende Aggregate je Netzpräfix und Fingerprint aus allen zustimmenden Websites – nur, solange der Score noch unsicher ist.',
	'home.demo.state.skippedIdentity':
		'nicht ausgeführt – eine deklarierte Identität hat geantwortet',
	'home.demo.state.skippedScore': 'nicht ausgeführt – Score nach den Ebenen 1–3 bereits {n}',
	'home.demo.state.neutral': 'kein Signal',
	'home.demo.pick': 'Anfrage wählen',
	'home.demo.preset.gptbot': 'GPTBot, verifiziert',
	'home.demo.preset.spoofed': 'GPTBot von einer Hetzner-IP',
	'home.demo.preset.googlebot': 'Googlebot',
	'home.demo.preset.wba': 'ChatGPT-User, signiert',
	'home.demo.preset.requests': 'python-requests',
	'home.demo.preset.headless': 'Headless-Browser',
	'home.demo.preset.reputation': 'Bekannt auffälliges Netz',
	'home.demo.preset.human': 'Ein Mensch mit Safari',
	'home.demo.ua': 'User-Agent',
	'home.demo.ipLabel': 'Quell-IP',
	'home.demo.route': 'Route',
	'home.demo.ip.inside': 'innerhalb der veröffentlichten Bereiche von OpenAI',
	'home.demo.ip.outside': 'außerhalb aller veröffentlichten Bereiche',
	'home.demo.ip.rdns': 'Reverse-DNS bestätigt googlebot.com',
	'home.demo.ip.wba': 'Signature-Agent: chatgpt.com',
	'home.demo.ip.datacenter': 'Rechenzentrums-Bereich',
	'home.demo.ip.residential': 'privater Internetanschluss, alle Header vorhanden',
	'home.demo.sig.verifiedIp':
		'UA-Token passt; IP innerhalb der veröffentlichten Bereiche des Betreibers → verifiziert',
	'home.demo.sig.impersonator':
		'UA behauptet GPTBot; IP außerhalb der veröffentlichten Bereiche von OpenAI → Imitator',
	'home.demo.sig.verifiedRdns':
		'Bestätigtes Reverse-DNS auf googlebot.com → verifizierte Suchmaschine',
	'home.demo.sig.wba':
		'Gültige Web-Bot-Auth-Signatur aus dem Schlüsselverzeichnis von chatgpt.com → verifiziert, unabhängig von der IP',
	'home.demo.sig.rawTool': 'User-Agent eines Roh-Tools',
	'home.demo.sig.datacenter': 'Quell-IP in einem Rechenzentrums-Bereich',
	'home.demo.sig.noLang': 'Kein Accept-Language-Header',
	'home.demo.sig.noReferer': 'Kein Referer-Header',
	'home.demo.sig.rate120': '≥ 120 Anfragen pro Minute von einer Quelle',
	'home.demo.sig.assets': '≥ 10 HTML-Anfragen, keine Assets geladen',
	'home.demo.sig.timing': 'Metronomische Abstände zwischen den Anfragen',
	'home.demo.sig.ja4Rotation': 'Ein JA4-Fingerprint, mehr als 5 User-Agents in 10 Minuten',
	'home.demo.sig.h2Library': 'Browser-User-Agent auf einem Go/curl-HTTP/2-Fingerprint',
	'home.demo.sig.h2Match': 'HTTP/2-Fingerprint passt zum behaupteten Browser',
	'home.demo.sig.rep70': 'Geteilte Reputation des /24 bei 70 oder höher',
	'home.demo.score': 'Automatisierungs-Score',
	'home.demo.band.human': 'Mensch',
	'home.demo.band.unsure': 'unsicher',
	'home.demo.band.likely': 'wahrscheinlich Automatisierung',
	'home.demo.band.confirmed': 'bestätigt',
	'home.demo.family': 'Familie',
	'home.demo.verified': 'verifiziert',
	'home.demo.unverified': 'nicht verifiziert',
	'home.demo.policy': 'Richtlinie',
	'home.demo.ruleLabel': 'KI-Training blockieren',
	'home.demo.modeLabel': 'Modus',
	'home.demo.would': 'würde {action} – protokolliert, Anfrage durchgelassen',
	'home.demo.reason.search':
		'Verifizierte Suchmaschinen werden standardmäßig zugelassen, egal was die anderen Regeln sagen.',
	'home.demo.reason.rule': 'Routenregel /blog/*: KI-Trainings-Crawler blockieren.',
	'home.demo.reason.default': 'Standardrichtlinie für diese Gruppe: zulassen.',
	'home.demo.reason.unverified':
		'Standardrichtlinie für nicht verifizierte Automatisierung: drosseln (HTTP 429 mit Retry-After).',
	'home.demo.reason.spoofed':
		'Eine imitierte Familie erbt nie die Freigabe des echten Betreibers: blockiert.',
	'home.demo.reason.human':
		'Score im Bereich „Mensch“: zugelassen, nichts protokolliert außer dem gesampelten Ereignis.',
	'home.demo.note':
		'Illustration mit den dokumentierten Startgewichten und der Standardrichtlinie – keine Live-Entscheidung.',
	'home.demo.docs': 'So funktioniert die Erkennung',
	'home.v.allow': 'zulassen',
	'home.v.limit': 'drosseln',
	'home.v.block': 'blockieren',

	'home.stream.time': 'Zeit',
	'home.stream.family': 'Familie',
	'home.stream.route': 'Route',
	'home.stream.layer': 'Ebene',
	'home.stream.score': 'Score',
	'home.stream.layer.fastpath': 'Fast Path',
	'home.stream.layer.identity': 'Identität',
	'home.stream.layer.network': 'Netzwerk',
	'home.stream.layer.behaviour': 'Verhalten',
	'home.stream.layer.ja4': 'JA4 · HTTP/2',
	'home.stream.layer.reputation': 'Reputation',

	'home.whoShowsUp': 'Wer vorbeikommt',
	'home.legend': 'Farben nach Zweck des Crawlers',
	'home.legendTraining': 'Training',
	'home.legendSearch': 'Suche',
	'home.legendAgent': 'Agent',
	'home.botStats': '{families} Familien · {search} verifizierte Suchmaschinen · {raw} Roh-Tools',
	'home.browse': 'Zum Verzeichnis',
	'home.tableNote':
		'Die Betreiber-Tabelle ist versioniert, wird täglich aktualisiert und ist Open Source.',

	'home.tour.title': 'Das Dashboard, Bildschirm für Bildschirm',
	'home.tour.lead':
		'Echte Bildschirme der Demo-Website aus dem Simulationslabor: Der Traffic ist simuliert, die Bildschirme sind das Produkt.',
	'home.tour.tabs': 'Dashboard-Bildschirme',
	'home.tour.open': 'Im Dashboard öffnen',
	'home.tour.caption': 'Demo-Website · simulierter Traffic · Hell und Dunkel folgen Ihrem Design',
	'home.tour.overview.title': 'Übersicht',
	'home.tour.overview.body':
		'Die Antwort in zehn Sekunden: Anfragen, automatisierter Anteil, blockierte und nicht verifizierte Automatisierung mit der Veränderung zum Vorzeitraum; Klassifizierung im Zeitverlauf; die Top-Familien mit Trend, verifiziertem Anteil und der aktiven Aktion.',
	'home.tour.overview.alt':
		'Übersichts-Bildschirm mit vier Kennzahlkacheln, einem gestapelten Balkendiagramm der Traffic-Klassen über 24 Stunden, einer Tabelle der Top-Familien und einem Liniendiagramm der Verifizierung.',
	'home.tour.traffic.title': 'Traffic',
	'home.tour.traffic.body':
		'Jede gesampelte Anfrage, filterbar nach Familie, Klasse, Aktion, Route, Land und Markierung, mit gespeicherten Ansichten. Das Detailfenster zeigt die ausgelöste Richtlinie und jedes Signal: User-Agent, Verifizierung, TLS-Fingerprint, Score, Entscheidungslatenz.',
	'home.tour.traffic.alt':
		'Traffic-Bildschirm mit einer filterbaren Anfragentabelle und einem geöffneten Detailfenster, das die ausgelöste Richtlinie und die Signale einer GPTBot-Anfrage auflistet.',
	'home.tour.policies.title': 'Richtlinien',
	'home.tour.policies.body':
		'Standardrichtlinie als eine Matrix Familiengruppe × Aktion – zulassen, drosseln, Cache, Tarpit, blockieren, berechnen. Routenregeln mit eigenem Modus, eine Zulassungsliste und eine Klartext-Vorschau der Änderungen, bevor etwas veröffentlicht wird. Der Überwachungsmodus ist gestrichelt: Nichts wird blockiert, bis Sie es sagen.',
	'home.tour.policies.alt':
		'Richtlinien-Bildschirm mit der Matrix der Standardrichtlinie aus sechs Familiengruppen und sechs Aktionen im Überwachungsmodus sowie dem Preisfeld für Pay-per-Crawl.',
	'home.tour.bots.title': 'Bots',
	'home.tour.bots.body':
		'Eine Zeile je Betreiber-Familie: Zweck, Verifizierung, Anfragen, Trend und die Aktion für diese Familie. Über der Tabelle Empfehlungen aus zustimmenden ähnlichen Websites – was die meisten anders machen – mit Übernahme per Klick.',
	'home.tour.bots.alt':
		'Bots-Bildschirm mit einem Empfehlungsfeld und einer Tabelle der Familien GPTBot, ClaudeBot, PerplexityBot, Googlebot und Bytespider mit Verifizierungs-Badges und Aktionsauswahl.',
	'home.tour.visibility.title': 'KI-Sichtbarkeit',
	'home.tour.visibility.body':
		'Welche KI-Suchmaschinen und Assistenten die Website lesen, welche Routen sie indexieren und wie aktuell ihre Kopie ist. Ein Hinweis „blockiert, aber wertvoll“ nennt Crawler, die Ihre Richtlinie zurückhält, obwohl sie Sie zitieren würden – neben den Besuchen, die KI-Assistenten vermitteln.',
	'home.tour.visibility.alt':
		'Bildschirm KI-Sichtbarkeit mit Kacheln für KI-Suchanfragen, gesehene Crawler, indexierte Routen und Besuche von KI-Assistenten, einem Hinweis „blockiert, aber wertvoll“ und einem Liniendiagramm.',
	'home.tour.benchmarks.title': 'Benchmarks',
	'home.tour.benchmarks.body':
		'Ihre Anteile an automatisiertem, verifiziertem, nicht verifiziertem und blockiertem Traffic gegen Median und p25–p75-Band ähnlicher zustimmender Websites – nie weniger als 5 Websites aus 3 Organisationen, Ihre eigenen ausgenommen. Darunter: woher der Traffic kommt, welche Netze, welche TLS-Fingerprints.',
	'home.tour.benchmarks.alt':
		'Benchmark-Feld, das fünf Anteile mit dem Median zustimmender Websites vergleicht, über Tabellen zu Ländern, Netzen und JA4-Fingerprints.',
	'home.tour.monetize.title': 'Pay-per-Crawl',
	'home.tour.monetize.body':
		'Beta. Verifizierte KI-Crawler auf einer Berechnen-Regel erhalten HTTP 402 mit Ihrem crawler-price, bis sie einen passenden crawler-max-price senden. Ein Ledger je Familie zeigt berechnete, abgelehnte und „würde berechnen“-Zähler. Die Abrechnung ist nicht live: Nichts wird in Rechnung gestellt, nichts abgerechnet.',
	'home.tour.monetize.alt':
		'Pay-per-Crawl-Bildschirm mit Beta-Hinweis, Kacheln für den voraussichtlichen Betrag, berechnete und abgelehnte Anfragen, einer Erklärung in drei Schritten, den Preisregeln und einem Ledger je Crawler-Familie.',
	'home.tour.portfolio.title': 'Portfolio',
	'home.tour.portfolio.body':
		'Jede Website Ihrer Organisationen auf einem Bildschirm: Modus, Anfragen, automatisierter, blockierter und verifizierter Anteil mit Veränderung, Trend, Top-Familie und die Alarme der letzten 24 Stunden. Ein Klick auf eine Zeile öffnet die Website; ein White-Label-Kundenbericht lässt sich exportieren.',
	'home.tour.portfolio.alt':
		'Portfolio-Bildschirm mit sechs Summen und einer Tabelle von vier Websites mit Modus, Anfragen, automatisiertem und blockiertem Anteil, Trend, Top-Familie und Alarmen.',

	'home.int.title': 'Eine Zeile in Ihrem Stack',
	'home.int.lead':
		'Dieselben sechs Verhaltensweisen in jedem SDK – extract, fast-path, decide, enforce, report, refresh-license –, sodass die Installation überall eine einzige Middleware-Zeile ist.',
	'home.int.tabs': 'SDKs und Werkzeuge',
	'home.int.docs': 'Zur Dokumentation',
	'home.int.next.note':
		'@fencepost/node enthält die Next.js-Middleware und ein createFencepost() für jeden Node-Server. Standardmäßig Überwachen; der Routen-Modus aus dem Dashboard gewinnt.',
	'home.int.worker.note':
		'Für Websites ohne änderbaren Code-Pfad: eine Worker-Vorlage, die dieselbe Entscheidungs-API aufruft und an Ihren Origin weiterleitet. Der Schlüssel bleibt ein wrangler-Secret, außerhalb der Konfiguration.',
	'home.int.python.note':
		'Ein add_middleware für FastAPI, Starlette und Django ASGI. Routenmuster, Modus und on_error als Schlüsselwort-Argumente.',
	'home.int.go.note':
		'Middleware für net/http aus der Standardbibliothek. fp.Decide löst nie eine Panic aus und wartet höchstens 25 ms auf die API.',
	'home.int.ruby.note':
		'Rack-Middleware für Rails, Sinatra und Hanami – eine use-Zeile in der config.ru.',
	'home.int.php.note':
		'PSR-15-Middleware für Slim; eine Laravel-Middleware-Klasse und ein Symfony-Listener stehen in der Dokumentation.',
	'home.int.cli.note':
		'Bevor Sie etwas installieren: Der kostenlose Log-Analyzer liest nginx-, Apache-, Caddy- und Vercel-Logs offline und zeigt, wer Sie gecrawlt hat – mit Hinweis auf Imitatoren.',
	'home.int.mcp.note':
		'Fragen Sie Ihren Traffic ab und ändern Sie Richtlinien aus Claude Desktop oder Claude Code. Jede Änderung zeigt eine Vorschau und fragt zuerst – oder Sie betreiben den Server nur lesend.',
	'home.int.f1.title': 'Sechs Verhaltensweisen, jedes SDK',
	'home.int.f1.body':
		'Extract, fast-path, decide, enforce, report, refresh-license – damit Dokumentation und Installations-Bildschirm einheitlich bleiben und eine Entscheidung überall dasselbe bedeutet.',
	'home.int.f2.title': 'Fail-open im Anfragepfad',
	'home.int.f2.body':
		'Kein SDK wirft je einen Fehler: 25 ms Frist, dann zulassen (oder zulassen und markieren). Das Reporting ist fire-and-forget; zwischengespeicherte Tabellen filtern bekannte Bots bis zu 24 h ohne die API.',
	'home.int.f3.title': 'Notausschalter',
	'home.int.f3.body':
		'FENCEPOST_MODE=off nimmt das SDK vollständig aus dem Pfad. Überwachen setzt nie durch; Durchsetzen folgt dem Routen-Modus aus dem Dashboard.',

	'home.beyond.title': 'Mehr als Blockieren',
	'home.beyond.lead':
		'Kontrolle zuerst. Sobald Sie Ihren Traffic klar sehen, beantworten dieselben Daten Fragen, die Blockieren allein nie beantworten könnte.',
	'home.beta': 'Beta',
	'home.beyond.analytics.title': 'Bot-freie Analytics',
	'home.beyond.analytics.body':
		'Der Bildschirm Analytics-Check exportiert rein menschlichen Traffic als CSV oder JSON zum Abgleich mit GA4 oder Plausible, und die SDKs können jede Anfrage mit ihrer Traffic-Klasse markieren, damit Ihre eigenen Analytics filtern können.',
	'home.beyond.analytics.link': 'Analytics-Check',
	'home.beyond.visibility.title': 'KI-Sichtbarkeit',
	'home.beyond.visibility.body':
		'Welche KI-Suchmaschinen und Assistenten die Website lesen, was sie lesen, wie aktuell ihre Kopie ist, welche wertvollen Crawler Ihre Richtlinie zurückhält – und die Besuche, die KI-Assistenten zurückvermitteln.',
	'home.beyond.visibility.link': 'KI-Sichtbarkeit',
	'home.beyond.llms.title': 'robots.txt und llms.txt',
	'home.beyond.llms.body':
		'Beide werden aus der aktiven Richtlinie erzeugt, sodass höfliche Crawler und KI-Assistenten dieselbe Antwort bekommen, die Ihre Middleware durchsetzt. Die llms.txt behält Ihre eigenen Links und Ihre Zusammenfassung; ihr Abschnitt „Allowed for AI“ wird aus der Richtlinie neu aufgebaut.',
	'home.beyond.llms.link': 'Doku zu Richtlinien',
	'home.beyond.ppc.title': 'Pay-per-Crawl',
	'home.beyond.ppc.body':
		'Verifizierte KI-Crawler auf einer Berechnen-Regel erhalten HTTP 402 mit einem crawler-price-Header, bis sie einen passenden crawler-max-price senden (die Header-Konvention von Cloudflare). Ein Ledger zeigt, was berechnet würde. Beta: Die Abrechnung ist nicht live, noch ist nichts abgerechnet.',
	'home.beyond.ppc.link': 'Pay-per-Crawl',
	'home.beyond.report.title': 'Öffentlicher Bot-Bericht',
	'home.beyond.report.body':
		'Ein optionaler, anonymisierter Bericht darüber, wer Ihre Website crawlt, unter /r/<token>, mit Link-Vorschau beim Teilen. Nur Anteile – keine Routen, IPs oder exakten Zahlen – und sofort widerrufbar.',
	'home.beyond.report.link': 'Was veröffentlicht wird',
	'home.beyond.agency.title': 'Portfolio und White-Label',
	'home.beyond.agency.body':
		'Jede Kunden-Website auf einem Bildschirm mit Modus, Anteilen, Trend und Alarmen, dazu druckbare Kundenberichte unter Ihrem Anzeigenamen, Logo und Ihrer Akzentfarbe.',
	'home.beyond.agency.link': 'Portfolio',

	'home.trust.title': 'Vertrauen & Compliance',
	'home.trust.lead':
		'Aus Wien entwickelt für Teams, die einen DSGVO-sauberen Anbieter brauchen. Jede Aussage hier benennt, was der Code heute tut; was noch fehlt, steht auf der Trust-Seite.',
	'home.trust.region.title': 'EU-Datenregion als Standard',
	'home.trust.region.body':
		'Jede Website ist eu oder us (Opt-in). Die Lizenz nennt die Region; Ereignisse werden nur in den Speicher dieser Region geschrieben und nur daraus gelesen. Die Region ist fixiert, sobald Daten vorliegen.',
	'home.trust.stored.title': 'Was gespeichert wird',
	'home.trust.stored.body':
		'Nur Metadaten: das /24- oder /48-Präfix, nie die IP; ein 64-Bit-Hash des User-Agents; der Pfad ohne Query; keine Inhalte, keine Cookies, keine Auth-Header.',
	'home.trust.retention.title': '30 Tage Aufbewahrung',
	'home.trust.retention.body':
		'Rohereignisse verfallen nach 30 Tagen; stündliche Zusammenfassungen bleiben 13 Monate; Einträge der geteilten Reputation verfallen nach 6 Stunden.',
	'home.trust.docs.title': 'AVV und SOC-2-lite-Dokumente',
	'home.trust.docs.body':
		'Eine AVV-Vorlage nach Art. 28 DSGVO und Sicherheitsdokumente entlang der SOC-2-Kriterien, auf Anfrage erhältlich. Keine Zertifizierung: Die Dokumente sagen, was existiert und was nicht.',
	'home.trust.signin.title': 'Anmeldung',
	'home.trust.signin.body':
		'Einmaliger Anmeldelink (15 Minuten) oder GitHub, optionaler zweiter Faktor per TOTP, serverseitige Sitzungen, die Sie überall beenden können.',
	'home.trust.hardening.title': 'Sitzungs-Härtung',
	'home.trust.hardening.body':
		'CSRF-Token bei jeder cookie-authentifizierten Änderung, HttpOnly/SameSite/Secure-Cookies, Ratenbegrenzung für Anmeldung und API, ablaufende Management-Tokens, ein Audit-Log.',
	'home.trust.failopen.title': 'Fail-open-Verfügbarkeit',
	'home.trust.failopen.body':
		'Ein Ausfall von Fencepost legt Ihre Website nie lahm: 25 ms Frist, dann zulassen. Zwischengespeicherte Tabellen filtern bekannte Bots bis zu 24 h weiter.',
	'home.trust.company.title': 'Betrieben aus Österreich',
	'home.trust.company.body':
		'{company}, ein österreichisches Unternehmen unter der DSGVO. Impressum, AGB und Datenschutzerklärung auf Deutsch und Englisch.',
	'home.trust.linksLabel': 'Trust- und Rechtsseiten',
	'home.trust.linkTrust': 'Vertrauen & Sicherheit',
	'home.trust.linkPrivacy': 'Datenschutz & Daten',
	'home.trust.linkPolicy': 'Datenschutzerklärung',

	'home.who.title': 'Für wen es gedacht ist',
	'home.who.lead':
		'Teams mit einem bis zehn Entwicklern, einer Website oder API, die ihnen wichtig ist, und ohne Lust auf einen Enterprise-Vertrag.',
	'home.who.metricLabel': 'Was das Dashboard zeigt',
	'home.who.publishers.title': 'Verlage und Medien',
	'home.who.publishers.body':
		'KI-Trainings-Crawler auf /articles/* blockieren, während Such- und KI-Antwortmaschinen weiter indexieren; Scraper drosseln, die sich nie zu erkennen geben; verifizierte Crawler bepreisen, sobald Pay-per-Crawl die Beta verlässt.',
	'home.who.publishers.metric': 'Blockierter Anteil · Besuche über KI-Assistenten · Top-Familien',
	'home.who.docs.title': 'Doku-Websites und SaaS',
	'home.who.docs.body':
		'Die Doku für KI-Assistenten lesbar halten, die Nutzer zurückschicken, nicht verifizierte Automatisierung auf /api/* und /pricing abfangen und sehen, welche Assistenten tatsächlich Registrierungen vermitteln.',
	'home.who.docs.metric': 'KI-Sichtbarkeit: indexierte Routen · Besuche von KI-Assistenten',
	'home.who.shop.title': 'E-Commerce',
	'home.who.shop.body':
		'Katalog-Scraper nach Verhalten und Fingerprint drosseln, Googlebot unangetastet lassen und bot-freien Traffic exportieren, damit Conversion-Raten nicht länger verwässert werden.',
	'home.who.shop.metric':
		'Automatisierter Anteil auf /products/* · Analytics-Check: menschlicher Anteil',
	'home.who.agencies.title': 'Agenturen',
	'home.who.agencies.body':
		'Ein Portfolio über alle Kunden-Websites, Modus und Alarme auf einen Blick, White-Label-Kundenberichte mit Ihrem Namen und Logo und ein öffentlicher Berichtslink für den Pitch.',
	'home.who.agencies.metric':
		'Portfolio: Websites im Überwachungsmodus · Alarme 24 h · Kundenbericht',

	'home.cmp.title': 'Der Vergleich',
	'home.cmp.lead':
		'Allgemeine Kategorien, keine Anbieternamen, keine erfundenen Zahlen. Wo ein anderer Ansatz stärker ist, sagt die Tabelle das.',
	'home.cmp.capability': 'Fähigkeit',
	'home.cmp.col.robots': 'Nur robots.txt',
	'home.cmp.col.cdn': 'CDN-Bot-Management',
	'home.cmp.col.toll': 'Pay-per-Crawl-Mautstelle',
	'home.cmp.col.fp': 'Fencepost',
	'home.cmp.row.see.label': 'Sieht jeden Crawler mit Namen',
	'home.cmp.row.see.robots': 'Nein – eine Textdatei sieht nichts',
	'home.cmp.row.see.cdn': 'Ja, für Traffic, der über das CDN läuft',
	'home.cmp.row.see.toll': 'Nur die Crawler, die durch das Tor kommen',
	'home.cmp.row.see.fp':
		'Ja – jede Anfrage, in Ihrer Middleware, verifiziert, wo der Betreiber es ermöglicht',
	'home.cmp.row.enforce.label': 'Setzt durch, statt nur zu bitten',
	'home.cmp.row.enforce.robots': 'Nein – robots.txt ist eine Bitte, die höfliche Crawler befolgen',
	'home.cmp.row.enforce.cdn': 'Ja',
	'home.cmp.row.enforce.toll': 'Ja, am Tor',
	'home.cmp.row.enforce.fp': 'Ja – zulassen, drosseln, Cache, Tarpit, blockieren, berechnen',
	'home.cmp.row.dns.label': 'Funktioniert ohne DNS- oder CDN-Änderung',
	'home.cmp.row.dns.robots': 'Ja',
	'home.cmp.row.dns.cdn': 'Nein – Ihr Traffic muss über den Anbieter laufen',
	'home.cmp.row.dns.toll': 'Meist ein Proxy oder eine CDN-Integration',
	'home.cmp.row.dns.fp': 'Ja – ein Paket, nur Metadaten',
	'home.cmp.row.route.label': 'Richtlinie je Route, ohne neues Deployment geändert',
	'home.cmp.row.route.robots': 'Pfadregeln, freiwillig',
	'home.cmp.row.route.cdn': 'Regeln in der Konsole des Anbieters',
	'home.cmp.row.route.toll': 'Typischerweise je Inhaltsgruppe',
	'home.cmp.row.route.fp':
		'Regeln im Code, Aktionen im Dashboard innerhalb von etwa zwei Minuten umgestellt',
	'home.cmp.row.monitor.label': 'Erst überwachen, dann durchsetzen',
	'home.cmp.row.monitor.robots': 'Entfällt',
	'home.cmp.row.monitor.cdn': 'Oft ein reiner Protokollmodus',
	'home.cmp.row.monitor.toll': 'Selten',
	'home.cmp.row.monitor.fp':
		'Standard für die ersten 7 Tage; jede Regel zeigt, was sie getan hätte',
	'home.cmp.row.search.label': 'Verifizierte Suchmaschinen geschützt',
	'home.cmp.row.search.robots': 'Wenn Sie die Liste pflegen',
	'home.cmp.row.search.cdn': 'Ja',
	'home.cmp.row.search.toll': 'Je nach Produkt',
	'home.cmp.row.search.fp':
		'Standardmäßig immer zugelassen, verifiziert per Reverse-DNS und veröffentlichten Bereichen',
	'home.cmp.row.failopen.label': 'Wenn der Anbieter ausfällt',
	'home.cmp.row.failopen.robots': 'Nichts ändert sich',
	'home.cmp.row.failopen.cdn': 'Ihre Website hängt hinter dem Anbieter',
	'home.cmp.row.failopen.toll': 'Je nach Integration',
	'home.cmp.row.failopen.fp': 'Fail-open: 25 ms Timeout, dann wird die Anfrage durchgelassen',
	'home.cmp.row.region.label': 'EU-Datenregion',
	'home.cmp.row.region.robots': 'Entfällt',
	'home.cmp.row.region.cdn': 'Je nach Tarif und Anbieter',
	'home.cmp.row.region.toll': 'Unterschiedlich',
	'home.cmp.row.region.fp':
		'EU als Standard, US per Opt-in, durchgesetzt bei jedem Schreib- und Lesezugriff',
	'home.cmp.row.ppc.label': 'Pay-per-Crawl',
	'home.cmp.row.ppc.robots': 'Nein',
	'home.cmp.row.ppc.cdn': 'Manche bieten es an, im eigenen Netz',
	'home.cmp.row.ppc.toll': 'Das Kernprodukt',
	'home.cmp.row.ppc.fp': 'Beta: HTTP 402 mit crawler-price; noch keine Abrechnung',
	'home.cmp.row.depth.label': 'Erkennungstiefe',
	'home.cmp.row.depth.robots': 'Keine',
	'home.cmp.row.depth.cdn': 'Tief – jahrelange Fingerprint-Daten aus dem gesamten Netz',
	'home.cmp.row.depth.toll': 'Identität der Crawler, die zahlen',
	'home.cmp.row.depth.fp':
		'Fünf Ebenen mit veröffentlichten Startgewichten und geteilter Reputation; verteuert das Scrapen, ist keine Mauer',
	'home.cmp.row.price.label': 'Wie Sie kaufen',
	'home.cmp.row.price.robots': 'Kostenlos',
	'home.cmp.row.price.cdn': 'Im CDN-Tarif enthalten oder per Enterprise-Vertrag',
	'home.cmp.row.price.toll': 'Umsatzbeteiligung oder Vertrag',
	'home.cmp.row.price.fp':
		'Kostenloser Tarif, kostenpflichtig ab 19 € im Monat, Kreditkarte, kein Verkaufsgespräch',
	'home.cmp.note':
		'Ein entschlossener Scraper mit Residential Proxies und echtem Browser kommt an jedem dieser Ansätze vorbei. Fencepost erkennt die große Mehrheit, die sich nie so viel Mühe macht, und protokolliert genau, wer was getan hat.',

	'home.pricing': 'Preise',
	'home.pricingLead':
		'Sie zahlen für Entscheidungen – eine klassifizierte Anfrage ist eine Entscheidung. Jeder Tarif enthält die vollständige Betreiber-Tabelle und die Fail-open-Middleware.',
	'home.mostTeams': 'Am beliebtesten',
	'home.tag.Free': 'Für Nebenprojekte',
	'home.tag.Starter': 'Für Solo-Gründer',
	'home.tag.Growth': 'Für wachsende SaaS-Teams',
	'home.tag.Scale': 'Für größere KMU und Agenturen',
	'home.seeDetails': 'Details ansehen',
	'home.fullPricing': 'Alle Preise & Vergleich',

	'home.questions': 'Fragen',
	'home.faq.googleQ': 'Blockiert das Google?',
	'home.faq.googleA':
		'Nein. Googlebot, Bingbot, Applebot und die anderen verifizierten Suchmaschinen werden per Reverse-DNS und veröffentlichten Bereichen geprüft und auf jeder Route standardmäßig zugelassen, egal was die anderen Regeln sagen. Ein „Googlebot“ aus einem Rechenzentrum, der die Verifizierung nicht besteht, ist eine andere Familie – und die wird blockiert.',
	'home.faq.storedQ': 'Wo werden meine Daten gespeichert, und was genau?',
	'home.faq.storedA':
		'In der Datenregion der Website – EU als Standard, US nur per Opt-in –, durchgesetzt bei jedem Schreib- und Lesezugriff. Gespeichert je Anfrage: das /24- oder /48-Präfix, ein Hash des User-Agents, Pfad, Methode und die Entscheidung. Nie Inhalte, nie Cookies, nie Roh-IPs. Rohereignisse verfallen nach 30 Tagen.',
	'home.faq.tryQ': 'Kann ich es ausprobieren, ohne etwas zu blockieren?',
	'home.faq.tryA':
		'Ja – das ist der Standard. Jede Website verbringt ihre ersten 7 Tage im Überwachungsmodus: Jede Entscheidung wird als „hätte“ protokolliert, nichts wird durchgesetzt, und der kostenlose Tarif braucht keine Kreditkarte. Schon vor der Installation liest der Log-Analyzer ein vorhandenes Access-Log offline.',
	'home.faq.ppcQ': 'Wie funktioniert Pay-per-Crawl?',
	'home.faq.ppcA':
		'Verifizierte KI-Crawler auf einer Route mit Berechnen-Regel erhalten HTTP 402 und einen crawler-price-Header; ein Crawler, der mit passendem crawler-max-price erneut anfragt, bekommt die Seite und landet im Ledger. Es ist eine Beta: Die Header-Konvention stammt von Cloudflare, einen IETF-Standard gibt es noch nicht, und die Abrechnung ist nicht live – nichts wird in Rechnung gestellt oder bezahlt.',
	'home.honestQ': 'Hält das jeden Scraper auf?',
	'home.honestA':
		'Nein. Ein entschlossener Scraper mit Residential Proxies und echtem Browser kommt weiterhin durch. Fencepost erkennt die große Mehrheit, die sich nie so viel Mühe macht, lässt den Rest echte Zeit und Aufwand kosten und protokolliert genau, wer was getan hat – und genau das brauchen Sie, um zu handeln.',
	'home.allQuestions': 'Alle Fragen',
	'home.ctaTitle': 'Sehen Sie noch heute, wer Sie crawlt.',
	'home.ctaBody':
		'Im Überwachungsmodus installiert, solange der Kaffee durchläuft. Das Dashboard füllt sich innerhalb von Minuten, und nichts wird blockiert, bis Sie es entscheiden.',
	'home.readDocs': 'Zur Dokumentation',

	'pricing.title': 'Preise – Fencepost',
	'pricing.description':
		'Fencepost-Preise: kostenloses Überwachen und Blockieren bekannter Crawler, kostenpflichtige Tarife ab 19 €/Monat. Mehrverbrauch nach Nutzung mit selbst gesetztem Ausgabenlimit, 14 Tage Growth zum Testen, ohne Kreditkarte.',
	'pricing.h1': 'Preise',
	'pricing.sub':
		'Sie zahlen für Entscheidungen – eine klassifizierte Anfrage ist eine Entscheidung. Jeder Tarif enthält die vollständige Betreiber-Tabelle und die Fail-open-Middleware.',
	'pricing.plans': 'Tarife',
	'pricing.compare': 'Funktionsvergleich',
	'pricing.everything': 'Alles im Überblick, je Tarif',
	'pricing.feature': 'Funktion',
	'pricing.yes': 'enthalten',
	'pricing.no': 'nicht enthalten',
	'pricing.cta':
		'Starten Sie im Überwachungsmodus im kostenlosen Tarif – sehen Sie Ihren eigenen Traffic, bevor Sie irgendetwas entscheiden.'
};
