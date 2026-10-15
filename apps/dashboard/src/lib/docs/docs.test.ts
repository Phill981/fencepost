import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { NAV, PAGES, buildNav, getPage, prevNext, sectionId } from './content';
import { parseInline, slugify } from './inline';
import { codeUnder, splitRow, tableUnder } from './markdown';
import { CLI_INSTALL, CLI_OPTIONS, CLI_USAGE } from './pages/cli';
import { WORKER_BEHAVIOUR, WRANGLER_SECRET, WRANGLER_TOML } from './pages/cloudflare-worker';
import { PY_ENFORCE, PY_QUICKSTART } from './pages/fastapi';
import { MCP_CLAUDE_CODE, MCP_CONFIG, MCP_DESKTOP, MCP_INSTALL, MCP_TOOLS } from './pages/mcp';
import {
	NEXT_INSTALL,
	NEXT_MIDDLEWARE,
	NODE_CONFIG,
	NODE_CORE,
	NODE_DECISION,
	ROUTE_PATTERNS
} from './pages/nextjs';
import { CHALLENGE_JSON } from './pages/policies';
import { buildIndex, hitHref, searchDocs } from './search';
import type { DocPage } from './types';

const repo = (p: string) => readFileSync(new URL(`../../../../../${p}`, import.meta.url), 'utf8');

describe('docs content module', () => {
	it('every page in the nav exists in the content module, and vice versa', () => {
		const navSlugs = NAV.flatMap((g) => g.items.map((i) => i.slug));
		for (const slug of navSlugs) expect(getPage(slug), slug).toBeDefined();
		expect(new Set(navSlugs)).toEqual(new Set(PAGES.map((p) => p.slug)));
		expect(navSlugs).toHaveLength(10);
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

	it('splits table rows on unescaped pipes only', () => {
		expect(splitRow('| `a` \\| `b` | c |')).toEqual(['`a` | `b`', 'c']);
	});
});

describe('docs stay verbatim with the READMEs', () => {
	const node = repo('packages/sdk-node/README.md');
	const py = repo('packages/sdk-python/README.md');
	const worker = repo('packages/sdk-node/templates/cloudflare-worker/README.md');
	const mcpMd = repo('packages/mcp/README.md');
	const cliMd = repo('packages/cli/README.md');
	const decide = repo('services/decide/README.md');

	it('Node SDK snippets and tables', () => {
		expect(NEXT_INSTALL).toBe(codeUnder(node, 'Install'));
		expect(NEXT_MIDDLEWARE).toBe(codeUnder(node, 'Next.js middleware'));
		expect(NODE_CORE).toBe(codeUnder(node, 'Core API (any Node server)'));
		expect(ROUTE_PATTERNS).toBe(codeUnder(node, 'Route patterns'));
		expect(NODE_CONFIG).toEqual(tableUnder(node, 'Configuration'));
		expect(NODE_DECISION).toEqual(tableUnder(node, 'Decision shape'));
	});

	it('Python SDK, Worker template, MCP, CLI and decide snippets', () => {
		expect(PY_QUICKSTART).toBe(codeUnder(py, 'Quickstart'));
		expect(PY_ENFORCE).toEqual(tableUnder(py, 'What it does'));
		expect(WRANGLER_TOML).toBe(codeUnder(worker, 'Setup', 0));
		expect(WRANGLER_SECRET).toBe(codeUnder(worker, 'Setup', 1));
		expect(WORKER_BEHAVIOUR).toEqual(tableUnder(worker, 'Behaviour'));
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
});
