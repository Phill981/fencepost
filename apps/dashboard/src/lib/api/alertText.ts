/**
 * Alert kinds, rules and history in the reader's language.
 *
 * The control plane sends English texts plus the codes and numbers behind
 * them (`kind`, `params`, `thresholdParams`). Here they become catalogue
 * texts; a kind or event shape this file does not know keeps the server's
 * English. The wrappers return objects whose texts are getters, so a
 * language switch re-renders them without a refetch.
 */
import { i18n, intlTag } from '$lib/i18n/locale.svelte';
import { t, type MessageKey } from '$lib/i18n';
import { catalogue } from '$lib/i18n/catalogue';
import { fmtDec, fmtInt, fmtPct } from '$lib/utils/format';
import type { AlertEvent, AlertKind, AlertRule } from '../types';
import type { KindSpec, TestResult, ThresholdSpec } from './alerts';

type Params = Record<string, unknown>;

const SYSTEM = new Set<AlertKind>(['low_confidence', 'weekly_digest', 'anomaly', 'content_theft']);
const DEFAULTS: Partial<Record<AlertKind, Params>> = {
	spike: { value: 3 },
	block_rate_change: { value: 2 },
	low_confidence: { value: 50 },
	weekly_digest: { day: 'monday' },
	anomaly: { z: 4, delta: 30 },
	content_theft: { hours: 24, minutes: 15, families: 3, prefixes: 2 }
};
const DAYS = ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday'];

function known(key: string): key is MessageKey {
	return key in catalogue.en;
}

const num = (v: unknown): number => (typeof v === 'number' ? v : Number(v ?? 0) || 0);
const str = (v: unknown): string => (typeof v === 'string' ? v : v == null ? '' : String(v));

/** "monday" → "Monday" / "Montag". */
function weekday(day: string): string {
	const i = DAYS.indexOf(day.toLowerCase());
	if (i < 0) return day;
	// 2026-01-04 is a Sunday.
	return new Intl.DateTimeFormat(intlTag(), { weekday: 'long', timeZone: 'UTC' }).format(
		new Date(Date.UTC(2026, 0, 4 + i))
	);
}

export function kindLabel(kind: string, fallback = kind): string {
	const key = `alerts.kind.${kind}`;
	return known(key) ? t(key) : fallback;
}

export function kindDescription(
	kind: string,
	params: Params | undefined,
	fallback: string
): string {
	const p = { ...(DEFAULTS[kind as AlertKind] ?? {}), ...(params ?? {}) };
	if (kind === 'weekly_digest') {
		const day = str(p.day);
		return day
			? t('alerts.desc.weekly_digest', { day: weekday(day) })
			: t('alerts.desc.weekly_digestOff');
	}
	const key = `alerts.desc.${kind}`;
	if (!known(key)) return fallback;
	const out: Record<string, string> = {};
	for (const [k, v] of Object.entries(p)) out[k] = typeof v === 'number' ? fmtDec(v, 1) : str(v);
	return t(key, out);
}

export function kindSchedule(kind: AlertKind): string {
	if (!SYSTEM.has(kind)) return t('alerts.schedule.daily');
	return kind === 'weekly_digest' ? t('alerts.schedule.weekly') : t('alerts.schedule.hourly');
}

export function kindDelivery(system: boolean): string {
	return system ? t('alerts.delivery.owner') : t('alerts.delivery.picked');
}

function thresholdLabel(th: ThresholdSpec): string {
	return th.integer ? t('alerts.th.perHour') : t('alerts.th.multiplier');
}

function thresholdUnit(th: ThresholdSpec): string {
	return th.integer ? t('alerts.th.perHourUnit') : th.unit;
}

