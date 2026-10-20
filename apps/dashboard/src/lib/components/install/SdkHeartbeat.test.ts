import { describe, expect, it } from 'vitest';
import { render } from 'svelte/server';
import SdkHeartbeat from './SdkHeartbeat.svelte';
import type { SdkHeartbeat as State } from '$lib/types';

const NOW = Date.parse('2026-10-20T12:00:00Z');
const html = (heartbeat: State, lastSeen: string | null = null, showAge = true) =>
	render(SdkHeartbeat, { props: { heartbeat, lastSeen, now: NOW, showAge } }).body;

describe('SdkHeartbeat', () => {
	it('tells connected, stale and never seen apart', () => {
		const ok = html('ok', '2026-10-20T11:58:00Z');
		expect(ok).toContain('data-heartbeat="ok"');
		expect(ok).toContain('Connected');
		expect(ok).toContain('2m ago');

		const stale = html('stale', '2026-10-20T11:15:00Z');
		expect(stale).toContain('data-heartbeat="stale"');
		expect(stale).toContain('Stale');
		expect(stale).toContain('more than 10 minutes');

		const never = html('never');
		expect(never).toContain('data-heartbeat="never"');
		expect(never).toContain('Never seen');
		expect(never).not.toContain('ago');
	});

	it('can leave the age out (portfolio rows)', () => {
		expect(html('ok', '2026-10-20T11:58:00Z', false)).not.toContain('ago');
	});
});
