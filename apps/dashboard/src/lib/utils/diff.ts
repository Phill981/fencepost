/**
 * Plain-language policy diff summaries.
 *
 * Every enforcing/destructive change in the dashboard shows one of these
 * one-line summaries before it is committed, e.g.
 * "Block AI training crawlers by default on 3 routes, ~41k requests/day affected."
 */
import type { ChargeConfig, FamilyGroup, PolicyAction, PolicyDoc, RouteRule } from '../types';
import { FAMILY_GROUPS, GROUP_LABELS } from '../types';
import { fmtNum } from './format';

const ACTION_VERB: Record<PolicyAction, string> = {
	allow: 'Allow',
	limit: 'Rate-limit',
	cache: 'Serve cached copies to',
	tarpit: 'Tarpit',
	block: 'Block',
	charge: 'Charge (pay-per-crawl, beta)'
};

function usd(n: number | undefined): string {
	return n === undefined ? 'none' : `$${n}`;
}

/** Plain-language lines for a pay-per-crawl pricing change. */
function chargeLines(prev: ChargeConfig | undefined, next: ChargeConfig | undefined): string[] {
	const lines: string[] = [];
	const a = prev ?? {};
	const b = next ?? {};
	if (a.default_price_usd !== b.default_price_usd) {
		lines.push(
			`Set the pay-per-crawl default price to ${usd(b.default_price_usd)} per request (was ${usd(a.default_price_usd)}).`
		);
	}
	for (const group of FAMILY_GROUPS) {
		const pa = a.prices?.[group];
		const pb = b.prices?.[group];
		if (pa !== pb) {
			lines.push(`Price ${groupNoun(group)} at ${usd(pb)} per request (was ${usd(pa)}).`);
		}
	}
	if ((a.fallback ?? 'block') !== (b.fallback ?? 'block')) {
		lines.push(
			`Unverified traffic on charge rules: ${b.fallback ?? 'block'} (was ${a.fallback ?? 'block'}).`
		);
	}
	return lines;
}

function groupNoun(group: FamilyGroup): string {
	switch (group) {
		case 'search_engine':
			return 'search engine crawlers';
		case 'ai_training':
			return 'AI training crawlers';
		case 'ai_search':
			return 'AI search crawlers';
		case 'ai_agent':
			return 'AI agents';
		case 'unverified_automation':
			return 'unverified automation';
		case 'unknown':
			return 'unknown traffic';
	}
}

function volumeSuffix(volumes: Partial<Record<FamilyGroup, number>>, group: FamilyGroup): string {
	const v = volumes[group];
	return v && v > 0 ? `, ~${fmtNum(v)} requests/day affected` : '';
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
		lines.push(
			next.default_mode === 'enforce'
				? 'Switch the site from monitor to enforce — every rule below starts taking effect.'
				: 'Switch the site to monitor mode — rules are evaluated but nothing is blocked.'
		);
	}

	for (const group of FAMILY_GROUPS) {
		const a = prev.default_actions[group];
		const b = next.default_actions[group];
		if (a !== b) {
			lines.push(
				`${ACTION_VERB[b]} ${groupNoun(group)} by default (was ${a})${volumeSuffix(volumes, group)}.`
			);
		}
	}

	const prevRoutes = routesByPattern(prev.routes);
	const nextRoutes = routesByPattern(next.routes);

	for (const [pattern, rule] of nextRoutes) {
		const old = prevRoutes.get(pattern);
		if (!old) {
			const parts = Object.entries(rule.actions).map(
				([g, act]) =>
					`${ACTION_VERB[act as PolicyAction].toLowerCase()} ${groupNoun(g as FamilyGroup)}`
			);
			lines.push(`Add rule on ${pattern} (${rule.mode}): ${parts.join(', ') || 'no overrides'}.`);
			continue;
		}
		if (old.mode !== rule.mode) {
			lines.push(
				rule.mode === 'enforce'
					? `Enforce the ${pattern} rule — its actions start taking effect.`
					: `Set the ${pattern} rule to monitor — actions are logged, not applied.`
			);
		}
		for (const group of FAMILY_GROUPS) {
			const a = old.actions[group];
			const b = rule.actions[group];
			if (a !== b) {
				if (b === undefined) {
					lines.push(`Remove the ${GROUP_LABELS[group].toLowerCase()} override on ${pattern}.`);
				} else {
					lines.push(
						`${ACTION_VERB[b]} ${groupNoun(group)} on ${pattern}${a ? ` (was ${a})` : ''}${volumeSuffix(volumes, group)}.`
					);
				}
			}
			const pa = old.prices?.[group];
			const pb = rule.prices?.[group];
			if (pa !== pb) {
				lines.push(
					`Price ${groupNoun(group)} on ${pattern} at ${usd(pb)} per request (was ${usd(pa)}).`
				);
			}
		}
	}

	for (const pattern of prevRoutes.keys()) {
		if (!nextRoutes.has(pattern)) {
			lines.push(`Remove the ${pattern} rule — site defaults apply there again.`);
		}
	}

	lines.push(...chargeLines(prev.charge, next.charge));

	const key = (e: { kind: string; value: string }) => `${e.kind}:${e.value}`;
	const prevAllow = new Set(prev.allowlist.map(key));
	const nextAllow = new Set(next.allowlist.map(key));
	for (const e of next.allowlist) {
		if (!prevAllow.has(key(e)))
			lines.push(`Always allow ${e.kind.toUpperCase()} "${e.value}" (allowlist).`);
	}
	for (const e of prev.allowlist) {
		if (!nextAllow.has(key(e)))
			lines.push(`Stop allowlisting ${e.kind.toUpperCase()} "${e.value}" — normal policy applies.`);
	}

	return lines;
}
