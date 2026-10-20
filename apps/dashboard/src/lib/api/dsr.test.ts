import { describe, expect, it } from 'vitest';
import { confirmMatches, looksLikeIp, receiptFilename, rowsFound, type DsrReceipt } from './dsr';

describe('data-subject request helpers', () => {
	it('accepts addresses and networks, nothing else', () => {
		for (const ok of ['203.0.113.7', '203.0.113.0/24', '2001:db8:1::/48', '::ffff:1.2.3.4'])
			expect(looksLikeIp(ok)).toBe(true);
		for (const bad of ['', '  ', 'example.com', 'drop table']) expect(looksLikeIp(bad)).toBe(false);
	});

	it('needs the exact network typed (case-insensitive for IPv6)', () => {
		expect(confirmMatches(' 2001:DB8:1::/48 ', '2001:db8:1::/48')).toBe(true);
		expect(confirmMatches('203.0.113.0', '203.0.113.0/24')).toBe(false);
		expect(confirmMatches('', '')).toBe(false);
	});

	it('counts rows and names the confirmation file', () => {
		expect(rowsFound({ events: 2, crawl_ledger: 1, features: 0 })).toBe(3);
		const r = { receipt_id: 'dsr_ab12', deleted_at: '2026-10-20T10:00:00Z' } as DsrReceipt;
		expect(receiptFilename(r)).toBe('fencepost-deletion-dsr_ab12-2026-10-20.json');
	});
});
