import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import {
	connectSources,
	contentSecurityPolicy,
	inlineScriptHashes,
	originOf,
	withCsp
} from './csp';

const sha = (s: string) => `'sha256-${createHash('sha256').update(s).digest('base64')}'`;
const ROOT = join(__dirname, '../../../..');

describe('page CSP', () => {
	it('hashes inline scripts the browser runs, nothing else', () => {
		const html = [
			'<script>a()</script>',
			'<script type="module">b()</script>',
			'<script src="/x.js"></script>',
			'<script type="application/ld+json">{"@type":"Thing"}</script>',
			'<script type="application/json" data-sveltekit-fetched>{}</script>',
			"<SCRIPT nonce='n'>\nc()\n</SCRIPT>",
			'<script>a()</script>'
		].join('');
		expect(inlineScriptHashes(html)).toEqual([sha('a()'), sha('b()'), sha('\nc()\n')]);
	});

	it('connect-src: this origin, the configured services and extra origins', () => {
		expect(originOf('/_control')).toBe("'self'");
		expect(originOf('https://control.example.com/base/')).toBe('https://control.example.com');
		expect(originOf('//evil.com')).toBeNull();
		expect(originOf('javascript:x')).toBeNull();
		expect(
			connectSources(
				['https://control.example.com', 'https://api.example.com', undefined, ''],
				'http://127.0.0.1:1, http://127.0.0.1:2 https://control.example.com'
			)
		).toEqual([
			"'self'",
			'https://control.example.com',
			'https://api.example.com',
			'http://127.0.0.1:1',
			'http://127.0.0.1:2'
		]);
	});

	it('puts the policy before the first script', () => {
		const page =
			'<!doctype html><html><head><meta charset="utf-8" /><script>t()</script></head>' +
			'<body><script>boot()</script></body></html>';
		const out = withCsp(page, ["'self'", 'https://c.test']);
		const meta = out.indexOf('http-equiv="content-security-policy"');
		expect(meta).toBeGreaterThan(out.indexOf('<meta charset'));
		expect(meta).toBeLessThan(out.indexOf('<script>'));
		expect(out).toContain(
			`content="${contentSecurityPolicy([sha('t()'), sha('boot()')], ["'self'", 'https://c.test'])}"`
		);
		expect(contentSecurityPolicy([], ["'self'"])).toMatch(
			/script-src 'self'; .*connect-src 'self'; object-src 'none'; base-uri 'self'$/
		);
		expect(() => withCsp('<html></html>', [])).toThrow(/charset/);
	});
});

describe('nginx CSP for the /r/ preview', () => {
	it('allows exactly the boot script of the control plane', () => {
		const py = readFileSync(
			join(ROOT, 'apps/control/src/fencepost_control/services/report_render.py'),
			'utf8'
		);
		const block = /_BOOT_SCRIPT = \(([\s\S]*?)\n\)/.exec(py)?.[1] ?? '';
		const script = [...block.matchAll(/"((?:[^"\\]|\\.)*)"/g)].map((m) => m[1]).join('');
		expect(script).toMatch(/^<script>.*<\/script>$/);
		const body = script.slice('<script>'.length, -'</script>'.length);
		const conf = readFileSync(join(ROOT, 'apps/dashboard/nginx.conf'), 'utf8');
		expect(conf).toContain(`script-src ${sha(body)};`);
	});

	it('every location with headers of its own includes the security snippet', () => {
		const conf = readFileSync(join(ROOT, 'apps/dashboard/nginx.conf'), 'utf8');
		const server = conf.slice(conf.indexOf('listen 8080 default_server'));
		for (const loc of server.split(/\n\s*location /).slice(1)) {
			if (loc.includes('add_header')) {
				expect(loc, loc.split('\n')[0]).toContain(
					'include /etc/nginx/snippets/fencepost-headers.conf'
				);
			}
		}
	});
});
