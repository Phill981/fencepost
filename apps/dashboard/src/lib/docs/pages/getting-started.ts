import type { DocPage } from '../types';
import { NEXT_INSTALL, NEXT_MIDDLEWARE } from './nextjs';

export const gettingStarted: DocPage = {
	slug: 'getting-started',
	title: 'Getting started',
	group: 'Start here',
	lead: 'Install the middleware, watch your traffic in monitor mode, review what would have been blocked, then enforce — route by route.',
	sources: ['docs/build-plan.txt', 'packages/sdk-node/README.md', 'packages/sdk-python/README.md'],
	sections: [
		{
			heading: 'How Fencepost fits in',
			blocks: [
				{
					type: 'p',
					text: 'Fencepost is a hosted AI-scraper filtering service. A small open-source SDK runs inside your app, extracts a handful of request facts, asks the Fencepost decision API for a verdict (`allow`, `limit`, `cache`, `tarpit` or `block`) and enforces it. There is no CDN or DNS proxy: your traffic never routes through Fencepost, only request metadata does.'
				},
				{
					type: 'p',
					text: 'The default posture is **fail-open** and **monitor-first**: the SDK never throws on your request path, and a new site records what it would have done before it acts on anything.'
				}
			]
		},
		{
			heading: '1. Install and deploy in monitor mode',
			id: 'install',
			blocks: [
				{
					type: 'p',
					text: 'Install the package, set your secret key (`fp_live_…` or `fp_test_…`, server-side only) as `FENCEPOST_KEY`, and deploy with `mode: "monitor"`. The dashboard fills within minutes.'
				},
				{ type: 'code', lang: 'sh', code: NEXT_INSTALL },
				{ type: 'code', lang: 'ts', code: NEXT_MIDDLEWARE, title: 'middleware.ts' },
				{
					type: 'p',
					text: 'Not on Next.js? Use the [FastAPI / ASGI middleware](/docs/fastapi), the [Go middleware](/docs/go), the [Cloudflare Worker template](/docs/cloudflare-worker), or the core `createFencepost()` API from [the Node SDK](/docs/nextjs#core-api-any-node-server) in any Node server.'
				}
			]
		},
		{
			heading: '2. Monitor',
			id: 'monitor',
			blocks: [
				{
					type: 'p',
					text: 'In monitor mode the SDK records every verdict but **never enforces**: every request passes through to your app. The decision API also forces the HTTP status to 200 for monitor-mode decisions. Monitor is the default for the first 7 days of every site.'
				},
				{
					type: 'p',
					text: 'Before you deploy anything, you can get a first picture from an existing access log with the [offline log analyzer](/docs/cli).'
				}
			]
		},
		{
			heading: '3. Review',
			id: 'review',
			blocks: [
				{
					type: 'p',
					text: 'After a few days, review the "what would have been blocked" view in the dashboard and allowlist anything surprising. Verified search engines are allowed by default.'
				}
			]
		},
		{
			heading: '4. Enforce, route by route',
			id: 'enforce',
			blocks: [
				{
					type: 'list',
					ordered: true,
					items: [
						'Switch individual routes to enforce, starting with `/blog` or `/docs`. Watch the block-rate chart.',
						'Switch the site default to enforce.',
						'Optionally turn on the [client challenge](/docs/policies#client-challenge) for HTML routes.'
					]
				},
				{
					type: 'p',
					text: 'Mode can be set in the SDK config and per route in the site policy; see [Policies](/docs/policies#monitor-vs-enforce).'
				}
			]
		},
		{
			heading: 'Portfolio & site switching',
			id: 'sites',
			blocks: [
				{
					type: 'p',
					text: 'Each site has its own keys, policy and analytics. Every page of the dashboard shows one site at a time: pick it in the site switcher at the top of the sidebar. The choice is remembered in the browser, and every API call carries it as `?site=<id>`.'
				},
				{
					type: 'p',
					text: 'With several sites, the **Portfolio** page lists every site of your organisations on one screen: mode, requests, automated, blocked and verified shares (with their change against the previous window), trend, top family and alerts of the last 24 h. Click a row to open that site’s Overview. The same data is `GET /api/v1/portfolio`; see the [Management API](/docs/management-api#stats).'
				}
			]
		},
		{
			heading: 'Next steps',
			blocks: [
				{
					type: 'list',
					items: [
						'[How detection works](/docs/detection) — the scoring layers and score bands.',
						'[Policies](/docs/policies) — groups, actions, route rules and precedence.',
						'[Privacy & data](/docs/privacy) — what is stored and for how long.'
					]
				}
			]
		}
	]
};
