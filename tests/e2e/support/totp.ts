/** RFC 6238 TOTP (SHA-1, 30 s, 6 digits), as authenticator apps compute it. */
import { createHmac } from 'node:crypto';

function base32(secret: string): Buffer {
	const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
	let bits = '';
	for (const ch of secret.replace(/=+$/, '').toUpperCase()) {
		const v = alphabet.indexOf(ch);
		if (v < 0) throw new Error(`not base32: ${ch}`);
		bits += v.toString(2).padStart(5, '0');
	}
	const bytes = [];
	for (let i = 0; i + 8 <= bits.length; i += 8) bytes.push(parseInt(bits.slice(i, i + 8), 2));
	return Buffer.from(bytes);
}

export function totp(secret: string, at = Date.now(), step = 0): string {
	const counter = Math.floor(at / 1000 / 30) + step;
	const msg = Buffer.alloc(8);
	msg.writeBigUInt64BE(BigInt(counter));
	const mac = createHmac('sha1', base32(secret)).update(msg).digest();
	const offset = mac[mac.length - 1] & 0xf;
	const value = (mac.readUInt32BE(offset) & 0x7fffffff) % 1_000_000;
	return String(value).padStart(6, '0');
}
