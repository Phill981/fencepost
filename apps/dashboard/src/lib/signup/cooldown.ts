/** Seconds until another link may be requested (the per-address limit is 5 per 15 min). */
export const RESEND_COOLDOWN_S = 30;

export function secondsLeft(sentAt: number, now: number, cooldown = RESEND_COOLDOWN_S): number {
	return Math.max(0, Math.ceil((sentAt + cooldown * 1000 - now) / 1000));
}
