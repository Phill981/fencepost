/**
 * Alerts: rule kinds, rules, destinations, test sends and the event history
 * (`/api/v1/alerts/*`, apps/control api/dashboard_alerts.py).
 *
 * Evaluated kinds (new family, spike, block-rate change) can exist several
 * times per site and deliver to the destinations they pick. System kinds
 * (low confidence, weekly digest, anomaly, content theft) exist once per site,
 * go to the org owner by email (the pseudo destination `owner`) and/or the
 * destinations they pick, and can be paused but not deleted; until they are
 * first changed the server lists them with the id `sys_<kind>`.
 *
 * Webhook destinations get a signing secret that only the create and rotate
 * answers carry, and a delivery log (`deliveries`).
 *
 * Like `./team.ts`: no mock fallback on a real deployment (errors throw with
 * the server's reason); an in-memory demo store when no control plane is set.
 */
import { t } from '$lib/i18n/translate';
import { fmtDateTime } from '$lib/utils/format';
import type {
	AlertDestination,
	AlertEvent,
	AlertKind,
	AlertRule,
	DestinationKind,
	WebhookDelivery
} from '../types';
import { localizeEvent, localizeRule, localizeSpec, testNote } from './alertText';
import * as mock from './mock';
import { ApiError, call, hasControlPlane } from './request';

/* Types — mirror services/alert_config.kind_specs */

export interface ThresholdSpec {
	label: string;
	unit: string;
	default: number;
	min: number;
	max: number;
	step: number;
	integer: boolean;
}

export interface KindSpec {
	kind: AlertKind;
	label: string;
	system: boolean;
	description: string;
	schedule: string;
	delivery: string;
	threshold: ThresholdSpec | null;
}

/** The pseudo destination of system rules: email the organization owner. */
export const OWNER = 'owner';

export interface RotateResult extends AlertDestination {
	secret: string;
	/** Until then the previous secret signs too. */
	previousValidUntil: string | null;
}

export interface TestResult {
	ok: boolean;
	kind: DestinationKind;
	/** Email went to the console log (sending is off on this deployment). */
	console: boolean;
	note: string;
}

export interface EventFilters {
	kind?: AlertKind | '';
	/** Only the last N days; undefined = all. */
	days?: number;
	undelivered?: boolean;
	/** ISO timestamp of the last row of the previous page. */
	before?: string;
	limit?: number;
}

export const EVENT_PAGE = 25;

/* Helpers (unit-tested) */

/** Parse a threshold input: '' = the default (null). */
export function parseThreshold(
	spec: ThresholdSpec | null,
	raw: string
): { value: number | null; error: string | null } {
	const text = raw.trim();
	if (!text) return { value: null, error: null };
	if (!spec) return { value: null, error: t('alerts.noThreshold') };
	const value = Number(text);
	if (!Number.isFinite(value))
		return { value: null, error: t('alerts.mustNumber', { label: spec.label }) };
	if (value < spec.min || value > spec.max)
		return {
			value: null,
			error: t('alerts.between', { label: spec.label, min: spec.min, max: spec.max })
		};
	if (spec.integer && !Number.isInteger(value))
		return { value: null, error: t('alerts.whole', { label: spec.label }) };
	return { value, error: null };
}

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

/**
 * Client-side check of a new destination. The control plane is the authority
 * on which Slack hosts are allowed (FENCEPOST_SLACK_RESPONSE_HOSTS); here we
 * only catch obvious mistakes before the round trip.
 */
export function destinationError(kind: DestinationKind, raw: string): string | null {
	const target = raw.trim();
	if (kind === 'email') {
		if (!target) return t('team.enterEmail');
		return EMAIL.test(target) && target.length <= 320 ? null : t('team.validEmail');
	}
	if (kind === 'webhook') return webhookUrlError(target);
	if (!target) return t('alerts.slackPaste');
	let url: URL;
	try {
		url = new URL(target);
	} catch {
		return t('alerts.notUrl');
	}
	if (url.protocol !== 'https:') return t('alerts.slackHttps');
	if (!url.pathname.startsWith('/services/') || url.pathname.length <= '/services/'.length)
		return t('alerts.notWebhook');
	return null;
}

