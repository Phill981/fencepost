/**
 * One switch that pauses every looping animation on the marketing pages
 * (globe, marquee, verdict feed, policy flip) — WCAG 2.2.2 "Pause, Stop,
 * Hide". prefers-reduced-motion still wins on its own; this is for everyone
 * else. Canvas and timer code listen to MOTION_EVENT.
 */
export const MOTION_EVENT = 'fencepost:motion';

export const motion = $state<{ paused: boolean }>({ paused: false });

export function setMotionPaused(paused: boolean) {
	motion.paused = paused;
	if (typeof window !== 'undefined') window.dispatchEvent(new CustomEvent(MOTION_EVENT));
}
