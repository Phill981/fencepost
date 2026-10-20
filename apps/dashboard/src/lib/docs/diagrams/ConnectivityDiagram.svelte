<script lang="ts">
	/**
	 * "What talks to what": the hops between a visitor, the customer's app
	 * with the SDK, the decision API, the control plane, the dashboard and the
	 * stores. Drawn from services/decide/internal/api/api.go (routes),
	 * services/decide/internal/license (entitlements), apps/control main.py
	 * (routers, CORS) and sim/docker-compose.yml (lab ports). Colours are the
	 * design tokens, so the drawing follows the theme; `alt` is the accessible
	 * name and the page lists the same hops in words.
	 */
	import { t } from '$lib/i18n';

	let { alt }: { alt: string } = $props();

	const boxes = $derived([
		{
			id: 'visitor',
			x: 16,
			y: 16,
			w: 140,
			h: 58,
			title: t('docs.dia.visitor'),
			sub: t('docs.dia.browserOrBot')
		},
		{
			id: 'app',
			x: 210,
			y: 16,
			w: 190,
			h: 58,
			title: t('docs.dia.yourApp'),
			sub: t('docs.dia.holdsKey')
		},
		{
			id: 'spa',
			x: 560,
			y: 16,
			w: 184,
			h: 58,
			title: 'Dashboard SPA',
			sub: t('docs.dia.browserLab')
		},
		{
			id: 'decide',
			x: 180,
			y: 160,
			w: 240,
			h: 80,
			title: 'decide (Go)',
			sub: '/v1/decide · /v1/license',
			sub2: '/v1/tables · /v1/events · lab :8100'
		},
		{
			id: 'control',
			x: 520,
			y: 160,
			w: 224,
			h: 80,
			title: t('docs.dia.control'),
			sub: '/api/v1 · /auth · /internal/v1',
			sub2: '/docs (OpenAPI) · lab :8000'
		},
		{ id: 'redis', x: 16, y: 330, w: 112, h: 58, title: 'Redis', sub: t('docs.dia.counters') },
		{ id: 'kafka', x: 160, y: 330, w: 96, h: 58, title: 'Kafka', sub: 'fencepost.events' },
		{ id: 'scorer', x: 288, y: 330, w: 96, h: 58, title: 'scorer', sub: 'lab :9100' },
		{
			id: 'clickhouse',
			x: 416,
			y: 330,
			w: 128,
			h: 58,
			title: 'ClickHouse',
			sub: 'events · eu / us'
		},
		{
			id: 'postgres',
			x: 616,
			y: 330,
			w: 128,
			h: 58,
			title: 'Postgres',
			sub: t('docs.dia.orgsSitesKeys')
		}
	]);
</script>

<svg
	viewBox="0 0 760 450"
	role="img"
	aria-labelledby="cx-title cx-desc"
	xmlns="http://www.w3.org/2000/svg"
	class="cx"