function anomalyMessage(p: Params): string | null {
	const name = str(p.label) || str(p.key);
	const ctx = str(p.context);
	const dim = str(p.dimension);
	const observed = num(p.observed);
	const expected = num(p.expected);
	if (dim === 'block_rate') {
		const base = {
			key: str(p.key),
			observed: fmtPct(observed * 100, 0),
			expected: fmtPct(expected * 100, 0)
		};
		return p.requests != null
			? t('alerts.ev.blockRateReq', { ...base, requests: fmtInt(num(p.requests)) })
			: t('alerts.ev.blockRate', base);
	}
	const counts = {
		name,
		observed: fmtInt(Math.round(observed)),
		expected: fmtInt(Math.round(expected))
	};
	switch (str(p.direction)) {
		case 'new':
			if (dim === 'family')
				return ctx
					? t('alerts.ev.newFamilyOn', { ...counts, context: ctx })
					: t('alerts.ev.newFamily', counts);
			return t('alerts.ev.newRoute', counts);
		case 'drop': {
			const pct = 100 - (expected ? (observed / expected) * 100 : 0);
			return t('alerts.ev.drop', { ...counts, pct: fmtPct(pct, 0) });
		}
		case 'spike': {
			const ratio = expected > 0 ? observed / expected : 0;
			const times =
				expected > 0
					? t('alerts.ev.times', { n: ratio >= 10 ? String(Math.floor(ratio)) : fmtDec(ratio, 1) })
					: t('alerts.ev.fromNothing');
			if (!ctx) return t('alerts.ev.spikeAnomaly', { ...counts, times });
			return dim === 'family'
				? t('alerts.ev.spikeOn', { ...counts, times, context: ctx })
				: t('alerts.ev.spikeMostly', { ...counts, times, context: ctx });
		}
	}
	return null;
}

/** The history line of one event; the server's English when the shape is unknown. */
export function eventMessage(
	kind: AlertKind,
	params: Params | undefined,
	fallback: string
): string {
	const p = params;
	if (!p || Object.keys(p).length === 0) return fallback;
	switch (kind) {
		case 'new_family':
			return Array.isArray(p.families)
				? t('alerts.ev.new_family', { families: (p.families as unknown[]).map(str).join(', ') })
				: fallback;
		case 'spike':
			return t('alerts.ev.spike', {
				decisions: fmtInt(num(p.decisions)),
				avg: fmtInt(Math.round(num(p.trailing_avg)))
			});
		case 'block_rate_change':
			return t('alerts.ev.block_rate_change', {
				rate: fmtPct(num(p.block_rate) * 100),
				trailing: fmtPct(num(p.trailing_rate) * 100)
			});
		case 'low_confidence':
			return t('alerts.ev.low_confidence', {
				count: fmtInt(num(p.count)),
				family: str(p.family),
				route: str(p.route)
			});
		case 'weekly_digest':
			return t('alerts.ev.weekly_digest', {
				week: str(p.week),
				requests: fmtInt(num(p.requests)),
				pct: fmtPct(num(p.automated_pct))
			});
		case 'anomaly':
			return anomalyMessage(p) ?? fallback;
		case 'content_theft': {
			const names = Array.isArray(p.family_names) ? (p.family_names as unknown[]).map(str) : [];
			const base = {
				route: str(p.route),
				minutes: fmtInt(num(p.minutes)),
				names: names.join(', ')
			};
			if (str(p.reason) === 'prefixes' && names.length < 3)
				return t('alerts.ev.theftNetworks', {
					...base,
					count: fmtInt(num(p.unverified_prefixes))
				});
			return t('alerts.ev.theft', { ...base, count: names.length });
		}
	}
	return fallback;
}

/* Wrappers: getters so the texts follow the language. */

export function localizeSpec(s: KindSpec & { params?: Params }): KindSpec {
	const threshold = s.threshold
		? {
				...s.threshold,
				get label() {
					void i18n.locale;
					return thresholdLabel(s.threshold!);
				},
				get unit() {
					return thresholdUnit(s.threshold!);
				}
			}
		: null;
	return {
		...s,
		threshold,
		get label() {
			return kindLabel(s.kind, s.label);
		},
		get description() {
			return kindDescription(s.kind, s.params, s.description);
		},
		get schedule() {
			return kindSchedule(s.kind);
		},
		get delivery() {
			return kindDelivery(s.system);
		}
	};
}

export function localizeRule(r: AlertRule & { thresholdParams?: Params }): AlertRule {
	return {
		...r,
		get label() {
			return kindLabel(r.kind, r.label);
		},
		get threshold() {
			return kindDescription(
				r.kind,
				r.thresholdParams ?? (r.thresholdValue != null ? { value: r.thresholdValue } : undefined),
				r.threshold
			);
		}
	};
}

export function localizeEvent(e: AlertEvent & { params?: Params }): AlertEvent {
	return {
		...e,
		get message() {
			return eventMessage(e.kind, e.params, e.message);
		}
	};
}

export function testNote(r: TestResult & { target?: string | null }, target?: string): string {
	if (r.console) return t('alerts.testNoteConsole');
	if (r.kind === 'email') return t('alerts.testNoteEmail', { target: r.target ?? target ?? '' });
	if (r.kind === 'webhook') return t('alerts.testNoteWebhook');
	return t('alerts.testNoteSlack');
}
