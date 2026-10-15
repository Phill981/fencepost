/**
 * Plain-language policy diff summaries.
 *
 * Every enforcing/destructive change in the dashboard shows one of these
 * one-line summaries before it is committed, e.g.
 * "Block AI training crawlers by default on 3 routes, ~41k requests/day affected."
 */
import type { ChargeConfig, FamilyGroup, PolicyAction, PolicyDoc, RouteRule } from '../types';
import { t } from '$lib/i18n/translate';
import { ACTION_LABELS, FAMILY_GROUPS, GROUP_LABELS } from '../types';
import { fmtMoney, fmtNum } from './format';

const verb = (a: PolicyAction) => t(`diff.verb.${a}`);
const was = (a: PolicyAction) => ACTION_LABELS[a];

function usd(n: number | undefined): string {
	return n === undefined ? t('diff.none') : fmtMoney(n, 'USD', { maximumFractionDigits: 6 });
}

/** Plain-language lines for a pay-per-crawl pricing change. */
function chargeLines(prev: ChargeConfig | undefined, next: ChargeConfig | undefined): string[] {
	const lines: string[] = [];
	const a = prev ?? {};
	const b = next ?? {};
	if (a.default_price_usd !== b.default_price_usd) {
		lines.push(
			t('diff.defaultPrice', { price: usd(b.default_price_usd), was: usd(a.default_price_usd) })
		);
	}
	for (const group of FAMILY_GROUPS) {
		const pa = a.prices?.[group];
		const pb = b.prices?.[group];
		if (pa !== pb) {
			lines.push(t('diff.groupPrice', { group: groupNoun(group), price: usd(pb), was: usd(pa) }));
		}
	}
	if ((a.fallback ?? 'block') !== (b.fallback ?? 'block')) {
		lines.push(
			t('diff.fallback', { action: was(b.fallback ?? 'block'), was: was(a.fallback ?? 'block') })
		);
	}
	return lines;
}

function groupNoun(group: FamilyGroup): string {
	return t(`diff.noun.${group}`);
}

function volumeSuffix(volumes: Partial<Record<FamilyGroup, number>>, group: FamilyGroup): string {
	const v = volumes[group];
	return v && v > 0 ? t('diff.volume', { n: fmtNum(v) }) : '';
}

function routesByPattern(rules: RouteRule[]): Map<string, RouteRule> {
	return new Map(rules.map((r) => [r.pattern, r]));
}

/**
 * Compare two policies and return one plain-language line per change.
 * Returns [] when the policies are equivalent.
 */
export function diffPolicy(
	prev: PolicyDoc,
	next: PolicyDoc,
	volumes: Partial<Record<FamilyGroup, number>> = {}
): string[] {
	const lines: string[] = [];

	if (prev.default_mode !== next.default_mode) {
		lines.push(next.default_mode === 'enforce' ? t('diff.toEnforce') : t('diff.toMonitor'));
	}

	for (const group of FAMILY_GROUPS) {
		const a = prev.default_actions[group];
		const b = next.default_actions[group];
		if (a !== b) {
			lines.push(
				t('diff.default', {
					verb: verb(b),
					group: groupNoun(group),
					was: was(a),
					volume: volumeSuffix(volumes, group)
				})
			);
		}
	}

	const prevRoutes = routesByPattern(prev.routes);
	const nextRoutes = routesByPattern(next.routes);

	for (const [pattern, rule] of nextRoutes) {
		const old = prevRoutes.get(pattern);
		if (!old) {
			const parts = Object.entries(rule.actions).map(([g, act]) =>
				t('diff.part', {
					verb: verb(act as PolicyAction).toLowerCase(),
					group: groupNoun(g as FamilyGroup)
				})
			);
			lines.push(
				t('diff.addRule', {
					pattern,
					mode: t(`policies.mode.${rule.mode}`),
					parts: parts.join(', ') || t('diff.noOverrides')
				})
			);
			continue;
		}
		if (old.mode !== rule.mode) {
			lines.push(
				rule.mode === 'enforce'
					? t('diff.enforceRule', { pattern })
					: t('diff.monitorRule', { pattern })
			);
		}
		for (const group of FAMILY_GROUPS) {
			const a = old.actions[group];
			const b = rule.actions[group];
			if (a !== b) {
				if (b === undefined) {
					lines.push(
						t('diff.removeOverride', { group: GROUP_LABELS[group].toLowerCase(), pattern })
					);
				} else {
					lines.push(
						t('diff.routeAction', {
							verb: verb(b),
							group: groupNoun(group),
							pattern,
							was: a ? t('diff.wasParen', { was: was(a) }) : '',
							volume: volumeSuffix(volumes, group)
						})
					);
				}
			}
			const pa = old.prices?.[group];
			const pb = rule.prices?.[group];
			if (pa !== pb) {
				lines.push(
					t('diff.routePrice', { group: groupNoun(group), pattern, price: usd(pb), was: usd(pa) })
				);
			}
		}
	}

	for (const pattern of prevRoutes.keys()) {
		if (!nextRoutes.has(pattern)) {
			lines.push(t('diff.removeRule', { pattern }));
		}
	}

	lines.push(...chargeLines(prev.charge, next.charge));

	const key = (e: { kind: string; value: string }) => `${e.kind}:${e.value}`;
	const prevAllow = new Set(prev.allowlist.map(key));
	const nextAllow = new Set(next.allowlist.map(key));
	for (const e of next.allowlist) {
		if (!prevAllow.has(key(e)))
			lines.push(t('diff.allow', { kind: e.kind.toUpperCase(), value: e.value }));
	}
	for (const e of prev.allowlist) {
		if (!nextAllow.has(key(e)))
			lines.push(t('diff.unallow', { kind: e.kind.toUpperCase(), value: e.value }));
	}

	return lines;
}
