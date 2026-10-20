/**
 * The console emailer's outbox (FENCEPOST_EMAIL_OUTBOX_DIR): every email the
 * control plane would have sent is saved there as HTML. Nothing is sent.
 */
import { expect } from '@playwright/test';
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { OUTBOX } from './env';

/** HTML of every saved email of `server` ('control' | 'split') containing all of `needles`. */
export function emailsContaining(needles: string[], server = 'control'): string[] {
	const dir = join(OUTBOX, server);
	if (!existsSync(dir)) return [];
	return readdirSync(dir)
		.sort()
		.map((f) => readFileSync(join(dir, f), 'utf8'))
		.filter((html) => needles.every((n) => html.includes(n)));
}

/** Wait for an email containing `needles` and return the first match of `pattern` in it. */
export async function linkFromEmail(needles: string[], pattern: RegExp): Promise<string> {
	let found = '';
	await expect
		.poll(
			() => {
				const html = emailsContaining(needles).at(-1);
				found = html?.match(pattern)?.[0] ?? '';
				return found;
			},
			{ message: `email with ${needles.join(', ')} and ${pattern}` }
		)
		.not.toBe('');
	return found;
}
