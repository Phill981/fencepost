import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { NAV, PAGES, buildNav, getPage, prevNext, sectionId } from './content';
import { parseInline, safeHref, slugify } from './inline';
import { codeUnder, sectionLines, splitRow, tableUnder } from './markdown';
import { WEBHOOK_PAYLOAD } from './pages/alert-webhooks';
import { CLI_INSTALL, CLI_OPTIONS, CLI_USAGE } from './pages/cli';
import {
	WORKER_BEHAVIOUR,
	WORKER_MODE,
	WORKER_PAYCRAWL,
	WRANGLER_SECRET,
	WRANGLER_TOML
} from './pages/cloudflare-worker';
import { PY_ENFORCE, PY_EVENTS, PY_MODE, PY_PAYCRAWL, PY_QUICKSTART } from './pages/fastapi';
import {
	GO_CONFIG,
	GO_DECIDE,
	GO_DECISION,
	GO_EVENTS,
	GO_EXAMPLE,
	GO_INSTALL,
	GO_PAYCRAWL,
	GO_ROUTES,
	GO_USAGE
} from './pages/go';
import { MCP_CLAUDE_CODE, MCP_CONFIG, MCP_DESKTOP, MCP_INSTALL, MCP_TOOLS } from './pages/mcp';
import {
	NEXT_INSTALL,
	NEXT_MIDDLEWARE,
	NODE_CONFIG,
	NODE_CORE,
	NODE_DECISION,
	NODE_EVENTS,
	NODE_PAYCRAWL,
	ROUTE_PATTERNS
} from './pages/nextjs';
import { DECIDE_ROUND_TRIP } from './pages/connectivity';
import { CHALLENGE_JSON } from './pages/policies';
import {
	PHP_CONFIG,
	PHP_DECIDE,
	PHP_DECISION,
	PHP_EVENTS,
	PHP_EXAMPLE,
	PHP_INSTALL,
	PHP_LARAVEL,
	PHP_LIFECYCLE,
	PHP_PAYCRAWL,
	PHP_PLAIN,
	PHP_SLIM,
	PHP_SYMFONY
} from './pages/php';
import {
	RB_CONFIG,
	RB_DECIDE,
	RB_DECISION,
	RB_EVENTS,
	RB_EXAMPLE,
	RB_HANAMI,
	RB_INSTALL,
	RB_PAYCRAWL,
	RB_RACK,
	RB_RAILS,
	RB_SINATRA
} from './pages/ruby';
import { buildIndex, hitHref, searchDocs } from './search';
import type { DocPage } from './types';

const repo = (p: string) => readFileSync(new URL(`../../../../../${p}`, import.meta.url), 'utf8');

describe('docs content module', () => {
	it('every page in the nav exists in the content module, and vice versa', () => {
		const navSlugs = NAV.flatMap((g) => g.items.map((i) => i.slug));
		for (const slug of navSlugs) expect(getPage(slug), slug).toBeDefined();
		expect(new Set(navSlugs)).toEqual(new Set(PAGES.map((p) => p.slug)));
		expect(navSlugs).toHaveLength(16);
	});

	it('slugs and section anchors are unique and url-safe', () => {
		expect(new Set(PAGES.map((p) => p.slug)).size).toBe(PAGES.length);
		for (const p of PAGES) {
			expect(p.slug).toMatch(/^[a-z0-9-]+$/);
			const ids = p.sections.map(sectionId);
			expect(new Set(ids).size, p.slug).toBe(ids.length);
			for (const id of ids) expect(id).toMatch(/^[a-z0-9-]+$/);
			expect(p.sections.length).toBeGreaterThan(0);
		}
	});

	it('internal /docs links point at existing pages and anchors', () => {
		const texts: string[] = [];
		for (const p of PAGES) {
			texts.push(p.lead);
			for (const s of p.sections)
				for (const b of s.blocks) {
					if (b.type === 'p' || b.type === 'note') texts.push(b.text);
					if (b.type === 'list') texts.push(...b.items);
					if (b.type === 'table') texts.push(...b.rows.flat());
				}
		}
		const links = texts.flatMap((t) =>
			parseInline(t).flatMap((s) => (s.kind === 'link' ? [s.href] : []))
		);
		expect(links.length).toBeGreaterThan(5);
		for (const href of links.filter((h) => h.startsWith('/docs/'))) {
			const [path, anchor] = href.slice('/docs/'.length).split('#');
			const page = getPage(path);
			expect(page, href).toBeDefined();
			if (anchor) expect(page!.sections.map(sectionId), href).toContain(anchor);
		}
	});

	it('groups the sidebar by page group in first-seen order', () => {
		expect(NAV.map((g) => g.label)).toEqual([
			'Start here',
			'Install',
			'Concepts',
			'Reference',
			'Tools'
		]);
		const fake = [
			{ slug: 'a', title: 'A', group: 'X' },
			{ slug: 'b', title: 'B', group: 'Y' },
			{ slug: 'c', title: 'C', group: 'X' }
		] as DocPage[];
		expect(buildNav(fake)).toEqual([
			{
				label: 'X',
				items: [
					{ slug: 'a', title: 'A' },
					{ slug: 'c', title: 'C' }
				]
			},
			{ label: 'Y', items: [{ slug: 'b', title: 'B' }] }
		]);
	});
});

