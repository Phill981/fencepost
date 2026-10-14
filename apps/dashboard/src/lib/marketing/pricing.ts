/** Pricing data shared by the landing teaser and the full pricing page. */

export interface Tier {
	name: string;
	price: string;
	period: string;
	highlight: boolean;
	cta: string;
	features: string[];
}

export const TIERS: Tier[] = [
	{
		name: 'Free',
		price: '€0',
		period: '',
		highlight: false,
		cta: 'Start free',
		features: ['1 site', '500k decisions/mo', 'Monitor + block known AI crawlers', '7-day data']
	},
	{
		name: 'Starter',
		price: '€19',
		period: '/mo',
		highlight: false,
		cta: 'Get started',
		features: ['3 sites', '5M decisions/mo', 'All actions', 'Alerts', '30-day data']
	},
	{
		name: 'Growth',
		price: '€79',
		period: '/mo',
		highlight: true,
		cta: 'Start 14-day trial',
		features: [
			'10 sites',
			'30M decisions/mo',
			'Behavioural layer',
			'Client challenge',
			'Management API',
			'Slack alerts',
			'13-month rollups'
		]
	},
	{
		name: 'Scale',
		price: '€249',
		period: '/mo',
		highlight: false,
		cta: 'Get started',
		features: [
			'Unlimited sites',
			'150M decisions/mo',
			'Shared reputation',
			'Priority support',
			'DPA',
			'US PoP'
		]
	}
];

export const OVERAGE_NOTE =
	'Overage €1 per 100k decisions on paid tiers, with a spend cap you set. 14-day Growth trial on signup, no card.';

/** Feature-by-tier matrix for the comparison table. Order matches TIERS. */
export const COMPARISON: Array<{ label: string; values: [string, string, string, string] }> = [
	{ label: 'Sites', values: ['1', '3', '10', 'Unlimited'] },
	{ label: 'Decisions / month', values: ['500k', '5M', '30M', '150M'] },
	{
		label: 'Actions',
		values: ['Monitor + block known AI crawlers', 'All actions', 'All actions', 'All actions']
	},
	{ label: 'Data retention', values: ['7 days', '30 days', '30 days', '30 days'] },
	{ label: '13-month rollups', values: ['—', '—', '✓', '✓'] },
	{ label: 'Alerts', values: ['—', 'Email', 'Email + Slack', 'Email + Slack'] },
	{ label: 'Behavioural layer', values: ['—', '—', '✓', '✓'] },
	{ label: 'Client challenge', values: ['—', '—', '✓', '✓'] },
	{ label: 'Management API', values: ['—', '—', '✓', '✓'] },
	{ label: 'Shared reputation', values: ['—', '—', '—', '✓'] },
	{ label: 'Priority support', values: ['—', '—', '—', '✓'] },
	{ label: 'DPA', values: ['—', '—', '—', '✓'] },
	{ label: 'US PoP', values: ['—', '—', '—', '✓'] },
	{
		label: 'Overage',
		values: ['—', '€1 / 100k decisions', '€1 / 100k decisions', '€1 / 100k decisions']
	},
	{ label: 'Spend cap', values: ['n/a', 'You set it', 'You set it', 'You set it'] }
];

export interface FaqItem {
	q: string;
	a: string;
}

export const FAQ: FaqItem[] = [
	{
		q: 'What does this add to my latency?',
		a: 'Almost nothing. Decisions run against a local fast-path table; the network is only consulted for unknowns. p99 decision time is under 15 ms, with a hard 25 ms timeout — past it, the request is simply allowed through.'
	},
	{
		q: 'What happens if Fencepost is down?',
		a: 'Nothing. The middleware fails open: no verdict means no block, and your traffic flows as if we were not there. An outage on our side costs you observability, never uptime.'
	},
	{
		q: 'Do you proxy my traffic?',
		a: 'No. The middleware runs inside your application and sends request metadata only — never bodies, never responses. There is no DNS change and nothing of ours in your critical path.'
	},
	{
		q: 'How do you handle GDPR?',
		a: 'Fencepost acts as a processor, hosted in the EU. IP addresses are truncated before storage and raw data is kept for 30 days. A DPA is included on the Scale tier.'
	}
];
