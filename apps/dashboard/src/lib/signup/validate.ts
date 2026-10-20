/**
 * Field checks for the sign-up forms, mirroring the control plane
 * (services/signup.py) so the form can explain a problem before the server
 * refuses it. The server stays the authority; it answers with the same codes.
 */
import { checkVat, type VatResult } from './vat';

/** Throwaway-mail providers the control plane refuses (same list). */
export const DISPOSABLE_DOMAINS: ReadonlySet<string> = new Set(
	(
		'10minutemail.com 20minutemail.com 33mail.com anonbox.net burnermail.io discard.email ' +
		'dispostable.com emailondeck.com fakeinbox.com getairmail.com getnada.com guerrillamail.com ' +
		'guerrillamail.net guerrillamail.org guerrillamailblock.com harakirimail.com inboxkitten.com ' +
		'jetable.org mail.tm maildrop.cc mailcatch.com mailinator.com mailinator.net mailnesia.com ' +
		'mintemail.com moakt.com mohmal.com mytemp.email nada.email sharklasers.com spam4.me ' +
		'spambox.us spamgourmet.com temp-mail.io temp-mail.org tempail.com tempmail.dev tempmail.net ' +
		'tempmailo.com tempr.email throwawaymail.com trashmail.com trashmail.de trashmail.net ' +
		'yopmail.com yopmail.fr yopmail.net'
	).split(' ')
);

const LOCAL = /^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+$/;

/** ASCII (punycode) form of a host name; '' when it is not one. */
export function asciiHost(host: string): string {
	try {
		return new URL(`http://${host}`).hostname;
	} catch {
		return '';
	}
}

/** Trimmed, lower-cased, IDN domain as punycode — what the server stores. */
export function normalizeEmail(raw: string): string {
	const value = raw.trim();
	const at = value.lastIndexOf('@');
	if (at < 1) return value.toLowerCase();
	return `${value.slice(0, at).toLowerCase()}@${asciiHost(value.slice(at + 1)) || value.slice(at + 1).toLowerCase()}`;
}

export type EmailProblem = 'required' | 'invalid' | 'disposable';

export function emailProblem(raw: string, blockDisposable = true): EmailProblem | null {
	const value = raw.trim();
	if (!value) return 'required';
	const at = value.lastIndexOf('@');
	if (at < 1 || at === value.length - 1) return 'invalid';
	const local = value.slice(0, at);
	const domain = asciiHost(value.slice(at + 1));
	if (!LOCAL.test(local) || local.startsWith('.') || local.endsWith('.') || local.includes('..'))
		return 'invalid';
	if (!domain || !domain.includes('.') || domain.length > 253 || value.length > 320)
		return 'invalid';
	if (blockDisposable) {
		const hit = [...DISPOSABLE_DOMAINS].some((d) => domain === d || domain.endsWith(`.${d}`));
		if (hit) return 'disposable';
	}
	return null;
}

export function nameProblem(raw: string, max = 100): 'required' | 'long' | null {
	const value = raw.trim();
	if (!value) return 'required';
	return value.length > max ? 'long' : null;
}

/** The website as the server stores it (bare domain, punycode), or ''. */
export function websiteDomain(raw: string): string {
	const bare = raw
		.trim()
		.toLowerCase()
		.replace(/^[a-z][a-z0-9+.-]*:\/\//, '')
		.split(/[/?#]/)[0]
		.replace(/:\d+$/, '')
		.replace(/\.$/, '');
	if (!bare || /\s/.test(bare)) return '';
	const ascii = asciiHost(bare);
	return /^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}$/.test(ascii) ? ascii : '';
}

export function vatProblem(country: string, raw: string): VatResult {
	return checkVat(country, raw);
}
