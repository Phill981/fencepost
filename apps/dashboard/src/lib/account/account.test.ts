import { describe, expect, it } from 'vitest';
import { parseDevice } from './device';
import { initials } from './initials';
import { allZones, browserZone, groupZones, zoneLabel, zoneOffset } from './timezones';
import { deletionState, typedEmailMatches } from './deletion';
import type { DeletionPlan } from '$lib/api/account';

const UA = {
	chromeMac:
		'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36',
	safariIphone:
		'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1',
	edgeWin:
		'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36 Edg/129.0.0.0',
	firefoxLinux: 'Mozilla/5.0 (X11; Linux x86_64; rv:131.0) Gecko/20100101 Firefox/131.0',
	chromeAndroid:
		'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Mobile Safari/537.36'
};

describe('parseDevice', () => {
	it('names browser and OS families without versions', () => {
		expect(parseDevice(UA.chromeMac)).toEqual({ browser: 'Chrome', os: 'macOS' });
		expect(parseDevice(UA.safariIphone)).toEqual({ browser: 'Safari', os: 'iOS' });
		expect(parseDevice(UA.edgeWin)).toEqual({ browser: 'Edge', os: 'Windows' });
		expect(parseDevice(UA.firefoxLinux)).toEqual({ browser: 'Firefox', os: 'Linux' });
		expect(parseDevice(UA.chromeAndroid)).toEqual({ browser: 'Chrome', os: 'Android' });
	});

	it('knows API clients and admits what it does not know', () => {
		expect(parseDevice('curl/8.7.1')).toEqual({ browser: 'curl', os: null });
		expect(parseDevice(null)).toEqual({ browser: null, os: null });
		expect(parseDevice('SomethingElse/1.0')).toEqual({ browser: null, os: null });
	});
});

describe('initials', () => {
	it('prefers first and last name', () => {
		expect(initials({ first_name: 'erika', last_name: 'Muster', email: 'x@y.z' })).toBe('EM');
	});
	it('falls back to the display name, then the email', () => {
		expect(initials({ name: 'Ada Lovelace' })).toBe('AL');
		expect(initials({ email: 'grace.hopper@example.com' })).toBe('GH');
		expect(initials({ email: 'ops@example.com' })).toBe('OE');
		expect(initials(null)).toBe('?');
	});
});

describe('time zones', () => {
	it('lists UTC first and groups by area', () => {
		const zones = allZones();
		expect(zones[0]).toBe('UTC');
		expect(zones).toContain('Europe/Vienna');
		const groups = groupZones(['UTC', 'Europe/Vienna', 'Europe/Berlin', 'America/New_York']);
		expect(groups).toEqual([
			{ area: '', zones: ['UTC'] },
			{ area: 'Europe', zones: ['Europe/Vienna', 'Europe/Berlin'] },
			{ area: 'America', zones: ['America/New_York'] }
		]);
	});
	it('labels and offsets', () => {
		expect(zoneLabel('America/Argentina/Buenos_Aires')).toBe('Argentina / Buenos Aires');
		expect(zoneLabel('UTC')).toBe('UTC');
		expect(zoneOffset('UTC')).toBe('UTC+00:00');
		expect(zoneOffset('Asia/Kolkata', new Date('2026-01-01T00:00:00Z'))).toBe('UTC+05:30');
		expect(zoneOffset('Not/AZone')).toBe('');
		expect(typeof browserZone()).toBe('string');
	});
});

describe('deletionState', () => {
	const base: DeletionPlan = {
		blocking: [],
		deleted_with_account: [],
		kept: [],
		mfa_required: false
	};
	const org = { id: 'org_1', name: 'Acme', role: 'owner' as const, members: 1, sites: 2 };
	const input = { typed: 'Ada@Example.com ', email: 'ada@example.com', ackOrgs: false, code: '' };

	it('is blocked while the user is the last owner of an org with members', () => {
		expect(deletionState({ ...base, blocking: [{ ...org, members: 3 }] }, input)).toBe('blocked');
	});
	it('needs the acknowledgement of orgs deleted with the account', () => {
		const plan = { ...base, deleted_with_account: [org] };
		expect(deletionState(plan, input)).toBe('incomplete');
		expect(deletionState(plan, { ...input, ackOrgs: true })).toBe('ready');
	});
	it('needs the typed email and, with 2FA, a code', () => {
		expect(deletionState(base, { ...input, typed: 'ada@example.co' })).toBe('incomplete');
		expect(deletionState({ ...base, mfa_required: true }, input)).toBe('incomplete');
		expect(deletionState({ ...base, mfa_required: true }, { ...input, code: '123 456' })).toBe(
			'ready'
		);
		expect(deletionState(null, input)).toBe('loading');
	});
	it('compares addresses case- and space-insensitively, never an empty one', () => {
		expect(typedEmailMatches(' A@B.C', 'a@b.c')).toBe(true);
		expect(typedEmailMatches('', '')).toBe(false);
	});
});
