/**
 * A session's device from its User-Agent: browser family and OS family only
 * (no versions), which is all the session list needs to tell devices apart.
 * Order matters: Edge and Opera also claim Chrome, Chrome also claims Safari.
 */

export interface Device {
	browser: string | null;
	os: string | null;
}

const BROWSERS: [RegExp, string][] = [
	[/\bEdg(e|A|iOS)?\//, 'Edge'],
	[/\b(OPR|Opera)\//, 'Opera'],
	[/\bSamsungBrowser\//, 'Samsung Internet'],
	[/\b(Firefox|FxiOS)\//, 'Firefox'],
	[/\b(Chrome|CriOS|Chromium)\//, 'Chrome'],
	[/\bVersion\/[\d.]+.*\bSafari\//, 'Safari'],
	[/\bcurl\//, 'curl'],
	[/\bpython-(requests|httpx)\//, 'Python'],
	[/\bHeadlessChrome\//, 'Chrome']
];

const SYSTEMS: [RegExp, string][] = [
	[/\b(iPhone|iPad|iPod)\b/, 'iOS'],
	[/\bAndroid\b/, 'Android'],
	[/\bCrOS\b/, 'ChromeOS'],
	[/\bWindows\b/, 'Windows'],
	[/\bMac OS X\b|\bMacintosh\b/, 'macOS'],
	[/\bLinux\b/, 'Linux']
];

export function parseDevice(ua: string | null | undefined): Device {
	const s = ua ?? '';
	const browser = BROWSERS.find(([re]) => re.test(s))?.[1] ?? null;
	const os = SYSTEMS.find(([re]) => re.test(s))?.[1] ?? null;
	return { browser, os };
}