/**
 * Obvious mistakes in a webhook URL. The control plane decides about the scheme
 * and the address (https only; it resolves the host and refuses private,
 * loopback and link-local targets), with a translated refusal.
 */
export function webhookUrlError(target: string): string | null {
	if (!target) return t('alerts.webhookPaste');
	let url: URL;
	try {
		url = new URL(target);
	} catch {
		return t('alerts.notUrl');
	}
	if (url.protocol !== 'https:' && url.protocol !== 'http:') return t('alerts.notUrl');
	if (url.username || url.password) return t('alerts.webhookCredentials');
	if (target.length > 500) return t('apierr.url_too_long');
	return null;
}

/** `email:ops@x` / `slack:hooks.slack.com/services/…ABCD` → readable label. */
export function deliveredLabel(entry: string): string {
	const i = entry.indexOf(':');
	if (i < 0) return entry;
	const kind = entry.slice(0, i);
	const rest = entry.slice(i + 1);
	if (kind === 'slack') return `Slack ${rest.replace(/^.*\/services\//, '')}`;
	if (kind === 'webhook') return `Webhook ${rest}`;
	if (kind === 'email') return rest;
	return entry;
}

export function destinationName(d: AlertDestination): string {
	if (d.kind === 'slack') return d.label ? `Slack ${d.label}` : `Slack ${d.target}`;
	if (d.kind === 'webhook') return d.label ? `Webhook ${d.label}` : `Webhook ${d.target}`;
	return d.label ? `${d.label} (${d.target})` : d.target;
}

/** "Send test" label per destination kind. */
export function testLabel(kind: DestinationKind): string {
	if (kind === 'slack') return t('alerts.testSlack');
	if (kind === 'webhook') return t('alerts.testWebhook');
	return t('alerts.testConsole');
}

/** The delivery log entry's outcome in words. */
export function deliveryOutcome(d: WebhookDelivery): string {
	if (d.attempt === 0) return d.error ?? '—';
	if (d.ok) return d.statusCode ? `HTTP ${d.statusCode}` : t('alerts.log.ok');
	if (d.error === 'timeout') return t('alerts.log.timeout');
	if (d.error?.startsWith('blocked')) return t('alerts.log.blocked');
	if (d.statusCode && d.statusCode >= 300 && d.statusCode < 400)
		return t('alerts.log.redirect', { status: d.statusCode });
	if (d.statusCode) return `HTTP ${d.statusCode}`;
	return d.error ?? t('alerts.log.failed');
}

/** The event's queue state in words (retrying names the next attempt). */
export function deliveryState(d: WebhookDelivery): string {
	if (d.state === 'retrying' && d.nextAttemptAt)
		return t('alerts.state.retrying', {
			time: fmtDateTime(d.nextAttemptAt, { dateStyle: 'short', timeStyle: 'short' })
		});
	if (d.state === 'delivered') return t('alerts.state.delivered');
	if (d.state === 'retried') return t('alerts.state.retried');
	if (d.state === 'failed') return t('alerts.state.failed');
	return t('alerts.state.pending');
}

/** Kinds a new rule may use: evaluated kinds always, system kinds only when absent. */
export function addableKinds(specs: KindSpec[], rules: AlertRule[]): KindSpec[] {
	const present = new Set(rules.map((r) => r.kind));
	return specs.filter((s) => !s.system || !present.has(s.kind));
}

export function eventsQuery(f: EventFilters): string {
	const p = new URLSearchParams();
	if (f.kind) p.set('kind', f.kind);
	if (f.days) p.set('days', String(f.days));
	if (f.undelivered) p.set('undelivered', 'true');
	if (f.before) p.set('before', f.before);
	p.set('limit', String(f.limit ?? EVENT_PAGE));
	return `?${p.toString()}`;
}

