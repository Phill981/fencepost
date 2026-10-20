/**
 * VAT ID formats per country, mirrored from the control plane's
 * services/signup.py: a format check only (VIES is never called). The country
 * prefix may be left out; Greece's prefix is EL.
 */

interface VatFormat {
	prefix: string;
	body: string;
	/** Shown as the field's placeholder and hint. */
	example: string;
}

const FORMATS: Record<string, VatFormat> = {
	AT: { prefix: 'ATU', body: '\\d{8}', example: 'ATU12345678' },
	BE: { prefix: 'BE', body: '[01]\\d{9}', example: 'BE0123456789' },
	BG: { prefix: 'BG', body: '\\d{9,10}', example: 'BG123456789' },
	CY: { prefix: 'CY', body: '\\d{8}[A-Z]', example: 'CY12345678X' },
	CZ: { prefix: 'CZ', body: '\\d{8,10}', example: 'CZ12345678' },
	DE: { prefix: 'DE', body: '\\d{9}', example: 'DE123456789' },
	DK: { prefix: 'DK', body: '\\d{8}', example: 'DK12345678' },
	EE: { prefix: 'EE', body: '\\d{9}', example: 'EE123456789' },
	GR: { prefix: 'EL', body: '\\d{9}', example: 'EL123456789' },
	ES: { prefix: 'ES', body: '[A-Z0-9]\\d{7}[A-Z0-9]', example: 'ESX1234567X' },
	FI: { prefix: 'FI', body: '\\d{8}', example: 'FI12345678' },
	FR: { prefix: 'FR', body: '[A-HJ-NP-Z0-9]{2}\\d{9}', example: 'FRXX123456789' },
	HR: { prefix: 'HR', body: '\\d{11}', example: 'HR12345678901' },
	HU: { prefix: 'HU', body: '\\d{8}', example: 'HU12345678' },
	IE: { prefix: 'IE', body: '\\d{7}[A-W][A-I]?|\\d[A-Z+*]\\d{5}[A-W]', example: 'IE1234567WA' },
	IT: { prefix: 'IT', body: '\\d{11}', example: 'IT12345678901' },
	LT: { prefix: 'LT', body: '\\d{9}|\\d{12}', example: 'LT123456789' },
	LU: { prefix: 'LU', body: '\\d{8}', example: 'LU12345678' },
	LV: { prefix: 'LV', body: '\\d{11}', example: 'LV12345678901' },
	MT: { prefix: 'MT', body: '\\d{8}', example: 'MT12345678' },
	NL: { prefix: 'NL', body: '\\d{9}B\\d{2}', example: 'NL123456789B01' },
	PL: { prefix: 'PL', body: '\\d{10}', example: 'PL1234567890' },
	PT: { prefix: 'PT', body: '\\d{9}', example: 'PT123456789' },
	RO: { prefix: 'RO', body: '\\d{2,10}', example: 'RO1234567890' },
	SE: { prefix: 'SE', body: '\\d{10}01', example: 'SE123456789001' },
	SI: { prefix: 'SI', body: '\\d{8}', example: 'SI12345678' },
	SK: { prefix: 'SK', body: '\\d{10}', example: 'SK1234567890' },
	GB: { prefix: 'GB', body: '\\d{9}|\\d{12}|GD\\d{3}|HA\\d{3}', example: 'GB123456789' },
	CH: { prefix: 'CHE', body: '\\d{9}(?:MWST|TVA|IVA)?', example: 'CHE123456789' },
	NO: { prefix: 'NO', body: '\\d{9}(?:MVA)?', example: 'NO123456789' }
};

const PREFIXES = new Set(Object.values(FORMATS).map((f) => f.prefix.slice(0, 2)));

export type VatResult =
	| { ok: true; value: string | null }
	| { ok: false; reason: 'format' | 'other_country' | 'unsupported' };

/** Countries with a VAT field (EU plus GB, CH, NO). */
export function hasVat(country: string): boolean {
	return country in FORMATS;
}

export function vatExample(country: string): string {
	return FORMATS[country]?.example ?? '';
}

/** Canonical VAT ID (prefix + number) or why it does not fit the country. */
export function checkVat(country: string, raw: string): VatResult {
	let value = raw.replace(/[\s.-]/g, '').toUpperCase();
	if (!value) return { ok: true, value: null };
	const f = FORMATS[country];
	if (!f) return { ok: false, reason: 'unsupported' };
	if (!value.startsWith(f.prefix)) {
		const head = value.slice(0, 2);
		if (PREFIXES.has(head) && !f.prefix.startsWith(head)) {
			return { ok: false, reason: 'other_country' };
		}
		const short = f.prefix.slice(2);
		value = f.prefix + (short && value.startsWith(short) ? value.slice(short.length) : value);
	}
	return new RegExp(`^${f.prefix}(?:${f.body})$`).test(value)
		? { ok: true, value }
		: { ok: false, reason: 'format' };
}
