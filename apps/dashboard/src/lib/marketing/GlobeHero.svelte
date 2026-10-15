<script lang="ts">
	import { onMount } from 'svelte';
	import { onSchemeChange } from '$lib/theme.svelte';
	import {
		HUBS,
		angleBetween,
		arcPoint,
		isOccluded,
		isVisible,
		paneIndexFor,
		projectOrthographic,
		rotateY,
		sphericalToCartesian,
		tessellate,
		type Pane,
		type Vec3
	} from './globe';

	// One revolution per minute keeps the globe clearly alive but unhurried.
	const REV_MS = 60_000;
	const PULSE_MS = 320;
	const GLOW_MS = 450;
	const LAT_BANDS = 9;
	const LON_BANDS = 18;
	// A few packets wear their name; the metaphor stays literal, not dramatic.
	const LABELS = ['GPTBot', 'ClaudeBot', 'Bytespider', 'curl', 'CCBot', 'python-requests'];

	type Verdict = 'pass' | 'warn' | 'block';

	interface Signal {
		from: number; // hub index
		to: number;
		lift: number;
		t0: number; // animation-clock ms
		dur: number;
		verdict: Verdict;
		label: string | null;
		phase: 'flying' | 'arrive' | 'done';
		arriveT0: number;
	}

	let canvas: HTMLCanvasElement;

	onMount(() => {
		const ctx = canvas.getContext('2d');
		if (!ctx) return;

		// Colors come from the design tokens so the globe stays in scheme. They are
		// re-read whenever the theme changes (toggle or OS switch), so the canvas
		// follows light/dark like everything else.
		let rule = '';
		let panelFill = '';
		let accent = '';
		let warn = '';
		let block = '';
		let ink2 = '';
		let monoFont = 'monospace';
		const colorFor: Record<Verdict, string> = { pass: '', warn: '', block: '' };
		const readTokens = () => {
			const styles = getComputedStyle(canvas);
			const token = (name: string) => styles.getPropertyValue(name).trim();
			rule = token('--rule');
			panelFill = token('--bg-panel');
			accent = token('--accent');
			warn = token('--warn');
			block = token('--block');
			ink2 = token('--ink-2');
			monoFont = token('--font-mono') || 'monospace';
			colorFor.pass = accent;
			colorFor.warn = warn;
			colorFor.block = block;
		};
		readTokens();

		const hexToRgba = (hex: string, alpha: number): string => {
			const m = /^#?([0-9a-f]{6})$/i.exec(hex);
			if (!m) return hex;
			const n = parseInt(m[1], 16);
			return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
		};

		const panes: Pane[] = tessellate(LAT_BANDS, LON_BANDS);
		const hubPoints: Vec3[] = HUBS.map((h) => sphericalToCartesian(h.lat, h.lon));
		const hubGlow: number[] = HUBS.map(() => -Infinity); // last departure/arrival
		const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');

		let cssW = 0;
		let cssH = 0;
		const resize = () => {
			const dpr = window.devicePixelRatio || 1;
			const rect = canvas.getBoundingClientRect();
			cssW = rect.width;
			cssH = rect.height;
			canvas.width = Math.max(1, Math.round(cssW * dpr));
			canvas.height = Math.max(1, Math.round(cssH * dpr));
			ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
		};

		const geometry = () => {
			// Leave headroom for lifted arcs: sphere radius well inside the canvas.
			const r = Math.min(cssW, cssH) * 0.33;
			return { r, cx: cssW / 2, cy: cssH / 2 };
		};

		// ------------------------------------------------------------------
		// Globe + hubs
		// ------------------------------------------------------------------
		const panePath = (pane: Pane, rotation: number, r: number, cx: number, cy: number) => {
			ctx.beginPath();
			pane.corners.forEach((corner, i) => {
				const q = projectOrthographic(rotateY(corner, rotation), r, cx, cy);
				if (i === 0) ctx.moveTo(q.x, q.y);
				else ctx.lineTo(q.x, q.y);
			});
			ctx.closePath();
		};

		const drawGlobe = (rotation: number) => {
			const { r, cx, cy } = geometry();
			ctx.lineWidth = 1;
			ctx.strokeStyle = rule;
			ctx.beginPath();
			ctx.arc(cx, cy, r, 0, Math.PI * 2);
			ctx.stroke();

			for (const pane of panes) {
				if (!isVisible(rotateY(pane.center, rotation), 0.02)) continue;
				panePath(pane, rotation, r, cx, cy);
				if (pane.shaded) {
					ctx.fillStyle = hexToRgba(panelFill, 0.55);
					ctx.fill();
				}
				ctx.stroke();
			}
		};

		const drawHubs = (rotation: number, clock: number) => {
			const { r, cx, cy } = geometry();
			for (let i = 0; i < hubPoints.length; i++) {
				const p = rotateY(hubPoints[i], rotation);
				if (!isVisible(p, 0.02)) continue; // back hemisphere: hidden
				const q = projectOrthographic(p, r, cx, cy);
				const glow = Math.max(0, 1 - (clock - hubGlow[i]) / GLOW_MS);
				// Dim toward the rim; brighten briefly on departure/arrival.
				const alpha = Math.min(1, 0.35 + p.z * 0.4 + glow * 0.5);
				ctx.fillStyle = hexToRgba(ink2, alpha);
				ctx.beginPath();
				ctx.arc(q.x, q.y, 2.2 + glow, 0, Math.PI * 2);
				ctx.fill();
			}
		};

		/** Brief tint of one fence pane — a blocked packet stops at the fence. */
		const flashPane = (idx: number, rotation: number, color: string, u: number) => {
			const { r, cx, cy } = geometry();
			const pane = panes[idx];
			if (!pane || !isVisible(rotateY(pane.center, rotation), 0)) return;
			const fade = 1 - u;
			panePath(pane, rotation, r, cx, cy);
			ctx.fillStyle = hexToRgba(color, 0.18 * fade);
			ctx.fill();
			ctx.strokeStyle = hexToRgba(color, 0.7 * fade);
			ctx.lineWidth = 1;
			ctx.stroke();
			const q = projectOrthographic(rotateY(pane.center, rotation), r, cx, cy);
			ctx.fillStyle = hexToRgba(color, 0.85 * fade);
			ctx.font = `10px ${monoFont}`;
			ctx.textAlign = 'center';
			ctx.textBaseline = 'middle';
			ctx.fillText('×', q.x, q.y);
		};

		// ------------------------------------------------------------------
		// Signals: packet tracers on raised great-circle arcs, hub to hub.
		// ------------------------------------------------------------------
		let signals: Signal[] = [];
		let nextSpawnAt = 0;
		let targetCount = 5;

		const pickVerdict = (): Verdict => {
			const x = Math.random();
			if (x < 0.6) return 'pass';
			if (x < 0.8) return 'warn';
			return 'block';
		};

		const spawn = (clock: number) => {
			const from = Math.floor(Math.random() * HUBS.length);
			let to = Math.floor(Math.random() * (HUBS.length - 1));
			if (to >= from) to += 1;
			const span = angleBetween(hubPoints[from], hubPoints[to]);
			signals.push({
				from,
				to,
				lift: 0.1 + 0.22 * (span / Math.PI),
				t0: clock,
				dur: 2200 + Math.random() * 2300, // varied speeds
				verdict: pickVerdict(),
				label: Math.random() < 0.25 ? LABELS[Math.floor(Math.random() * LABELS.length)] : null,
				phase: 'flying',
				arriveT0: 0
			});
			hubGlow[from] = clock;
		};

		/** Sample a signal's arc at parameter t, rotated into view space. */
		const samplePoint = (s: Signal, t: number, rotation: number): Vec3 =>
			rotateY(arcPoint(hubPoints[s.from], hubPoints[s.to], t, s.lift), rotation);

		/** Thin 2px tracer dash with a short fading tail; occluded parts hidden. */
		const drawTracer = (s: Signal, t: number, rotation: number) => {
			const { r, cx, cy } = geometry();
			const color = colorFor[s.verdict];
			ctx.lineWidth = 2;
			ctx.lineCap = 'round';
			const span = 0.025;
			for (let k = 0; k < 4; k++) {
				const ta = t - k * span;
				const tb = t - (k + 1) * span;
				if (tb <= 0) break;
				const pa = samplePoint(s, ta, rotation);
				const pb = samplePoint(s, tb, rotation);
				if (isOccluded(pa) || isOccluded(pb)) continue;
				const qa = projectOrthographic(pa, r, cx, cy);
				const qb = projectOrthographic(pb, r, cx, cy);
				ctx.strokeStyle = hexToRgba(color, 0.55 - k * 0.13);
				ctx.beginPath();
				ctx.moveTo(qb.x, qb.y);
				ctx.lineTo(qa.x, qa.y);
				ctx.stroke();
			}
			ctx.lineWidth = 1;
			if (s.label && t > 0.15 && t < 0.8) {
				const head = samplePoint(s, t, rotation);
				if (!isOccluded(head)) {
					const q = projectOrthographic(head, r, cx, cy);
					ctx.fillStyle = hexToRgba(ink2, 0.65);
					ctx.font = `9px ${monoFont}`;
					ctx.textAlign = 'left';
					ctx.textBaseline = 'bottom';
					ctx.fillText(s.label, q.x + 6, q.y - 4);
				}
			}
		};

		const drawSignals = (clock: number, rotation: number) => {
			const { r, cx, cy } = geometry();

			signals = signals.filter((s) => s.phase !== 'done');
			if (signals.length < targetCount && clock >= nextSpawnAt) {
				spawn(clock);
				nextSpawnAt = clock + 350 + Math.random() * 750; // staggered departures
				if (Math.random() < 0.2) targetCount = 4 + Math.floor(Math.random() * 4); // 4–7
			}

			for (const s of signals) {
				// Blocked packets stop just short of the destination fence.
				const tEnd = s.verdict === 'block' ? 0.94 : 1;
				if (s.phase === 'flying') {
					const t = (clock - s.t0) / s.dur;
					if (t >= tEnd) {
						s.phase = 'arrive';
						s.arriveT0 = clock;
						if (s.verdict !== 'block') hubGlow[s.to] = clock;
						continue;
					}
					drawTracer(s, t, rotation);
				} else if (s.phase === 'arrive') {
					const u = (clock - s.arriveT0) / PULSE_MS;
					if (u >= 1) {
						s.phase = 'done';
						continue;
					}
					if (s.verdict === 'block') {
						// The fence pane in front of the destination takes the hit.
						const hub = HUBS[s.to];
						flashPane(paneIndexFor(hub.lat, hub.lon, LAT_BANDS, LON_BANDS), rotation, block, u);
					} else {
						// Soft pulse at the destination hub in the signal's color.
						const p = rotateY(hubPoints[s.to], rotation);
						if (isOccluded(p)) continue;
						const q = projectOrthographic(p, r, cx, cy);
						ctx.strokeStyle = hexToRgba(colorFor[s.verdict], 0.5 * (1 - u));
						ctx.lineWidth = 1.5;
						ctx.beginPath();
						ctx.arc(q.x, q.y, 2.5 + u * 7, 0, Math.PI * 2);
						ctx.stroke();
						ctx.lineWidth = 1;
					}
				}
			}
		};

		// ------------------------------------------------------------------
		// Static fallback for prefers-reduced-motion
		// ------------------------------------------------------------------
		const drawStaticArc = (from: number, to: number, verdict: Verdict, rotation: number) => {
			const { r, cx, cy } = geometry();
			const span = angleBetween(hubPoints[from], hubPoints[to]);
			const lift = 0.1 + 0.22 * (span / Math.PI);
			ctx.strokeStyle = hexToRgba(colorFor[verdict], 0.5);
			ctx.lineWidth = 1.5;
			let drawing = false;
			ctx.beginPath();
			for (let t = 0; t <= 1.0001; t += 0.04) {
				const p = rotateY(arcPoint(hubPoints[from], hubPoints[to], t, lift), rotation);
				if (isOccluded(p)) {
					drawing = false;
					continue;
				}
				const q = projectOrthographic(p, r, cx, cy);
				if (!drawing) {
					ctx.moveTo(q.x, q.y);
					drawing = true;
				} else ctx.lineTo(q.x, q.y);
			}
			ctx.stroke();
			ctx.lineWidth = 1;
		};

		const drawStatic = () => {
			resize();
			ctx.clearRect(0, 0, cssW, cssH);
			const rotation = 0.5;
			drawGlobe(rotation);
			drawHubs(rotation, 0);
			// A few arcs frozen in place — same vocabulary, no motion.
			drawStaticArc(0, 4, 'pass', rotation); // Vienna → New York
			drawStaticArc(8, 1, 'warn', rotation); // Tokyo → Frankfurt
			drawStaticArc(5, 2, 'block', rotation); // San Francisco → London
		};

		// ------------------------------------------------------------------
		// Loop, pausing offscreen / on a hidden tab
		// ------------------------------------------------------------------
		let raf = 0;
		let running = false;
		let onscreen = true;
		let clock = 0; // accumulated animation time, immune to pauses
		let lastNow = 0;

		const frame = (now: number) => {
			clock += Math.min(now - lastNow, 100); // cap jumps after a stall
			lastNow = now;
			resizeIfNeeded();
			ctx.clearRect(0, 0, cssW, cssH);
			const rotation = ((clock % REV_MS) / REV_MS) * Math.PI * 2;
			drawGlobe(rotation);
			drawHubs(rotation, clock);
			drawSignals(clock, rotation);
			raf = requestAnimationFrame(frame);
		};

		let lastRectW = 0;
		const resizeIfNeeded = () => {
			const w = canvas.getBoundingClientRect().width;
			if (w !== lastRectW) {
				lastRectW = w;
				resize();
			}
		};

		const syncRunning = () => {
			const shouldRun = onscreen && !document.hidden && !reducedMotion.matches;
			if (shouldRun && !running) {
				running = true;
				lastNow = performance.now();
				raf = requestAnimationFrame(frame);
			} else if (!shouldRun && running) {
				running = false;
				cancelAnimationFrame(raf);
				if (reducedMotion.matches) drawStatic();
			}
		};

		const io = new IntersectionObserver(
			(entries) => {
				onscreen = entries[0]?.isIntersecting ?? true;
				syncRunning();
			},
			{ threshold: 0.05 }
		);
		io.observe(canvas);

		const onVisibility = () => syncRunning();
		document.addEventListener('visibilitychange', onVisibility);

		const onMotionPref = () => {
			syncRunning();
			if (reducedMotion.matches) drawStatic();
		};
		reducedMotion.addEventListener('change', onMotionPref);

		// Theme switch: getComputedStyle sees the new tokens once the attribute /
		// media query has applied; the static frame needs an explicit redraw.
		const offScheme = onSchemeChange(() => {
			readTokens();
			if (reducedMotion.matches) drawStatic();
		});

		resize();
		if (reducedMotion.matches) drawStatic();
		else syncRunning();

		return () => {
			offScheme();
			cancelAnimationFrame(raf);
			io.disconnect();
			document.removeEventListener('visibilitychange', onVisibility);
			reducedMotion.removeEventListener('change', onMotionPref);
		};
	});
</script>

<!-- role="img" + aria-label is the recommended pattern for a non-interactive
     canvas graphic; Svelte's heuristic treats canvas as interactive. -->
<!-- svelte-ignore a11y_no_interactive_element_to_noninteractive_role -->
<canvas
	bind:this={canvas}
	role="img"
	aria-label="A wireframe globe with small hub dots at world cities. Requests travel between hubs along raised arcs, colored green when allowed, amber when rate-limited and red when blocked; blocked ones stop just short while a fence pane briefly tints red."
></canvas>

<style>
	canvas {
		display: block;
		width: 100%;
		height: 100%;
	}
</style>
