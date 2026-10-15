import { describe, expect, it } from 'vitest';
import { render } from 'svelte/server';
import ReferralsPanel from './ReferralsPanel.svelte';
import { REFERRALS_NOTE, type Referral } from '$lib/api/visibility';

const html = (props: { referrals: Referral[] | null; note?: string; demo?: boolean }) =>
	render(ReferralsPanel, { props }).body;

describe('ReferralsPanel states', () => {
	it('null → the note, never numbers', () => {
		const out = html({ referrals: null, note: REFERRALS_NOTE });
		expect(out).toContain('data-state="note"');
		expect(out).toContain('002_referer.sql');
		expect(out).not.toContain('<table');
	});

	it('[] → the empty state', () => {
		const out = html({ referrals: [] });
		expect(out).toContain('data-state="empty"');
		expect(out).toContain('No visits from AI assistants yet in this range');
		expect(out).not.toContain('<table');
	});

	it('rows → table with assistant, host, visits, share and a sparkline', () => {
		const out = html({
			referrals: [
				{
					host: 'chatgpt.com',
					assistant: 'ChatGPT',
					visits: 1230,
					share: 3.33,
					trend: [1, 2, 3],
					shareTrend: [2, 3, 4]
				},
				{ host: 'claude.ai', assistant: 'Claude', visits: 40, share: 0.11, trend: [0, 1, 0] }
			]
		});
		expect(out).toContain('data-state="table"');
		expect(out).toContain('ChatGPT');
		expect(out).toContain('chatgpt.com');
		expect(out).toContain('3.3%');
		expect(out.indexOf('chatgpt.com')).toBeLessThan(out.indexOf('claude.ai'));
		expect((out.match(/<polyline/g) ?? []).length).toBe(2);
		expect(out).not.toContain('Demo data');
	});
});
