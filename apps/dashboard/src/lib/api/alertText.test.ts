import { afterEach, describe, expect, it } from 'vitest';
import { setLocale } from '$lib/i18n/locale.svelte';
import {
	eventMessage,
	kindDescription,
	localizeEvent,
	localizeRule,
	localizeSpec
} from './alertText';
import type { KindSpec } from './alerts';

afterEach(() => setLocale('en'));

const spec: KindSpec & { params: Record<string, unknown> } = {
	kind: 'spike',
	label: 'Traffic spike',
	system: false,
	description: "last full hour's decisions > 3× the trailing 24 h hourly average",
	schedule: 'checked by the daily job',
	delivery: 'the destinations you pick',
	threshold: {
		label: 'Multiplier',
		unit: '×',
		default: 3,
		min: 1.1,
		max: 100,
		step: 0.1,
		integer: false
	},
	params: { value: 3 }
};

describe('alert texts', () => {
	it('kind specs follow the language without a refetch', () => {
		const s = localizeSpec(spec);
		expect(s.label).toBe('Traffic spike');
		setLocale('de');
		expect(s.label).toBe('Traffic-Spitze');
		expect(s.description).toBe(
			'Entscheidungen der letzten vollen Stunde > 3× der stündliche Durchschnitt der letzten 24 h'
		);
		expect(s.schedule).toBe('vom täglichen Job geprüft');
		expect(s.threshold?.label).toBe('Multiplikator');
	});

	it('rule descriptions use the stored threshold', () => {
		setLocale('de');
		const r = localizeRule({
			id: 'r1',
			kind: 'low_confidence',
			label: 'Low-confidence traffic',
			threshold: '≥ 80 unsure-band …',
			thresholdValue: 80,
			thresholdParams: { value: 80 },
			enabled: true,
			system: true,
			destinations: [],
			apiDestinations: 0,
			createdAt: null
		});
		expect(r.label).toBe('Unsicherer Traffic');
		expect(r.threshold).toContain('≥ 80 Anfragen pro Stunde im unsicheren Bereich');
	});

	it('weekly digest names the weekday in the reader language', () => {
		setLocale('de');
		expect(kindDescription('weekly_digest', { day: 'monday' }, 'x')).toBe(
			'jeden Montag: die Zahlen der Vorwoche'
		);
		expect(kindDescription('weekly_digest', { day: '' }, 'x')).toBe(
			'in dieser Installation ausgeschaltet'
		);
	});

	it('history lines are worded from the event params', () => {
		setLocale('de');
		expect(eventMessage('spike', { decisions: 1000, trailing_avg: 100 }, 'x')).toBe(
			'1.000 Entscheidungen in der letzten Stunde, sonst im Schnitt 100'
		);
		expect(
			eventMessage(
				'anomaly',
				{
					dimension: 'family',
					key: 'openai:gptbot',
					label: 'GPTBot',
					direction: 'spike',
					observed: 1240,
					expected: 85,
					context: '/docs/*'
				},
				'x'
			)
		).toBe('Traffic von GPTBot 1.240/h statt üblicherweise 85/h (14× normal) auf /docs/*');
		expect(
			eventMessage(
				'content_theft',
				{
					route: '/blog/new',
					minutes: 6,
					family_names: ['GPTBot', 'Bytespider', 'python-requests'],
					reason: 'families'
				},
				'x'
			)
		).toBe(
			'/blog/new wurde innerhalb von 6 Min. nach dem ersten Auftauchen von 3 automatisierten Clients abgerufen (GPTBot, Bytespider, python-requests).'
		);
	});

	it('unknown shapes keep the server text', () => {
		setLocale('de');
		expect(eventMessage('spike', undefined, 'Server text')).toBe('Server text');
		const e = localizeEvent({
			id: 'e',
			ts: '',
			kind: 'anomaly',
			ruleId: null,
			message: 'Old row',
			delivered: [],
			params: { direction: 'sideways' }
		});
		expect(e.message).toBe('Old row');
	});
});
