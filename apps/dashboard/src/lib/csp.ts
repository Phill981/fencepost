/**
 * The script policy of every HTML page the build writes (prerendered website
 * pages and the SPA shell), as a `<meta http-equiv="content-security-policy">`.
 * Scripts run from this origin or as one of the page's own inline scripts
 * (the pre-paint theme/locale script, the host guard, SvelteKit's bootstrap),
 * each allowed by its sha256 hash. nginx adds what a meta tag cannot carry
 * (frame-ancestors) plus object-src/base-uri/form-action as a header.
 *
 * connect-src: this origin plus the control plane and the decision API the
 * build was given (`PUBLIC_CONTROL_URL`, `PUBLIC_DECIDE_URL`) and any origin in
 * `FENCEPOST_CSP_CONNECT_SRC` (space or comma separated; the e2e build serves
 * one bundle to several control planes).
 */
import { createHash } from 'node:crypto';

const SCRIPT = /<script(\s[^>]*)?>([\s\S]*?)<\/script>/gi;
const JS_TYPES = new Set(['', 'text/javascript', 'module', 'application/javascript']);

function attr(attrs: string, name: string): string | null {
	const m = new RegExp(`\\s${name}\\s*=\\s*("([^"]*)"|'([^']*)'|([^\\s>]+))`, 'i').exec(attrs);
	if (!m) return new RegExp(`\\s${name}(\\s|$)`, 'i').test(attrs) ? '' : null;
	return m[2] ?? m[3] ?? m[4] ?? '';
}

/** `'sha256-…'` sources for every inline script the browser would execute. */
export function inlineScriptHashes(html: string): string[] {
	const out = new Set<string>();
	for (const m of html.matchAll(SCRIPT)) {
		const attrs = m[1] ?? '';
		if (attr(attrs, 'src') !== null) continue;
		if (!JS_TYPES.has((attr(attrs, 'type') ?? '').trim().toLowerCase())) continue;
		out.add(`'sha256-${createHash('sha256').update(m[2], 'utf8').digest('base64')}'`);
	}
	return [...out];
}

/** The origin of an absolute http(s) URL; a relative one is this origin. */
export function originOf(url: string): string | null {
	const value = url.trim();
	if (!value) return null;
	if (value.startsWith('/') && !value.startsWith('//')) return "'self'";
	try {
		const u = new URL(value);
		return u.protocol === 'https:' || u.protocol === 'http:' ? u.origin : null;
	} catch {
		return null;
	}
}

export function connectSources(urls: (string | undefined)[], extra = ''): string[] {
	const out = new Set<string>(["'self'"]);
	for (const raw of [...urls, ...extra.split(/[\s,]+/)]) {
		const origin = raw ? originOf(raw) : null;
		if (origin) out.add(origin);
	}
	return [...out];
}

export function contentSecurityPolicy(scriptHashes: string[], connect: string[]): string {
	return [
		"default-src 'self'",
		`script-src 'self' ${scriptHashes.join(' ')}`.trim(),
		"style-src 'self' 'unsafe-inline'",
		"img-src 'self' data: blob: https:",
		"font-src 'self' data:",
		`connect-src ${connect.join(' ')}`,
		"object-src 'none'",
		"base-uri 'self'"
	].join('; ');
}

const CHARSET = /<meta charset="utf-8"\s*\/?>/i;

/** The page with its CSP meta tag right after `<meta charset>` (before any script). */
export function withCsp(html: string, connect: string[]): string {
	const m = CHARSET.exec(html);
	if (!m) throw new Error('csp: the page has no <meta charset="utf-8"> to put the policy after');
	const policy = contentSecurityPolicy(inlineScriptHashes(html), connect);
	const at = m.index + m[0].length;
	return `${html.slice(0, at)}\n\t\t<meta http-equiv="content-security-policy" content="${policy}" />${html.slice(at)}`;
}
