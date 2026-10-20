/**
 * Server-sent texts in the reader's language.
 *
 * The control plane keeps its English `detail` for API clients and adds a
 * stable `code` with `params` (apps/control errors.py). Here a code becomes
 * `apierr.<code>` from the catalogue; placeholder values that are English
 * words (roles, invite states, refused actions) go through `apiparam.<value>`.
 * Unknown codes fall back to the English text the server sent.
 */
import type { PlanGate } from '$lib/plans';
import { catalogue, type MessageKey } from './catalogue';
import { t } from './translate';
import type { Params } from './types';

function has(key: string): key is MessageKey {
	return key in catalogue.en;
}

/** A placeholder value in the reader's language, when it is a known word. */
export function serverWord(value: string): string {
	const key = `apiparam.${value}`;
	return has(key) ? t(key) : value;
}

/** `apierr.<code>` with translated params, or null for an unknown code. */
export function codeText(code: unknown, params?: unknown): string | null {
	if (typeof code !== 'string') return null;
	const key = `apierr.${code}`;
	if (!has(key)) return null;
	const p: Params = {};
	if (params && typeof params === 'object') {
		for (const [k, v] of Object.entries(params as Record<string, unknown>)) {
			if (typeof v === 'string') p[k] = serverWord(v);
			else if (typeof v === 'number') p[k] = String(v);
		}
	}
	return t(key, p);
}

/** A 402 plan gate in the reader's language ("X is part of the Y plan. This organization is on Z."). */
export function planGateText(gate: PlanGate): string {
	const name = (id: string) => (has(`plan.name.${id}`) ? t(`plan.name.${id}` as MessageKey) : id);
	const feature = has(`plan.feature.${gate.feature}`)
		? t(`plan.feature.${gate.feature}` as MessageKey)
		: gate.feature;
	return `${t('plan.locked', { feature, plan: name(gate.required_plan) })} ${t('plan.lockedCurrent', { current: name(gate.plan) })}`;
}

/** The translated refusal of an error body (`{detail, code, params}`), or null. */
export function serverErrorText(body: unknown): string | null {
	if (!body || typeof body !== 'object') return null;
	const b = body as { code?: unknown; params?: unknown };
	return codeText(b.code, b.params);
}
