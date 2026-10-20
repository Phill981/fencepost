import { afterEach, describe, expect, it } from 'vitest';
import { catalogue } from './catalogue';
import { setLocale } from './locale.svelte';
import { codeText, planGateText, serverErrorText, serverWord } from './server';
import codes from './server-codes.json';

afterEach(() => setLocale('en'));

describe('server codes', () => {
	it('every code the control plane sends has a text in both languages', () => {
		const missing = codes.codes.filter(
			(c) => !(`apierr.${c}` in catalogue.en) || !(`apierr.${c}` in catalogue.de)
		);
		expect(missing).toEqual([]);
		const extra = Object.keys(catalogue.en)
			.filter((k) => k.startsWith('apierr.'))
			.map((k) => k.slice('apierr.'.length))
			.filter((c) => !codes.codes.includes(c));
		expect(extra, 'apierr keys the server never sends').toEqual([]);
	});

	it('every English placeholder word has a German text', () => {
		const missing = codes.paramWords.filter((w) => !(`apiparam.${w}` in catalogue.de));
		expect(missing).toEqual([]);
	});

	it('translates a coded refusal and its English params', () => {
		const body = {
			detail: 'Only admins and owners can see invites.',
			code: 'only_admins',
			params: { what: 'see invites' }
		};
		expect(serverErrorText(body)).toBe('Only admins and owners can see invites.');
		setLocale('de');
		expect(serverErrorText(body)).toBe('Nur Admins und Inhaber dürfen Einladungen sehen.');
		expect(serverErrorText({ code: 'site_not_found' })).toBe('Website nicht gefunden.');
		expect(serverWord('owner')).toBe('Inhaber');
		expect(serverWord('example.com')).toBe('example.com');
	});

	it('unknown codes fall back (null)', () => {
		expect(codeText('nope')).toBeNull();
		expect(serverErrorText({ detail: 'x' })).toBeNull();
		expect(serverErrorText(null)).toBeNull();
	});

	it('a plan gate reads in the current language', () => {
		const gate = {
			error: 'plan_required' as const,
			feature: 'alerts' as const,
			plan: 'free' as const,
			required_plan: 'starter' as const,
			message: 'Alerts is part of the Starter plan and up; …',
			upgrade_url: '/billing?checkout=starter'
		};
		setLocale('de');
		expect(planGateText(gate)).toBe(
			'Alarme per E-Mail und Slack ist Teil des Tarifs Starter. Diese Organisation nutzt Free.'
		);
	});
});