>
	<title id="cx-title">{alt}</title>
	<desc id="cx-desc">
		Solid arrows are server-to-server calls that carry a secret; dashed arrows come from a browser.
		The visitor calls your app. Your app's SDK calls decide. Decide calls the control plane's
		internal API and writes to Redis, Kafka or ClickHouse; the scorer reads Kafka and writes
		ClickHouse and Redis. The dashboard calls the control plane, which reads Postgres and
		ClickHouse.
	</desc>
	<defs>
		<marker
			id="cx-arrow"
			viewBox="0 0 10 10"
			refX="9"
			refY="5"
			markerWidth="7"
			markerHeight="7"
			orient="auto-start-reverse"
		>
			<path d="M 0 0 L 10 5 L 0 10 z" class="head" />
		</marker>
	</defs>

	{#each boxes as b (b.id)}
		<g class="box">
			<rect x={b.x} y={b.y} width={b.w} height={b.h} rx="4" />
			<text x={b.x + b.w / 2} y={b.y + 22} class="title">{b.title}</text>
			<text x={b.x + b.w / 2} y={b.y + 40} class="sub">{b.sub}</text>
			{#if b.sub2}<text x={b.x + b.w / 2} y={b.y + 56} class="sub">{b.sub2}</text>{/if}
		</g>
	{/each}

	<!-- visitor → your app (plain web traffic, never through Fencepost) -->
	<path d="M 156 45 H 208" class="edge browser" />
	<text x="182" y="36" class="label">HTTP</text>

	<!-- your app → decide (secret key → JWT; decide, tables, events) -->
	<path d="M 305 74 V 158" class="edge" />
	<text x="312" y="100" class="label left">HTTPS :443</text>
	<text x="312" y="114" class="label left">{t('docs.dia.keyToJwt')}</text>
	<text x="312" y="128" class="label left">{t('docs.dia.decideBudget')}</text>

	<!-- dashboard → control (session cookie + CSRF, CORS) -->
	<path d="M 652 74 V 158" class="edge browser" />
	<text x="645" y="100" class="label right">/api/v1 · /auth</text>
	<text x="645" y="114" class="label right">cookie + X-CSRF-Token</text>
	<text x="645" y="128" class="label right">CORS origin</text>

	<!-- decide → control internal API -->
	<path d="M 422 200 H 518" class="edge" />
	<text x="470" y="190" class="label">/internal/v1</text>
	<text x="470" y="214" class="label">X-Internal-Token</text>

	<!-- decide → Redis (rate, behaviour, reputation reads) -->
	<path d="M 200 240 L 84 328" class="edge" />
	<text x="92" y="286" class="label">{t('docs.dia.redisBudget')}</text>

	<!-- decide → Kafka (events, EVENTS_SINK=kafka) -->
	<path d="M 258 240 L 214 328" class="edge" />
	<text x="276" y="290" class="label">events</text>

	<!-- decide → ClickHouse (events, EVENTS_SINK=clickhouse; ledger) -->
	<path d="M 360 240 L 460 328" class="edge" />
	<text x="472" y="286" class="label">events · ledger</text>

	<!-- Kafka → scorer → ClickHouse, scorer → Redis reputation -->
	<path d="M 258 359 H 286" class="edge" />
	<path d="M 386 359 H 414" class="edge" />
	<path d="M 336 390 V 420 H 72 V 390" class="edge" />
	<text x="204" y="414" class="label">{t('docs.dia.scorerWrites')}</text>

	<!-- control → ClickHouse (reads, per region) and Postgres -->
	<path d="M 580 242 L 500 328" class="edge" />
	<text x="565" y="290" class="label">{t('docs.dia.reads')}</text>
	<path d="M 680 242 V 328" class="edge" />

	<!-- legend -->
	<path d="M 470 418 H 510" class="edge nohead" />
	<text x="516" y="422" class="label left">{t('docs.dia.serverToServer')}</text>
	<path d="M 470 438 H 510" class="edge browser nohead" />
	<text x="516" y="442" class="label left">{t('docs.dia.fromBrowser')}</text>
</svg>

<style>
	.cx {
		font-family: var(--font-ui);
		font-size: 12px;
	}
	.box rect {
		fill: var(--bg-panel);
		stroke: var(--rule);
		stroke-width: 1;
	}
	.box text {
		fill: var(--ink);
		text-anchor: middle;
	}
	.box .title {
		font-weight: 600;
	}
	.box .sub {
		font-family: var(--font-mono);
		font-size: 10.5px;
		fill: var(--ink-2);
	}
	.edge {
		fill: none;
		stroke: var(--ink-2);
		stroke-width: 1.4;
		marker-end: url(#cx-arrow);
	}
	.edge.browser {
		stroke-dasharray: 5 4;
	}
	.edge.nohead {
		marker-end: none;
	}
	.head {
		fill: var(--ink-2);
	}
	.label {
		font-family: var(--font-mono);
		font-size: 10.5px;
		fill: var(--ink-2);
		text-anchor: middle;
	}
	.label.left {
		text-anchor: start;
	}
	.label.right {
		text-anchor: end;
	}
</style>
