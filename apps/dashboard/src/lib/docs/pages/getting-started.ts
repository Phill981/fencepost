import type { DocPage } from '../types';
import { NEXT_INSTALL, NEXT_MIDDLEWARE } from './nextjs';

export const gettingStarted: DocPage = {
	slug: 'getting-started',
	title: 'Getting started',
	group: 'Start here',
	lead: 'Install the middleware, watch your traffic in monitor mode, review what would have been blocked, then enforce — route by route.',
	sources: [
		'docs/build-plan.txt',
		'packages/sdk-node/README.md',
		'packages/sdk-python/README.md',
		'packages/sdk-ruby/README.md',
		'packages/sdk-php/README.md'
	],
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
					text: 'Install the package, set your secret key (`fp_live_…` or `fp_test_…`, server-side only) as `FENCEPOST_KEY`, and deploy with `mode: "monitor"`. You will not need to redeploy to enforce: enforcement is flipped in the dashboard. The dashboard fills within minutes.'
				},
				{ type: 'code', lang: 'sh', code: NEXT_INSTALL },
				{ type: 'code', lang: 'ts', code: NEXT_MIDDLEWARE, title: 'middleware.ts' },
				{
					type: 'p',
					text: 'Not on Next.js? Use the [FastAPI / ASGI middleware](/docs/fastapi), the [Go middleware](/docs/go), the [Ruby (Rack) middleware](/docs/ruby), the [PHP (PSR-15) middleware](/docs/php), the [Cloudflare Worker template](/docs/cloudflare-worker), or the core `createFencepost()` API from [the Node SDK](/docs/nextjs#core-api-any-node-server) in any Node server.'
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
						'In the dashboard, switch individual routes to enforce, starting with `/blog` or `/docs`. No redeploy: the SDK follows the route’s mode within about two minutes (policy compile plus the SDK’s 60-second verdict cache). Watch the block-rate chart.',
						'Switch the site default to enforce.',
						'Optionally turn on the [client challenge](/docs/policies#client-challenge) for HTML routes.'
					]
				},
				{
					type: 'p',
					text: 'The site policy’s mode, per route or the site default, is what the SDK follows; the SDK’s `mode` option is only the default for decisions made without the API (fast-path, fail-open). See [Policies](/docs/policies#monitor-vs-enforce).'
				},
				{
					type: 'note',
					tone: 'warn',
					text: 'Something wrong? Set the route back to monitor in the dashboard. In an emergency, set `FENCEPOST_MODE=off` (wired to the SDK’s `mode` option) and redeploy or restart: the SDK then does nothing at all and every request passes straight through.'
				}
			]
		},
		{
			heading: 'Verify your install with the testbed',
			id: 'testbed',
			blocks: [
				{
					type: 'p',
					text: '`apps/testbed` in the repository is a small Next.js site with the middleware installed that shows every step live: whether the SDK is licensed, whether it reaches the decision API and the control plane, what each request got as a verdict and why, whether events arrive in the dashboard, and whether a monitor → enforce flip propagates. Point it at your deployment with `FENCEPOST_KEY`, `FENCEPOST_API` and `FENCEPOST_CONTROL_URL` (plus a management token for the event round-trip check), open the console at `/`, press the simulated-visitor buttons — human browser, GPTBot, spoofed GPTBot, `python-requests`, a 50-request burst, a honeypot hit — and watch the decisions table fill. `/troubleshoot` runs the checks one by one and names the fix for each failure.'
				},
				{
					type: 'note',
					text: 'In the sim lab the testbed runs as the `testbed` service at http://localhost:8090 against the Demo Site. Its simulated visitors set `X-Forwarded-For`, which the SDK trusts when the platform gives it no socket address, so a “verified GPTBot” from the lab’s fixture range is real for the SDK and the decision API, but says nothing about your proxy chain. The testbed’s README has the full “what each light means” table.'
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
			heading: 'Testbed',
			id: 'testbed',
			blocks: [
				{
					type: 'p',
					text: 'The testbed app (`apps/testbed`) is a sample app with the SDK built in, for walking the steps above against a real decision API. The hops behind it and a `curl` checklist are in [Connectivity & API](/docs/connectivity#verify).'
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
