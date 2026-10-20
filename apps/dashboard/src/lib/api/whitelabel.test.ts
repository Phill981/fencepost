import { afterEach, describe, expect, it, vi } from 'vitest';
import { render } from 'svelte/server';

const envMock = vi.hoisted(() => ({ PUBLIC_CONTROL_URL: '' as string | undefined }));
vi.mock('$env/dynamic/public', () => ({ env: envMock }));

import {
	BrandingSaveError,
	brandingView,
	clientReportUrl,
	contrastRatio,
	normalizeHex,
	validateBranding,
	validateLogoUrl,
	whitelabelApi,
	type BrandingInput
} from './whitelabel';
import { selectSite } from './site';
import BrandPreview from '$lib/components/whitelabel/BrandPreview.svelte';
import ClientReportAction from '$lib/components/whitelabel/ClientReportAction.svelte';

const EMPTY: BrandingInput = {
	displayName: null,
	logoUrl: null,
	accentColor: null,
	footerText: null,
	hideBadge: false
};

afterEach(() => {
	vi.unstubAllGlobals();
	envMock.PUBLIC_CONTROL_URL = '';
	selectSite(null);
});

describe('branding validation (mirrors services/whitelabel.py)', () => {
	it('logo must be a plain https URL', () => {
		expect(validateLogoUrl('https://cdn.acme.example/logo.svg')).toBeNull();
		for (const bad of [
			'http://cdn.acme.example/logo.png',
			'javascript:alert(1)',
			'data:image/png;base64,AAAA',
			'https://user:pw@cdn.example/x.png',
			'https://cdn.example/a b.png',
			'https://cdn.example/"onerror=x'
		])
			expect(validateLogoUrl(bad), bad).not.toBeNull();
	});

	it('normalises hex and computes WCAG contrast like the server', () => {
		expect(normalizeHex('#06C')).toBe('#0066cc');
		expect(normalizeHex('blue')).toBeNull();
		expect(contrastRatio('#000000', '#ffffff')).toBe(21);
		expect(contrastRatio('#2563eb', '#ffffff')).toBe(5.17);
		expect(validateBranding({ ...EMPTY, accentColor: '#ffff00' }, false).accentColor).toMatch(
			/white/
		);
		expect(validateBranding({ ...EMPTY, accentColor: '#1d4ed8' }, false)).toEqual({});
		expect(
			brandingView({ ...EMPTY, accentColor: '#1e3a8a' }, 'free', 'Org').contrast.warnings
		).toHaveLength(1);
	});

	it('footer length, single-line names and scale-only badge removal', () => {
		expect(validateBranding({ ...EMPTY, footerText: 'x'.repeat(140) }, false)).toEqual({});
		const errs = validateBranding(
			{ ...EMPTY, footerText: 'x'.repeat(141), displayName: 'a\nb', hideBadge: true },
			false
		);
		expect(Object.keys(errs).sort()).toEqual(['displayName', 'footerText', 'hideBadge']);
		expect(validateBranding({ ...EMPTY, hideBadge: true }, true)).toEqual({});
		expect(brandingView({ ...EMPTY, hideBadge: true }, 'growth', 'O').effective.showBadge).toBe(
			true
		);
		expect(brandingView({ ...EMPTY, hideBadge: true }, 'agency', 'O').effective.showBadge).toBe(
			false
		);
	});
});

describe('whitelabelApi', () => {
	it('carries the selected site and surfaces per-field server errors', async () => {
		envMock.PUBLIC_CONTROL_URL = 'http://control.test';
		selectSite('site_a');
		const fetchMock = vi.fn(async () =>
			Response.json(
				{ detail: 'Invalid branding', errors: { logoUrl: 'The logo must be an https:// URL' } },
				{ status: 422 }
			)
		);
		vi.stubGlobal('fetch', fetchMock);
		const err = await whitelabelApi.save(EMPTY).catch((e) => e);
		expect(err).toBeInstanceOf(BrandingSaveError);
		expect(err.errors.logoUrl).toMatch(/https/);
		const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
		expect(url).toBe('http://control.test/api/v1/whitelabel?site=site_a');
		expect(init.method).toBe('PUT');
		expect(init.credentials).toBe('include');
	});

	it('maps a 402 to the badge field', async () => {
		envMock.PUBLIC_CONTROL_URL = 'http://control.test';
		vi.stubGlobal(
			'fetch',
			vi.fn(async () =>
				Response.json(
					{ detail: 'Removing the Fencepost badge requires the Agency plan' },
					{ status: 402 }
				)
			)
		);
		const err = await whitelabelApi.save({ ...EMPTY, hideBadge: true }).catch((e) => e);
		expect(err.errors.hideBadge).toMatch(/Agency/);
	});

	it('reads the plan-gate detail of a 402', async () => {
		envMock.PUBLIC_CONTROL_URL = 'http://control.test';
		const detail = {
			error: 'plan_required',
			feature: 'white_label',
			plan: 'growth',
			required_plan: 'agency',
			message: 'White-label client reports is part of the Agency plan and up',
			upgrade_url: '/billing?checkout=agency'
		};
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => Response.json({ detail }, { status: 402 }))
		);
		const err = await whitelabelApi.save({ ...EMPTY, displayName: 'A' }).catch((e) => e);
		expect(err.message).toContain('Agency plan');
	});

	it('demo mode works offline and is flagged', async () => {
		const b = await whitelabelApi.get();
		expect(b.demo).toBe(true);
		const saved = await whitelabelApi.save({ ...EMPTY, accentColor: '#06C' });
		expect(saved.accentColor).toBe('#0066cc');
	});
});

describe('client report', () => {
	it('builds the report URL only with a control plane and sites', () => {
		expect(clientReportUrl(['a'], '7d')).toBeNull();
		envMock.PUBLIC_CONTROL_URL = 'http://control.test/';
		expect(clientReportUrl([], '7d')).toBeNull();
		expect(clientReportUrl(['site_a', 'site_b'], '30d')).toBe(
			'http://control.test/api/v1/whitelabel/report?sites=site_a%2Csite_b&range=30d'
		);
	});

	it('action is disabled without a control plane', () => {
		const sites = [{ id: 'site_a', name: 'A', domains: ['a.example'] }];
		const out = render(ClientReportAction, { props: { sites } }).body;
		expect(out).toContain('Client report');
		expect(out).toMatch(/<button[^>]*disabled/);
		expect(out).toContain('need a connected control plane');
	});
});

describe('BrandPreview', () => {
	it('renders name, accent, footer and the badge; escapes text', () => {
		const out = render(BrandPreview, {
			props: {
				displayName: 'Acme <Agency>',
				logoUrl: 'https://cdn.acme.example/l.png',
				accentColor: '#1D4ED8',
				footerText: 'Questions? hi@acme.example',
				showBadge: true
			}
		}).body;
		expect(out).toContain('Acme &lt;Agency>');
		expect(out).toContain('--brand: #1d4ed8');
		expect(out).toContain('src="https://cdn.acme.example/l.png"');
		expect(out).toContain('Questions? hi@acme.example');
		expect(out).toContain('data-badge="fencepost"');
	});

	it('drops a non-https logo and the badge when hidden', () => {
		const out = render(BrandPreview, {
			props: {
				displayName: 'Acme',
				logoUrl: 'http://cdn.acme.example/l.png',
				accentColor: null,
				footerText: null,
				showBadge: false
			}
		}).body;
		expect(out).not.toContain('<img');
		expect(out).not.toContain('data-badge');
		expect(out).toContain('--brand: #2563eb');
	});
});
