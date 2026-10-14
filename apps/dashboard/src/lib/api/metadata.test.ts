import { describe, expect, it } from 'vitest';
import type { TimeRange } from '../types';
import {
	getAsnRows,
	getGeoRows,
	getJa4Rows,
	hasUaRotation,
	metadataRangeDays,
	UA_ROTATION_THRESHOLD
} from './metadata';

const RANGES: TimeRange[] = ['1h', '24h', '7d', '30d'];

describe('metadata mocks', () => {
	it('is deterministic — repeated calls return identical data', () => {
		expect(getGeoRows('24h')).toEqual(getGeoRows('24h'));
		expect(getAsnRows('7d')).toEqual(getAsnRows('7d'));
		expect(getJa4Rows('30d')).toEqual(getJa4Rows('30d'));
	});

	it('returns the expected row counts', () => {
		for (const range of RANGES) {
			expect(getGeoRows(range)).toHaveLength(10);
			expect(getAsnRows(range)).toHaveLength(10);
			expect(getJa4Rows(range)).toHaveLength(8);
		}
	});

	it('geo shares sum to at most 100%', () => {
		for (const range of RANGES) {
			const sum = getGeoRows(range).reduce((s, r) => s + r.sharePct, 0);
			expect(sum).toBeGreaterThan(0);
			expect(sum).toBeLessThanOrEqual(100);
		}
	});

	it('every breakdown is sorted by requests descending', () => {
		for (const rows of [getGeoRows('24h'), getAsnRows('24h'), getJa4Rows('24h')]) {
			const requests = rows.map((r) => r.requests);
			expect([...requests].sort((a, b) => b - a)).toEqual(requests);
		}
	});

	it('covers the expected countries and networks', () => {
		const codes = getGeoRows('24h').map((r) => r.code);
		for (const c of ['US', 'DE', 'CN', 'SG', 'NL', 'FR', 'GB', 'IN', 'BR', 'IE']) {
			expect(codes).toContain(c);
		}
		const asns = getAsnRows('24h').map((r) => r.asn);
		for (const a of ['AS14618', 'AS15169', 'AS24940', 'AS3320', 'AS7922']) {
			expect(asns).toContain(a);
		}
	});

	it('automated percentages stay within 0..100', () => {
		for (const r of [...getGeoRows('7d'), ...getAsnRows('7d')]) {
			expect(r.automatedPct).toBeGreaterThanOrEqual(0);
			expect(r.automatedPct).toBeLessThanOrEqual(100);
		}
	});

	it('residential networks run far less automated than datacenter ones', () => {
		const rows = getAsnRows('24h');
		const dc = rows.filter((r) => r.type === 'datacenter');
		const res = rows.filter((r) => r.type === 'residential');
		expect(dc.length).toBeGreaterThan(0);
		expect(res.length).toBeGreaterThan(0);
		const minDc = Math.min(...dc.map((r) => r.automatedPct));
		const maxRes = Math.max(...res.map((r) => r.automatedPct));
		expect(maxRes).toBeLessThan(minDc);
	});

	it('ASN trends carry ~16 positive points', () => {
		for (const r of getAsnRows('24h')) {
			expect(r.trend).toHaveLength(16);
			for (const v of r.trend) expect(v).toBeGreaterThan(0);
		}
	});

	it('volumes scale monotonically with the range', () => {
		const total = (rows: Array<{ requests: number }>) => rows.reduce((s, r) => s + r.requests, 0);
		for (const gen of [getGeoRows, getAsnRows, getJa4Rows]) {
			const totals = RANGES.map((range) => total(gen(range)));
			expect(totals[0]).toBeLessThan(totals[1]);
			expect(totals[1]).toBeLessThan(totals[2]);
			expect(totals[2]).toBeLessThan(totals[3]);
		}
		expect(metadataRangeDays('1h')).toBeLessThan(metadataRangeDays('24h'));
	});

	it('ja4 strings follow the t<ver>d<counts>h<alpn>_<hex12>_<hex12> shape', () => {
		for (const r of getJa4Rows('24h')) {
			expect(r.ja4).toMatch(/^t1[23]d\d{4}h[12]_[0-9a-f]{12}_[0-9a-f]{12}$/);
		}
	});

	it('ja4 verdict splits sum exactly to the row requests', () => {
		for (const range of RANGES) {
			for (const r of getJa4Rows(range)) {
				expect(r.verdicts.allow + r.verdicts.limit + r.verdicts.block).toBe(r.requests);
				expect(r.verdicts.allow).toBeGreaterThanOrEqual(0);
				expect(r.verdicts.limit).toBeGreaterThanOrEqual(0);
				expect(r.verdicts.block).toBeGreaterThanOrEqual(0);
			}
		}
	});

	it('flags UA rotation only above the threshold', () => {
		const rows = getJa4Rows('24h');
		const flagged = rows.filter(hasUaRotation);
		expect(flagged.length).toBe(2);
		for (const r of flagged) expect(r.distinctUserAgents).toBeGreaterThan(UA_ROTATION_THRESHOLD);
		for (const r of rows.filter((r) => !hasUaRotation(r))) {
			expect(r.distinctUserAgents).toBeLessThanOrEqual(UA_ROTATION_THRESHOLD);
		}
		// the golang-default fingerprint is the rotating one
		expect(flagged.map((r) => r.ja4)).toContain('t12d1413h1_c866b44c5a26_e3b0cb8ad9e3');
	});

	it('rotating fingerprints skew toward block, browser-grade ones toward allow', () => {
		const rows = getJa4Rows('24h');
		const rotating = rows.find((r) => r.ja4 === 't12d1413h1_c866b44c5a26_e3b0cb8ad9e3')!;
		expect(rotating.verdicts.block).toBeGreaterThan(rotating.verdicts.allow);
		const browser = rows.find((r) => r.ja4 === 't13d1516h2_8daaf6152771_02713d6af862')!;
		expect(browser.verdicts.allow).toBeGreaterThan(browser.verdicts.block);
	});
});
