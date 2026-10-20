import { describe, expect, it } from 'vitest';
import {
	COUNTRY_CODES,
	EU_COUNTRIES,
	countryName,
	countryOptions,
	flag,
	searchCountries,
	suggestedRegion
} from './countries';
import { secondsLeft } from './cooldown';
import { GOALS, JOB_ROLES, COMPANY_SIZES, toggle } from './options';
import { emailProblem, nameProblem, normalizeEmail, websiteDomain } from './validate';
import { checkVat, hasVat, vatExample } from './vat';

describe('countries', () => {
	it('lists every ISO 3166-1 alpha-2 code once (same list as the control plane)', () => {
		expect(COUNTRY_CODES).toHaveLength(249);
		expect(new Set(COUNTRY_CODES).size).toBe(249);
		expect(COUNTRY_CODES.every((c) => /^[A-Z]{2}$/.test(c))).toBe(true);
		for (const eu of EU_COUNTRIES) expect(COUNTRY_CODES).toContain(eu);
		expect(EU_COUNTRIES.size).toBe(27);
	});

	it('names countries in the UI language and sorts by that name', () => {
		expect(countryName('DE', 'de')).toBe('Deutschland');
		expect(countryName('DE', 'en')).toBe('Germany');
		const de = countryOptions('de').map((o) => o.name);
		expect(de.indexOf('Österreich')).toBeLessThan(de.indexOf('Polen'));
		expect(countryOptions('en').find((o) => o.code === 'AT')?.eu).toBe(true);
	});

	it('searches by name (accents ignored) or code, prefix matches first', () => {
		const opts = countryOptions('de');
		expect(searchCountries(opts, 'oster')[0].code).toBe('AT');
		expect(searchCountries(opts, 'ch')[0].code).toBe('CH');
		expect(searchCountries(opts, 'zzzz')).toEqual([]);
		expect(searchCountries(opts, '  ')).toHaveLength(249);
	});

	it('suggests the data region and draws the flag', () => {
		expect(suggestedRegion('AT')).toBe('eu');
		expect(suggestedRegion('US')).toBe('us');
		expect(suggestedRegion('BR')).toBe('us');
		expect(flag('AT')).toBe('🇦🇹');
		expect(flag('x')).toBe('');
	});
});

describe('VAT IDs (format only, mirrors services/signup.py)', () => {
	it.each([
		['AT', 'ATU12345678', 'ATU12345678'],
		['AT', 'u 1234 5678', 'ATU12345678'],
		['DE', '123.456.789', 'DE123456789'],
		['GR', '123456789', 'EL123456789'],
		['FR', 'FRXX123456789', 'FRXX123456789'],
		['NL', 'nl123456789b01', 'NL123456789B01'],
		['IE', 'IE1234567WA', 'IE1234567WA'],
		['SE', 'SE123456789001', 'SE123456789001'],
		['CH', 'CHE-123.456.789 MWST', 'CHE123456789MWST']
	])('%s %s → %s', (country, raw, value) => {
		expect(checkVat(country, raw)).toEqual({ ok: true, value });
	});

	it('explains what is wrong', () => {
		expect(checkVat('AT', 'AT12345678')).toEqual({ ok: false, reason: 'format' });
		expect(checkVat('DE', 'DE12345678')).toEqual({ ok: false, reason: 'format' });
		expect(checkVat('FR', 'FRIO123456789')).toEqual({ ok: false, reason: 'format' });
		expect(checkVat('FR', 'DE123456789')).toEqual({ ok: false, reason: 'other_country' });
		expect(checkVat('US', '123')).toEqual({ ok: false, reason: 'unsupported' });
		expect(checkVat('PL', '  ')).toEqual({ ok: true, value: null });
	});

	it('has a field and an example for every EU country, none for the US', () => {
		for (const c of EU_COUNTRIES) {
			expect(hasVat(c)).toBe(true);
			const ex = vatExample(c);
			expect(checkVat(c, ex)).toEqual({ ok: true, value: ex });
		}
		expect(hasVat('US')).toBe(false);
	});
});

describe('field checks', () => {
	it('normalises email like the server (trim, lower case, IDN)', () => {
		expect(normalizeEmail('  Ada@Example.COM ')).toBe('ada@example.com');
		expect(normalizeEmail('jane@Bücher.example')).toBe('jane@xn--bcher-kva.example');
	});

	it('names the email problem', () => {
		expect(emailProblem('')).toBe('required');
		expect(emailProblem('nope')).toBe('invalid');
		expect(emailProblem('a@b')).toBe('invalid');
		expect(emailProblem('a..b@example.com')).toBe('invalid');
		expect(emailProblem('a@mailinator.com')).toBe('disposable');
		expect(emailProblem('a@eu.mailinator.com')).toBe('disposable');
		expect(emailProblem('a@mailinator.com', false)).toBeNull();
		expect(emailProblem('jane@bücher.example')).toBeNull();
		expect(emailProblem('ada@example.com')).toBeNull();
	});

	it('checks names and websites', () => {
		expect(nameProblem('  ')).toBe('required');
		expect(nameProblem('x'.repeat(101))).toBe('long');
		expect(nameProblem('Ada')).toBeNull();
		expect(websiteDomain('https://WWW.Example.com/de?x=1')).toBe('www.example.com');
		expect(websiteDomain('bücher.example')).toBe('xn--bcher-kva.example');
		expect(websiteDomain('localhost')).toBe('');
		expect(websiteDomain('not a domain')).toBe('');
	});

	it('keeps the choice lists in step with the control plane', () => {
		expect(JOB_ROLES).toEqual(['developer', 'cto', 'marketing', 'agency', 'founder', 'other']);
		expect(COMPANY_SIZES).toEqual(['1', '2-10', '11-50', '51-200', '200+']);
		expect(GOALS).toHaveLength(5);
		expect(toggle(['a'], 'b')).toEqual(['a', 'b']);
		expect(toggle(['a', 'b'], 'a')).toEqual(['b']);
	});
});

describe('resend cooldown', () => {
	it('counts down to zero', () => {
		expect(secondsLeft(0, 0)).toBe(30);
		expect(secondsLeft(0, 29_100)).toBe(1);
		expect(secondsLeft(0, 30_000)).toBe(0);
		expect(secondsLeft(0, 99_000)).toBe(0);
	});
});
