import { describe, expect, it } from 'vitest';
import { catalogue } from '$lib/i18n/catalogue';
import { LAYERS, PRESETS, band, earlyScore, familyLabel, score, verdict } from './detection-demo';

describe('detection demo', () => {
	it('every preset scores inside 0–100 and its band matches the documented edges', () => {
		for (const p of PRESETS) {
			const s = score(p);
			expect(s, p.id).toBeGreaterThanOrEqual(0);
			expect(s, p.id).toBeLessThanOrEqual(100);
			const b = band(s);
			if (s < 20) expect(b).toBe('human');
			else if (s < 60) expect(b).toBe('unsure');
			else if (s < 85) expect(b).toBe('likely');
			else expect(b).toBe('confirmed');
		}
	});

	it('late layers only run without a declared identity and with an early score below 60', () => {
		for (const p of PRESETS) {
			const declared = (p.evidence.identity?.length ?? 0) > 0;
			const early = earlyScore(p);
			const late = (p.evidence.late?.length ?? 0) + (p.evidence.reputation?.length ?? 0);
			if (declared) expect(p.lateSkip, p.id).toBe('identity');
			else if (early >= 60) expect(p.lateSkip, p.id).toBe('score');
			else expect(p.lateSkip, p.id).toBeNull();
			if (p.lateSkip) expect(late, `${p.id} carries late evidence although skipped`).toBe(0);
		}
	});

	it('no single late signal reaches the likely-automation edge on its own', () => {
		for (const p of PRESETS)
			for (const e of [...(p.evidence.late ?? []), ...(p.evidence.reputation ?? [])])
				expect(e.weight, `${p.id}: ${e.label}`).toBeLessThan(60);
	});

	it('verified identities allow or block by policy, spoofed never inherits, humans pass', () => {
		const by = Object.fromEntries(PRESETS.map((p) => [p.id, p]));
		expect(verdict(by.googlebot).action).toBe('allow');
		expect(verdict(by.gptbot)).toMatchObject({ action: 'block', status: 403 });
		expect(verdict(by.wba).action).toBe('allow');
		expect(verdict(by.spoofed)).toMatchObject({
			action: 'block',
			reason: 'home.demo.reason.spoofed'
		});
		expect(verdict(by.requests)).toMatchObject({ action: 'limit', status: 429 });
		expect(verdict(by.human).action).toBe('allow');
		expect(band(score(by.human))).toBe('human');
		expect(familyLabel(by.spoofed)).toBe('spoofed:GPTBot');
		expect(familyLabel(by.gptbot)).toBe('GPTBot');
	});

	it('every message key the demo references exists in both languages', () => {
		const keys = new Set<string>();
		for (const p of PRESETS) {
			keys.add(p.ipNote);
			keys.add(`home.demo.preset.${p.id}`);
			keys.add(verdict(p).reason);
			for (const layer of LAYERS) {
				keys.add(`home.demo.layer.${layer}.title`);
				keys.add(`home.demo.layer.${layer}.body`);
				for (const e of p.evidence[layer] ?? []) keys.add(e.label);
			}
		}
		for (const k of keys) {
			expect(catalogue.en, k).toHaveProperty(k);
			expect(catalogue.de, k).toHaveProperty(k);
		}
	});
});