describe('prevNext', () => {
	it('follows the reading order with nulls at both ends', () => {
		const first = PAGES[0].slug;
		const last = PAGES[PAGES.length - 1].slug;
		expect(prevNext(first).prev).toBeNull();
		expect(prevNext(first).next?.slug).toBe(PAGES[1].slug);
		expect(prevNext(last).next).toBeNull();
		expect(prevNext(last).prev?.slug).toBe(PAGES[PAGES.length - 2].slug);
		expect(prevNext('nextjs')).toEqual({
			prev: { slug: 'getting-started', title: 'Getting started' },
			next: { slug: 'fastapi', title: 'FastAPI / ASGI' }
		});
	});

	it('walking next from the first page visits every page once', () => {
		const seen: string[] = [];
		let cur: string | undefined = PAGES[0].slug;
		while (cur) {
			seen.push(cur);
			cur = prevNext(cur).next?.slug;
		}
		expect(seen).toEqual(PAGES.map((p) => p.slug));
	});

	it('returns nulls for an unknown slug', () => {
		expect(prevNext('nope')).toEqual({ prev: null, next: null });
	});
});

describe('searchDocs', () => {
	const index = buildIndex(PAGES);

	it('returns nothing for an empty or whitespace query', () => {
		expect(searchDocs(index, '')).toEqual([]);
		expect(searchDocs(index, '   ')).toEqual([]);
	});

	it('finds pages by title', () => {
		const hits = searchDocs(index, 'cloudflare');
		expect(hits[0].slug).toBe('cloudflare-worker');
		expect(hits[0].heading).toBeUndefined();
		expect(hitHref(hits[0])).toBe('/docs/cloudflare-worker');
	});

	it('finds section headings with their anchors', () => {
		const hits = searchDocs(index, 'web bot auth');
		expect(hits[0]).toMatchObject({ slug: 'detection', heading: 'Web Bot Auth' });
		expect(hitHref(hits[0])).toBe('/docs/detection#web-bot-auth');
	});

	it('ranks a page title above section headings that match equally', () => {
		const hits = searchDocs(index, 'policies');
		expect(hits[0].slug).toBe('policies');
		expect(hits[0].heading).toBeUndefined();
		expect(hits.some((h) => h.slug === 'management-api' && h.heading)).toBe(true);
	});

	it('ranks exact and prefix matches above substring matches', () => {
		const hits = searchDocs(index, 'fail');
		expect(hits.length).toBeGreaterThan(1);
		for (const h of hits) expect(h.heading?.toLowerCase().startsWith('fail')).toBe(true);
		const exact = searchDocs(index, 'install');
		expect(exact[0].heading).toBe('Install');
	});

	it('requires every term and is case-insensitive', () => {
		expect(searchDocs(index, 'CLIENT challenge').map((h) => h.anchor)).toContain(
			'client-challenge'
		);
		expect(searchDocs(index, 'challenge zebra')).toEqual([]);
	});

	it('respects the limit', () => {
		expect(searchDocs(index, 'e', 3)).toHaveLength(3);
	});
});

