import { readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { COMPANY } from './company';
import { legalPage } from './index';
import {
	LEGAL_LANGS,
	LEGAL_SLUGS,
	SEED_VERSION,
	fillCompany,
	isLegalDoc,
	mergeCompany,
	seedDocuments
} from './live';

const SEED = resolve(__dirname, '../../../../control/src/fencepost_control/legal_seed.json');

describe('the control plane seed', () => {
	const expected = JSON.stringify(
		{ version: SEED_VERSION, company: COMPANY, documents: seedDocuments() },
		null,
		1
	);

	it('matches the bundled texts (UPDATE_LEGAL_SEED=1 rewrites it)', () => {
		if (process.env.UPDATE_LEGAL_SEED === '1') writeFileSync(SEED, expected + '\n');
		expect(readFileSync(SEED, 'utf8')).toBe(expected + '\n');
	});

	it('gives back exactly the bundled pages once the company is filled in', () => {
		const seed = seedDocuments();
		for (const slug of LEGAL_SLUGS) {
			for (const lang of LEGAL_LANGS) {
				expect(isLegalDoc(seed[slug][lang])).toBe(true);
				expect(fillCompany(seed[slug][lang], COMPANY)).toEqual(legalPage(slug).docs[lang]);
			}
		}
	});

	it('keeps placeholders in the seed, never the bundled placeholder values', () => {
		const imprint = JSON.stringify(seedDocuments().imprint.de);
		expect(imprint).toContain('{{name}}');
		expect(imprint).toContain('{{vatId}}');
		expect(imprint).not.toContain(COMPANY.vatId);
	});
});

describe('company profile', () => {
	it('fills stored values and falls back per field', () => {
		const c = mergeCompany({ name: 'Zaun GmbH', vatId: ' ', email: 'hallo@zaun.example' });
		expect(c.name).toBe('Zaun GmbH');
		expect(c.vatId).toBe(COMPANY.vatId);
		const doc = fillCompany(seedDocuments().imprint.de, c);
		const text = JSON.stringify(doc);
		expect(text).toContain('Zaun GmbH');
		expect(text).toContain('hallo@zaun.example');
		expect(text).not.toContain('{{');
	});
});

describe('isLegalDoc', () => {
	it('refuses malformed bodies', () => {
		expect(isLegalDoc(null)).toBe(false);
		expect(isLegalDoc({ title: 'x', lead: 'y', sections: [{ id: 'a', heading: 'h' }] })).toBe(
			false
		);
		expect(
			isLegalDoc({
				title: 'x',
				lead: 'y',
				sections: [{ id: 'a', heading: 'h', blocks: [{ type: 'script', text: 'x' }] }]
			})
		).toBe(false);
		expect(
			isLegalDoc({
				title: 'x',
				lead: 'y',
				sections: [{ id: 'a', heading: 'h', blocks: [{ type: 'rows', rows: [['a', 'b']] }] }]
			})
		).toBe(true);
	});
});
