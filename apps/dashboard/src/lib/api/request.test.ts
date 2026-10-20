import { afterEach, describe, expect, it, vi } from 'vitest';

const envMock = vi.hoisted(() => ({ PUBLIC_CONTROL_URL: 'http://control.test' }));
vi.mock('$env/dynamic/public', () => ({ env: envMock }));

import { ApiError, call, detailOf } from './request';

afterEach(() => vi.unstubAllGlobals());

const GATE = {
	error: 'plan_required',
	feature: 'enforce',
	plan: 'free',
	required_plan: 'starter',
	message: 'Enforcement is part of the Starter plan and up; this organization is on Free.',
	upgrade_url: '/billing?checkout=starter'
};

describe('strict control-plane calls', () => {
	it('turns a 402 plan gate into an ApiError with the gate and its message', async () => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => Response.json({ detail: GATE }, { status: 402 }))
		);
		const err = (await call('PUT', '/policy', { default_mode: 'enforce' }).catch(
			(e: unknown) => e
		)) as ApiError;
		expect(err).toBeInstanceOf(ApiError);
		expect(err.status).toBe(402);
		// Worded from the gate's fields in the UI language, not the server's English.
		expect(err.message).toBe(
			'Enforcement: block, limit, cache, tarpit is part of the Starter plan. This organization is on Free.'
		);
		expect(err.gate).toEqual(GATE);
	});

	it('keeps string and validation details, without a gate', async () => {
		expect(detailOf({ detail: 'nope' })).toBe('nope');
		expect(detailOf({ detail: [{ msg: 'bad' }] })).toBe('bad');
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => Response.json({ detail: 'Rule not found' }, { status: 404 }))
		);
		const err = (await call('GET', '/x').catch((e: unknown) => e)) as ApiError;
		expect(err.message).toBe('Rule not found');
		expect(err.gate).toBeNull();
	});
});