describe('inline + markdown helpers', () => {
	it('parses code, bold and links', () => {
		expect(parseInline('a `x|y` **b** [c](/d) e')).toEqual([
			{ kind: 'text', text: 'a ' },
			{ kind: 'code', text: 'x|y' },
			{ kind: 'text', text: ' ' },
			{ kind: 'bold', text: 'b' },
			{ kind: 'text', text: ' ' },
			{ kind: 'link', text: 'c', href: '/d' },
			{ kind: 'text', text: ' e' }
		]);
		expect(slugify('Core API (any Node server)')).toBe('core-api-any-node-server');
	});

	it('keeps only https, mailto, anchor and site-relative links', () => {
		for (const href of [
			'/legal/privacy?lang=en',
			'/',
			'#section',
			'https://dsb.gv.at',
			'mailto:office@example.com'
		]) {
			expect(safeHref(href), href).toBe(true);
			expect(parseInline(`[x](${href})`)).toEqual([{ kind: 'link', text: 'x', href }]);
		}
		for (const href of [
			'javascript:alert%281%29',
			'JavaScript:alert%281%29',
			'data:text/html,<b>x</b>',
			'vbscript:x',
			'http://example.com',
			'//evil.com',
			'/\\evil.com',
			'https:///evil.com',
			'mailto://evil.com',
			'evil.com',
			'java\u0000script:alert%281%29'
		]) {
			expect(safeHref(href), href).toBe(false);
			expect(parseInline(`a [x](${href}) b`)).toEqual([
				{ kind: 'text', text: 'a ' },
				{ kind: 'text', text: 'x' },
				{ kind: 'text', text: ' b' }
			]);
		}
	});

	it('splits table rows on unescaped pipes only', () => {
		expect(splitRow('| `a` \\| `b` | c |')).toEqual(['`a` | `b`', 'c']);
	});
});