/* Demo store */

const DEMO_SPECS: KindSpec[] = [
	spec('new_family', 'New family seen', false, null),
	spec('spike', 'Traffic spike', false, mult(3)),
	spec('block_rate_change', 'Block-rate change', false, mult(2)),
	spec('low_confidence', 'Low-confidence traffic', true, {
		label: 'Requests per hour',
		unit: 'req/h',
		default: 50,
		min: 1,
		max: 100000,
		step: 1,
		integer: true
	}),
	spec('weekly_digest', 'Weekly digest', true, null),
	spec('anomaly', 'Traffic anomaly', true, null),
	spec('content_theft', 'Fresh content scraped fast', true, null)
];

function mult(def: number): ThresholdSpec {
	return {
		label: 'Multiplier',
		unit: '×',
		default: def,
		min: 1.1,
		max: 100,
		step: 0.1,
		integer: false
	};
}

function spec(
	kind: AlertKind,
	label: string,
	system: boolean,
	threshold: ThresholdSpec | null
): KindSpec {
	const rule = mock.getAlertRules().find((r) => r.kind === kind);
	return {
		kind,
		label,
		system,
		description: rule?.threshold ?? label,
		schedule: system
			? kind === 'weekly_digest'
				? 'weekly'
				: 'checked hourly (needs ClickHouse)'
			: 'checked by the daily job',
		delivery: system
			? 'the organization owner by email and/or the destinations you pick'
			: 'the destinations you pick',
		threshold
	};
}

let rules: AlertRule[] = mock.getAlertRules();
let destinations: AlertDestination[] = mock.getAlertDestinations();
let events: AlertEvent[] = mock.getAlertEvents();
let deliveries: Record<string, WebhookDelivery[]> = {};

export function resetDemo(): void {
	rules = mock.getAlertRules();
	destinations = mock.getAlertDestinations();
	events = mock.getAlertEvents();
	deliveries = {};
}

function demoSecret(): string {
	return `whsec_demo_${Math.random().toString(36).slice(2, 14)}`;
}

function demoId(prefix: string): string {
	return `${prefix}_demo_${Math.random().toString(36).slice(2, 10)}`;
}

function countRules(): void {
	destinations = destinations.map((d) => ({
		...d,
		rules: rules.filter((r) => r.destinations.includes(d.id)).length
	}));
}

function findRule(id: string): AlertRule {
	const r = rules.find((x) => x.id === id);
	if (!r) throw new ApiError('Rule not found', 404);
	return r;
}

function findDest(id: string): AlertDestination {
	const d = destinations.find((x) => x.id === id);
	if (!d) throw new ApiError('Destination not found', 404);
	return d;
}

function checkThreshold(kind: AlertKind, value: number | null): void {
	const s = DEMO_SPECS.find((k) => k.kind === kind)?.threshold ?? null;
	if (value === null) return;
	const { error } = parseThreshold(s, String(value));
	if (error) throw new ApiError(error, 422);
}

