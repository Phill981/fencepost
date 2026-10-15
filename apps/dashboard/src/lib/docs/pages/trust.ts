import type { DocPage } from '../types';

// Summary of docs/security/*.md and docs/legal/dpa-template.md. Keep claims
// here traceable to code (the sources below) or marked as planned.

export const trust: DocPage = {
	slug: 'trust',
	title: 'Trust & security',
	group: 'Concepts',
	lead: 'How Fencepost protects your data, what is in place today, what is not yet, and how to get the DPA. Fencepost holds no SOC 2 report or other certification.',
	sources: [
		'docs/security/security-overview.md',
		'docs/security/access-control.md',
		'docs/security/incident-response.md',
		'docs/security/vulnerability-management.md',
		'docs/security/business-continuity.md',
		'docs/security/gap-analysis.md',
		'docs/legal/dpa-template.md',
		'services/decide/internal/events/normalize.go',
		'apps/control/src/fencepost_control/api/deps.py',
		'apps/control/src/fencepost_control/api/keys.py',
		'apps/control/src/fencepost_control/services/security.py'
	],
	sections: [
		{
			heading: 'How to read this page',
			blocks: [
				{
					type: 'p',
					text: 'The security documents follow the structure of the SOC 2 trust criteria (security, availability, confidentiality, privacy) without claiming certification. Every statement in them either names the file that implements it, or is marked as a policy (a process, not enforced by code) or a plan (not in place yet).'
				},
				{
					type: 'p',
					text: 'The full documents live in the Fencepost repository under `docs/security/` and `docs/legal/`. The repository is private: they are **available on request**.'
				}
			]
		},
		{
			heading: 'Data minimisation',
			id: 'data',
			blocks: [
				{
					type: 'list',
					items: [
						'Metadata only: your traffic never routes through Fencepost. The SDK sends IP, User-Agent, a few headers, path without query and method — no bodies, no cookies other than the Fencepost token, no auth headers.',
						'At ingest the decision API reduces the IP to its /24 or /48 prefix and the User-Agent to a 64-bit hash, before the row is queued. The raw values never reach the analytics store.',
						'Every event is pinned to the site of the license that posted it, so one site’s key cannot write into another site’s analytics.',
						'Raw events expire after 30 days. Details in [Privacy & data](/docs/privacy#retention).'
					]
				}
			]
		},
		{
			heading: 'Access control',
			id: 'access',
			blocks: [
				{
					type: 'list',
					items: [
						'Roles per organisation: `owner`, `admin`, `member`, checked on every request. Keys, members and management tokens need `admin`; deleting a site needs `owner`.',
						'SDK keys, management tokens and public-report share tokens are stored only as SHA-256 hashes and shown once.',
						'Key rotation keeps the old key valid for an overlap window (24 h by default) so deployments roll without downtime; revocation is immediate.',
						'Management tokens are scoped to one organisation. An audit log records key, token, member and site changes with actor and diff.',
						'Sign-in by single-use email link (15 minutes) or GitHub OAuth, with an optional TOTP second factor. Sessions are stored server-side and end at logout (also for a copied cookie); cookies are `HttpOnly`, `SameSite=Lax`, `Secure` in production. State-changing requests need a CSRF token; sign-in and the API are rate limited. Management tokens expire (90 days by default). No SSO yet.',
						'Deleting a site removes its records and its analytics rows in its own data region; owners can delete or export their whole organisation, and users can delete their account.'
					]
				}
			]
		},
		{
			heading: 'Encryption',
			blocks: [
				{
					type: 'p',
					text: 'Every SDK talks to `https://api.fencepost.dev` by default. TLS termination, encryption of internal traffic and encryption at rest are production configuration that is not in the repository yet, and the security overview says so rather than assuming it.'
				}
			]
		},
		{
			heading: 'Fail-open availability',
			id: 'availability',
			blocks: [
				{
					type: 'p',
					text: 'An outage of Fencepost never takes your site down. Each decision has a 25 ms deadline; on any timeout, error or license problem the SDK allows the request. Reporting is fire-and-forget. With cached tables the SDK keeps filtering known bots for up to 24 h, then becomes a pass-through. `FENCEPOST_MODE=off` takes it out of the path entirely.'
				},
				{
					type: 'p',
					text: 'Live status: the [status page](/status). Backups and production monitoring are listed as open items below.'
				}
			]
		},
		{
			heading: 'Incidents and vulnerabilities',
			id: 'incidents',
			blocks: [
				{
					type: 'list',
					items: [
						'Incident process with severity levels, roles and a post-incident review. For a personal data breach Fencepost notifies affected customers without undue delay so that each can meet its 72-hour GDPR deadline.',
						'Every change runs lint and tests for every component in CI, including the declared minimum Ruby and PHP versions of those SDKs.',
						'Responsible disclosure: report vulnerabilities privately to the security contact (to be published); please do not open a public issue.'
					]
				}
			]
		},
		{
			heading: 'Not in place yet',
			id: 'gaps',
			blocks: [
				{
					type: 'p',
					text: 'The gap analysis lists what a real SOC 2 examination would need and does not exist today, among others:'
				},
				{
					type: 'list',
					items: [
						'Signed-off security policies, confidentiality agreements and background checks.',
						'Production backups with tested restores, monitoring, alerting and on-call.',
						'An external penetration test, automated dependency updates and container image scanning (dependency scanning runs in CI).',
						'Enforced data residency: the EU-by-default region is planned, not built (see [Where data lives](/docs/privacy#region)).',
						'SSO for the dashboard, organisation-wide MFA enforcement, and searching or deleting individual event rows for data-subject requests.'
					]
				}
			]
		},
		{
			heading: 'Data processing agreement',
			id: 'dpa',
			blocks: [
				{
					type: 'p',
					text: 'For GDPR purposes you are the controller and Fencepost is your processor. A GDPR Art. 28 DPA template is kept at `docs/legal/dpa-template.md` in the repository and is **available on request**. Its Annex II lists the technical and organisational measures with the file that implements each, and Annex III the intended sub-processors (Hetzner, Fly.io, Stripe, an email provider).'
				},
				{
					type: 'note',
					tone: 'warn',
					text: 'The DPA is a template, not legal advice, and must be reviewed by a lawyer before it is signed. Items that depend on production set-up, such as data residency, encryption at rest and backups, are marked “to be confirmed before signing”.'
				}
			]
		}
	]
};