describe('docs stay verbatim with the READMEs', () => {
	const node = repo('packages/sdk-node/README.md');
	const py = repo('packages/sdk-python/README.md');
	const goMd = repo('packages/sdk-go/README.md');
	const worker = repo('packages/sdk-node/templates/cloudflare-worker/README.md');
	const mcpMd = repo('packages/mcp/README.md');
	const cliMd = repo('packages/cli/README.md');
	const decide = repo('services/decide/README.md');
	const rb = repo('packages/sdk-ruby/README.md');
	const phpMd = repo('packages/sdk-php/README.md');

	it('Node SDK snippets and tables', () => {
		expect(NEXT_INSTALL).toBe(codeUnder(node, 'Install'));
		expect(NEXT_MIDDLEWARE).toBe(codeUnder(node, 'Next.js middleware'));
		expect(NODE_CORE).toBe(codeUnder(node, 'Core API (any Node server)'));
		expect(ROUTE_PATTERNS).toBe(codeUnder(node, 'Route patterns'));
		expect(NODE_CONFIG).toEqual(tableUnder(node, 'Configuration'));
		expect(NODE_DECISION).toEqual(tableUnder(node, 'Decision shape'));
		expect(NODE_EVENTS).toEqual(tableUnder(node, 'Events and privacy'));
		expect(NODE_PAYCRAWL).toEqual(tableUnder(node, 'Pay-per-crawl (beta)'));
	});

	it('Python SDK, Worker template, MCP, CLI and decide snippets', () => {
		expect(PY_QUICKSTART).toBe(codeUnder(py, 'Quickstart'));
		expect(PY_ENFORCE).toEqual(tableUnder(py, 'What it does'));
		expect(PY_MODE).toEqual(tableUnder(py, 'Mode'));
		expect(PY_EVENTS).toEqual(tableUnder(py, 'Events and privacy'));
		expect(PY_PAYCRAWL).toEqual(tableUnder(py, 'Pay-per-crawl (beta)'));
		expect(WRANGLER_TOML).toBe(codeUnder(worker, 'Setup', 0));
		expect(WRANGLER_SECRET).toBe(codeUnder(worker, 'Setup', 1));
		expect(WORKER_BEHAVIOUR).toEqual(tableUnder(worker, 'Behaviour'));
		expect(WORKER_MODE).toEqual(tableUnder(worker, 'Mode'));
		expect(WORKER_PAYCRAWL).toEqual(tableUnder(worker, 'Pay-per-crawl (beta)'));
		expect(MCP_INSTALL).toBe(codeUnder(mcpMd, 'Install'));
		expect(MCP_DESKTOP).toBe(codeUnder(mcpMd, 'Claude Desktop'));
		expect(MCP_CLAUDE_CODE).toBe(codeUnder(mcpMd, 'Claude Code'));
		expect(MCP_CONFIG).toEqual(tableUnder(mcpMd, 'Configuration'));
		expect(MCP_TOOLS).toEqual(tableUnder(mcpMd, 'Tools'));
		expect(CLI_INSTALL).toBe(codeUnder(cliMd, 'Install'));
		expect(CLI_USAGE).toBe(codeUnder(cliMd, 'Usage'));
		expect(CLI_OPTIONS).toEqual(tableUnder(cliMd, 'Usage'));
		expect(CHALLENGE_JSON).toBe(codeUnder(decide, 'Client challenge (opt-in)'));
	});

	it('the connectivity page: verbatim round trip, every hop and symptom, grounded sources', () => {
		expect(DECIDE_ROUND_TRIP).toBe(codeUnder(decide, 'Run', 1));
		const page = getPage('connectivity')!;
		for (const src of page.sources) expect(() => repo(src), src).not.toThrow();
		const text = JSON.stringify(page);
		for (const route of ['/v1/decide', '/v1/license', '/v1/tables', '/v1/events', '/healthz']) {
			expect(text).toContain(route);
		}
		for (const hop of ['/internal/v1', 'X-Internal-Token', 'X-Fencepost-Key', '/api/v1', '/auth']) {
			expect(text).toContain(hop);
		}
		// Facts lifted from the code, re-checked here so the page cannot drift silently.
		const apiGo = repo('services/decide/internal/api/api.go');
		expect(apiGo).toContain('const decideTTLSeconds = 60');
		expect(apiGo).toContain('64<<10');
		expect(apiGo).toContain('4<<20');
		expect(apiGo).toContain('X-Fencepost-Tables-Requested');
		expect(repo('services/decide/internal/license/license.go')).toContain('TTL = 24 * time.Hour');
		expect(repo('packages/sdk-node/src/core.ts')).toContain('DECIDE_TIMEOUT_MS = 25');
		expect(repo('apps/control/src/fencepost_control/middleware.py')).toContain('"code": "csrf"');
		const diagram = page.sections[0].blocks.find((b) => b.type === 'diagram');
		expect(diagram?.type === 'diagram' && diagram.alt.length > 20).toBe(true);
		const trouble = page.sections.find((s) => sectionId(s) === 'troubleshooting')!;
		const symptoms = (trouble.blocks[0] as { rows: string[][] }).rows.map((r) => r[0]);
		for (const needle of [
			'SDK does nothing',
			'demo data',
			'Login link',
			'csrf',
			'401 after a deploy',
			'CORS',
			'subdomains',
			'429',
			'Events missing',
			'Monitor vs enforce',
			'Clock skew',
			'HTTP/2 fingerprint',
			'Redis',
			'ClickHouse OOM'
		]) {
			expect(
				symptoms.some((s) => s.includes(needle)),
				needle
			).toBe(true);
		}
	});

	it('the privacy page lists exactly the ClickHouse events columns', () => {
		const ddl = repo('infra/clickhouse/001_events.sql');
		const create = ddl.slice(ddl.indexOf('CREATE TABLE'), ddl.indexOf(') ENGINE'));
		const columns = [...create.matchAll(/^\s+([a-z_0-9]+)\s+[A-Z]/gm)].map((m) => m[1]);
		const added = [
			...repo('infra/clickhouse/002_referer.sql').matchAll(/ADD COLUMN IF NOT EXISTS ([a-z_]+)/g)
		].map((m) => m[1]);
		const section = getPage('privacy')!.sections.find((s) => sectionId(s) === 'event-rows')!;
		const table = section.blocks.find((b) => b.type === 'table');
		const documented =
			table?.type === 'table'
				? table.rows.flatMap((r) => [...r[0].matchAll(/`([a-z_0-9]+)`/g)].map((m) => m[1]))
				: [];
		expect(columns.length).toBeGreaterThan(10);
		expect(new Set(documented)).toEqual(new Set([...columns, ...added]));
	});

	it('Go SDK snippets and tables', () => {
		expect(GO_INSTALL).toBe(codeUnder(goMd, 'Install'));
		expect(GO_USAGE).toBe(codeUnder(goMd, 'Usage'));
		expect(GO_DECIDE).toBe(codeUnder(goMd, 'Decision only'));
		expect(GO_DECISION).toEqual(tableUnder(goMd, 'Decision only'));
		expect(GO_EXAMPLE).toBe(codeUnder(goMd, 'Decision only', 1));
		expect(GO_CONFIG).toEqual(tableUnder(goMd, 'Configuration'));
		expect(GO_ROUTES).toBe(codeUnder(goMd, 'Route patterns'));
		expect(GO_EVENTS).toEqual(tableUnder(goMd, 'Events and privacy'));
		expect(GO_PAYCRAWL).toEqual(tableUnder(goMd, 'Pay-per-crawl (beta)'));
	});

	it('Ruby SDK snippets and tables', () => {
		expect(RB_INSTALL).toBe(codeUnder(rb, 'Install'));
		expect(RB_RAILS).toBe(codeUnder(rb, 'Rails'));
		expect(RB_SINATRA).toBe(codeUnder(rb, 'Sinatra'));
		expect(RB_HANAMI).toBe(codeUnder(rb, 'Hanami'));
		expect(RB_RACK).toBe(codeUnder(rb, 'Plain Rack'));
		expect(RB_EXAMPLE).toBe(codeUnder(rb, 'Plain Rack', 1));
		expect(RB_DECIDE).toBe(codeUnder(rb, 'Decision only'));
		expect(RB_DECISION).toEqual(tableUnder(rb, 'Decision only'));
		expect(RB_CONFIG).toEqual(tableUnder(rb, 'Configuration'));
		expect(GO_ROUTES).toBe(codeUnder(rb, 'Route patterns'));
		expect(RB_EVENTS).toEqual(tableUnder(rb, 'Events and privacy'));
		expect(RB_PAYCRAWL).toEqual(tableUnder(rb, 'Pay-per-crawl (beta)'));
	});

	it('PHP SDK snippets and tables', () => {
		expect(PHP_INSTALL).toBe(codeUnder(phpMd, 'Install'));
		expect(PHP_SLIM).toBe(codeUnder(phpMd, 'Slim (PSR-15)'));
		expect(PHP_LARAVEL).toBe(codeUnder(phpMd, 'Laravel'));
		expect(PHP_SYMFONY).toBe(codeUnder(phpMd, 'Symfony'));
		expect(PHP_PLAIN).toBe(codeUnder(phpMd, 'Plain PHP'));
		expect(PHP_EXAMPLE).toBe(codeUnder(phpMd, 'Plain PHP', 1));
		expect(PHP_DECIDE).toBe(codeUnder(phpMd, 'Decision only'));
		expect(PHP_DECISION).toEqual(tableUnder(phpMd, 'Decision only'));
		expect(PHP_CONFIG).toEqual(tableUnder(phpMd, 'Configuration'));
		expect(GO_ROUTES).toBe(codeUnder(phpMd, 'Route patterns'));
		expect(PHP_LIFECYCLE).toEqual(tableUnder(phpMd, 'The PHP request lifecycle'));
		expect(PHP_EVENTS).toEqual(tableUnder(phpMd, 'Events and privacy'));
		expect(PHP_PAYCRAWL).toEqual(tableUnder(phpMd, 'Pay-per-crawl (beta)'));
	});

	it('the Ruby and PHP pages document the kill switch and the PHP lifecycle', () => {
		for (const [slug, md] of [
			['ruby', rb],
			['php', phpMd]
		] as const) {
			const section = sectionLines(md, 'Mode precedence and the kill switch').join('\n');
			expect(section).toContain('FENCEPOST_MODE=off');
			const mode = getPage(slug)!.sections.find((s) => sectionId(s) === 'mode');
			expect(JSON.stringify(mode), slug).toContain('FENCEPOST_MODE=off');
		}
		const lifecycle = JSON.stringify(
			getPage('php')!.sections.find((s) => sectionId(s) === 'lifecycle')
		);
		for (const fact of ['fastcgi_finish_request()', 'APCu', '`0600`', 'readyTimeoutMs']) {
			expect(lifecycle).toContain(fact);
		}
	});

	it('every SDK README and page documents the pay-per-crawl header allowlist', () => {
		for (const md of [node, py, goMd, worker, rb, phpMd]) {
			const section = sectionLines(md, 'Pay-per-crawl (beta)').join('\n');
			expect(section).toContain('^crawler-[a-z0-9-]{1,48}$');
			expect(section).toContain('Set-Cookie');
			expect(section).toContain('2048 bytes');
		}
		for (const slug of ['nextjs', 'fastapi', 'go', 'ruby', 'php', 'cloudflare-worker']) {
			const page = JSON.stringify(getPage(slug));
			expect(page).toContain('^crawler-[a-z0-9-]{1,48}$');
			expect(page).toContain('crawler-max-price');
		}
		for (const t of [NODE_EVENTS, PY_EVENTS, GO_EVENTS, RB_EVENTS, PHP_EVENTS]) {
			expect(t.rows.map((r) => r[0])).toContain('`charged`');
		}
	});

	it('every SDK README documents its events, and the docs say what Go lacks', () => {
		for (const md of [node, py, goMd]) {
			const section = sectionLines(md, 'Events and privacy').join('\n');
			expect(section).toContain('/24');
			expect(section).toContain('/48');
			expect(section).toContain('never reach analytics');
		}
		for (const md of [rb, phpMd]) {
			const section = sectionLines(md, 'Events and privacy').join('\n');
			expect(section).toContain('/24');
			expect(section).toContain('/48');
		}
		const sent = (t: { rows: string[][] }) => t.rows.map((r) => r[0]).join(' ');
		for (const t of [NODE_EVENTS, PY_EVENTS, GO_EVENTS, RB_EVENTS, PHP_EVENTS]) {
			expect(sent(t)).toContain('`referer_host`');
			expect(sent(t)).toContain('`sample_rate`');
		}
		for (const slug of ['go', 'cloudflare-worker', 'privacy']) {
			// The "not yet" caveats were retired when Go and the Worker caught up.
			expect(JSON.stringify(getPage(slug))).not.toContain('Not yet');
		}
	});

	it('the alert webhooks page matches the control plane it documents', () => {
		const page = getPage('alert-webhooks')!;
		for (const src of page.sources) expect(() => repo(src), src).not.toThrow();
		const py = repo('apps/control/src/fencepost_control/services/webhooks.py');
		const schema = /^SCHEMA = "(.+)"$/m.exec(py)?.[1];
		expect(JSON.parse(WEBHOOK_PAYLOAD).schema).toBe(schema);
		const text = JSON.stringify(page);
		for (const header of [
			'X-Fencepost-Event',
			'X-Fencepost-Delivery',
			'X-Fencepost-Timestamp',
			'X-Fencepost-Signature'
		]) {
			expect(py).toContain(`"${header}"`);
			expect(text).toContain(header);
		}
		expect(py).toContain('RETRY_DELAYS: tuple[float, ...] = (2.0, 10.0)');
		expect(py).toContain('LOG_KEEP = 50');
		expect(py).toContain('ROTATE_GRACE = timedelta(hours=24)');
		expect(py).toContain('SIGNATURE_TOLERANCE = 5 * 60');
		expect(py).toContain('USER_AGENT = "Fencepost-Webhooks/1"');
		expect(Object.keys(JSON.parse(WEBHOOK_PAYLOAD).alert)).toEqual([
			'kind',
			'title',
			'summary',
			'fired_at',
			'site',
			'dashboard_url',
			'data'
		]);
	});

	it('the trust page points at the security docs and DPA that exist in the repo', () => {
		const page = getPage('trust')!;
		for (const src of page.sources) expect(() => repo(src), src).not.toThrow();
		const dpa = repo('docs/legal/dpa-template.md');
		expect(dpa).toContain('Template — not legal advice');
		expect(dpa).toContain('[to be confirmed before signing');
		expect(JSON.stringify(page)).toContain('docs/legal/dpa-template.md');
		const privacyPage = JSON.stringify(getPage('privacy'));
		expect(privacyPage).toContain('/docs/trust#dpa');
	});
});