const local = {
	createRule(body: RuleInput): AlertRule {
		const s = DEMO_SPECS.find((k) => k.kind === body.kind);
		if (!s) throw new ApiError(`Unknown alert kind '${body.kind}'`, 422);
		if (s.system && rules.some((r) => r.kind === body.kind))
			throw new ApiError(`${s.label} exists once per site; edit it.`, 409);
		checkThreshold(body.kind, body.threshold ?? null);
		const rule: AlertRule = {
			id: demoId('alr'),
			kind: body.kind,
			label: s.label,
			threshold: s.description,
			thresholdValue: body.threshold ?? null,
			enabled: body.enabled ?? true,
			system: s.system,
			destinations: body.destinations?.length ? body.destinations : s.system ? [OWNER] : [],
			apiDestinations: 0,
			createdAt: new Date().toISOString()
		};
		rules = [...rules, rule];
		countRules();
		return { ...rule };
	},
	updateRule(id: string, patch: RulePatch): AlertRule {
		const r = findRule(id);
		if (patch.threshold !== undefined) {
			checkThreshold(r.kind, patch.threshold);
			r.thresholdValue = patch.threshold;
		}
		if (patch.destinations !== undefined) {
			if (r.system && !patch.destinations.length)
				throw new ApiError(`${r.label} needs at least one destination; pause it to stop it.`, 422);
			if (!r.system && patch.destinations.includes(OWNER))
				throw new ApiError(`Unknown destination: ${OWNER}`, 422);
			r.destinations = patch.destinations;
		}
		if (patch.enabled !== undefined) r.enabled = patch.enabled;
		countRules();
		return { ...r };
	},
	deleteRule(id: string): void {
		const r = findRule(id);
		if (r.system) throw new ApiError('System alerts can be paused, not deleted.', 409);
		rules = rules.filter((x) => x.id !== id);
		events = events.filter((e) => e.ruleId !== id);
		countRules();
	},
	createDestination(kind: DestinationKind, target: string, label: string | null) {
		const err = destinationError(kind, target);
		if (err) throw new ApiError(err, 422);
		const t = target.trim();
		const masked = (u: URL) =>
			kind === 'slack'
				? `${u.hostname}/services/…${u.pathname.replace(/\/$/, '').slice(-4)}`
				: `${u.host}${u.pathname}${u.search ? '?…' : ''}`;
		const dest: AlertDestination = {
			id: demoId('dst'),
			kind,
			target: kind === 'email' ? t.toLowerCase() : masked(new URL(t)),
			label: label?.trim() || null,
			enabled: true,
			createdAt: new Date().toISOString(),
			rules: 0
		};
		if (destinations.some((d) => d.kind === kind && d.target === dest.target))
			throw new ApiError('That destination already exists.', 409);
		destinations = [...destinations, dest];
		return kind === 'webhook' ? { ...dest, secret: demoSecret() } : { ...dest };
	},
	rotate(id: string): RotateResult {
		const d = findDest(id);
		if (d.kind !== 'webhook')
			throw new ApiError('Only webhook destinations have a signing secret.', 422);
		d.secretRotatedAt = new Date().toISOString();
		return {
			...d,
			secret: demoSecret(),
			previousValidUntil: new Date(Date.now() + 86_400_000).toISOString()
		};
	},
	deliveries(id: string): WebhookDelivery[] {
		findDest(id);
		return [...(deliveries[id] ?? [])];
	},
	updateDestination(id: string, patch: { enabled?: boolean; label?: string | null }) {
		const d = findDest(id);
		if (patch.enabled !== undefined) d.enabled = patch.enabled;
		if (patch.label !== undefined) d.label = patch.label?.trim() || null;
		return { ...d };
	},
	deleteDestination(id: string): void {
		findDest(id);
		destinations = destinations.filter((d) => d.id !== id);
		rules = rules.map((r) => ({ ...r, destinations: r.destinations.filter((x) => x !== id) }));
	},
	test(id: string): TestResult {
		const d = findDest(id);
		if (d.kind === 'webhook')
			deliveries[d.id] = [
				{
					id: demoId('whd'),
					at: new Date().toISOString(),
					eventId: demoId('evt'),
					eventType: 'alert.test',
					kind: 'test',
					attempt: 1,
					ok: true,
					statusCode: 200,
					error: null,
					durationMs: 12,
					state: 'delivered',
					nextAttemptAt: null
				},
				...(deliveries[d.id] ?? [])
			];
		return {
			ok: true,
			kind: d.kind,
			console: d.kind === 'email',
			note: t('alerts.demo')
		};
	},
	events(f: EventFilters): AlertEvent[] {
		const cutoff = f.days ? Date.now() - f.days * 86_400_000 : -Infinity;
		const before = f.before ? Date.parse(f.before) : Infinity;
		return events
			.filter((e) => !f.kind || e.kind === f.kind)
			.filter((e) => Date.parse(e.ts) >= cutoff && Date.parse(e.ts) < before)
			.filter((e) => !f.undelivered || e.delivered.length === 0)
			.slice(0, f.limit ?? EVENT_PAGE)
			.map((e) => ({ ...e }));
	}
};

