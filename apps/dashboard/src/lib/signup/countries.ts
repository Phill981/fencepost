/**
 * Countries for sign-up step 2 and Settings → Company: every ISO 3166-1
 * alpha-2 code (the control plane's services/signup.py has the same list),
 * names from the browser's own Intl data in the UI language, EU membership
 * for the VAT field, and the suggested data region. No dependency.
 */

export const COUNTRY_CODES: readonly string[] = (
	'AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO ' +
	'BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ ' +
	'DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP ' +
	'GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG ' +
	'KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML ' +
	'MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE ' +
	'PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL ' +
	'SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM ' +
	'US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW '
)
	.trim()
	.split(' ');

export const EU_COUNTRIES: ReadonlySet<string> = new Set(
	'AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE'.split(' ')
);

const US_REGION = new Set(
	'US CA MX AR BO BR CL CO CR CU DO EC GT HN HT JM NI PA PE PR PY SV TT UY VE'.split(' ')
);

export function isCountry(code: string): boolean {
	return COUNTRY_CODES.includes(code);
}

/** Sites default to the us data region in the Americas, eu everywhere else. */
export function suggestedRegion(code: string): 'eu' | 'us' {
	return US_REGION.has(code) ? 'us' : 'eu';
}

/** The flag emoji (regional indicator pair); decorative, always aria-hidden. */
export function flag(code: string): string {
	if (!/^[A-Z]{2}$/.test(code)) return '';
	return String.fromCodePoint(...[...code].map((c) => 0x1f1e6 + c.charCodeAt(0) - 65));
}

const names = new Map<string, Intl.DisplayNames | null>();

export function countryName(code: string, locale: string): string {
	let dn = names.get(locale);
	if (dn === undefined) {
		try {
			dn = new Intl.DisplayNames([locale], { type: 'region' });
		} catch {
			dn = null;
		}
		names.set(locale, dn);
	}
	try {
		return dn?.of(code) ?? code;
	} catch {
		return code;
	}
}

export interface CountryOption {
	code: string;
	name: string;
	eu: boolean;
}

/** All countries, sorted by their name in `locale`. */
export function countryOptions(locale: string): CountryOption[] {
	const collator = new Intl.Collator(locale);
	return COUNTRY_CODES.map((code) => ({
		code,
		name: countryName(code, locale),
		eu: EU_COUNTRIES.has(code)
	})).sort((a, b) => collator.compare(a.name, b.name));
}

function fold(text: string): string {
	return text
		.normalize('NFD')
		.replace(/\p{Diacritic}/gu, '')
		.toLowerCase();
}

/** Filter by name (accents ignored) or code: the code, then names starting with it. */
export function searchCountries(options: CountryOption[], query: string): CountryOption[] {
	const q = fold(query.trim());
	if (!q) return options;
	const exact: CountryOption[] = [];
	const starts: CountryOption[] = [];
	const contains: CountryOption[] = [];
	for (const o of options) {
		const name = fold(o.name);
		if (o.code.toLowerCase() === q) exact.push(o);
		else if (name.startsWith(q)) starts.push(o);
		else if (name.includes(q)) contains.push(o);
	}
	return [...exact, ...starts, ...contains];
}
