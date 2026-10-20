/** IANA time zones for the Settings select, grouped by their area. */

const FALLBACK = [
	'UTC',
	'Europe/Berlin',
	'Europe/Vienna',
	'Europe/Zurich',
	'Europe/London',
	'Europe/Paris',
	'America/New_York',
	'America/Los_Angeles',
	'Asia/Tokyo',
	'Australia/Sydney'
];

/** Every zone this browser knows ("UTC" first); a short list where Intl cannot list them. */
export function allZones(): string[] {
	let zones: string[] = [];
	try {
		const intl = Intl as unknown as { supportedValuesOf?: (key: string) => string[] };
		zones = intl.supportedValuesOf?.('timeZone') ?? [];
	} catch {
		zones = [];
	}
	if (zones.length === 0) zones = FALLBACK.slice(1);
	return ['UTC', ...zones.filter((z) => z !== 'UTC')];
}

/** The browser's own zone, or UTC when it does not say. */
export function browserZone(): string {
	try {
		return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
	} catch {
		return 'UTC';
	}
}

/** Zones grouped by area ("Europe", "America", …; "UTC" and other single names under ""). */
export function groupZones(zones: string[]): { area: string; zones: string[] }[] {
	const groups = new Map<string, string[]>();
	for (const z of zones) {
		const area = z.includes('/') ? z.split('/')[0] : '';
		if (!groups.has(area)) groups.set(area, []);
		groups.get(area)!.push(z);
	}
	return [...groups.entries()].map(([area, list]) => ({ area, zones: list }));
}

/** "Europe/Vienna" → "Vienna", "America/Argentina/Buenos_Aires" → "Argentina / Buenos Aires". */
export function zoneLabel(zone: string): string {
	const rest = zone.includes('/') ? zone.split('/').slice(1).join(' / ') : zone;
	return rest.replace(/_/g, ' ');
}

/** The zone's current UTC offset, "UTC+02:00"; '' when the browser cannot tell. */
export function zoneOffset(zone: string, at: Date = new Date()): string {
	try {
		const part = new Intl.DateTimeFormat('en-US', {
			timeZone: zone,
			timeZoneName: 'longOffset'
		})
			.formatToParts(at)
			.find((p) => p.type === 'timeZoneName')?.value;
		if (!part) return '';
		return part === 'GMT' ? 'UTC+00:00' : part.replace('GMT', 'UTC');
	} catch {
		return '';
	}
}