/* API */

export interface RuleInput {
	kind: AlertKind;
	threshold?: number | null;
	destinations?: string[];
	enabled?: boolean;
}

export interface RulePatch {
	/** null = back to the kind's default. */
	threshold?: number | null;
	destinations?: string[];
	enabled?: boolean;
}

const enc = encodeURIComponent;

export const alertsApi = {
	kinds: async (): Promise<KindSpec[]> =>
		(hasControlPlane()
			? await call<KindSpec[]>('GET', '/alerts/kinds', undefined, { site: false })
			: DEMO_SPECS
		).map(localizeSpec),

	rules: async (): Promise<AlertRule[]> =>
		(hasControlPlane()
			? await call<AlertRule[]>('GET', '/alerts/rules')
			: rules.map((r) => ({ ...r }))
		).map(localizeRule),
	createRule: async (body: RuleInput): Promise<AlertRule> =>
		localizeRule(
			hasControlPlane() ? await call('POST', '/alerts/rules', body) : local.createRule(body)
		),
	updateRule: async (id: string, patch: RulePatch): Promise<AlertRule> =>
		localizeRule(
			hasControlPlane()
				? await call('PATCH', `/alerts/rules/${enc(id)}`, patch)
				: local.updateRule(id, patch)
		),
	deleteRule: async (id: string): Promise<void> =>
		hasControlPlane() ? call('DELETE', `/alerts/rules/${enc(id)}`) : local.deleteRule(id),

	destinations: async (): Promise<AlertDestination[]> =>
		hasControlPlane() ? call('GET', '/alerts/destinations') : destinations.map((d) => ({ ...d })),
	createDestination: async (
		kind: DestinationKind,
		target: string,
		label: string | null
	): Promise<AlertDestination> =>
		hasControlPlane()
			? call('POST', '/alerts/destinations', { kind, target: target.trim(), label })
			: local.createDestination(kind, target, label),
	updateDestination: async (
		id: string,
		patch: { enabled?: boolean; label?: string | null }
	): Promise<AlertDestination> =>
		hasControlPlane()
			? call('PATCH', `/alerts/destinations/${enc(id)}`, patch)
			: local.updateDestination(id, patch),
	deleteDestination: async (id: string): Promise<void> =>
		hasControlPlane()
			? call('DELETE', `/alerts/destinations/${enc(id)}`)
			: local.deleteDestination(id),
	rotateSecret: async (id: string): Promise<RotateResult> =>
		hasControlPlane()
			? call('POST', `/alerts/destinations/${enc(id)}/rotate-secret`)
			: local.rotate(id),
	deliveries: async (id: string): Promise<WebhookDelivery[]> =>
		hasControlPlane()
			? call('GET', `/alerts/destinations/${enc(id)}/deliveries`)
			: local.deliveries(id),
	testDestination: async (id: string): Promise<TestResult> => {
		if (!hasControlPlane()) return local.test(id);
		const r = await call<TestResult>('POST', `/alerts/destinations/${enc(id)}/test`);
		return { ...r, note: testNote(r) };
	},

	events: async (f: EventFilters = {}): Promise<AlertEvent[]> =>
		(hasControlPlane()
			? await call<AlertEvent[]>('GET', `/alerts/events${eventsQuery(f)}`)
			: local.events(f)
		).map(localizeEvent)
};
