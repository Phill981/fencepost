import type { DocPage } from '../types';

// Snippets and the options table are verbatim copies of packages/cli/README.md;
// checked in docs.test.ts.

export const CLI_INSTALL = `uvx fencepost-cli access.log         # run once, nothing to install
pipx install fencepost-cli           # or keep the \`fencepost\` command around
pip install fencepost-cli`;

export const CLI_USAGE = `# nginx / Apache (combined or common log format), rotated and gzipped logs too
fencepost /var/log/nginx/access.log /var/log/nginx/access.log.1 /var/log/nginx/access.log.*.gz

# Vercel log drain (NDJSON) or any JSON-lines log
fencepost vercel-drain.ndjson

# Caddy JSON access log
fencepost /var/log/caddy/access.log

# stdin, e.g. straight out of a container
docker logs nginx 2>&1 | fencepost
docker logs -t nginx 2>&1 | fencepost -     # timestamps prefixed by docker are fine
zcat old/*.gz | fencepost

# machine-readable, for scripts and dashboards
fencepost access.log --json | jq '.impersonators'`;

export const CLI_OPTIONS = {
	head: ['flag', 'meaning'],
	rows: [
		[
			'`--format auto|combined|json|caddy`',
			'log format; `auto` (default) sniffs the first lines of each file'
		],
		['`--json`', 'the same report as JSON (schema `fencepost-cli/report@1`)'],
		['`--top N`', 'rows per section (text default 10; JSON lists everything unless set)'],
		[
			'`--color auto|always|never`',
			'ANSI colors; `auto` only on a terminal and honours `NO_COLOR`'
		],
		['`--quiet-footer`', 'drop the one-line Fencepost pointer at the end']
	]
};

export const cli: DocPage = {
	slug: 'cli',
	title: 'Log analyzer CLI',
	group: 'Tools',
	lead: 'Who is crawling me? Point `fencepost-cli` at an access log and see which AI crawlers, search engines and scraping tools hit your site — and which of them are impersonators.',
	sources: ['packages/cli/README.md'],
	sections: [
		{
			heading: 'Install',
			blocks: [
				{ type: 'code', lang: 'sh', code: CLI_INSTALL },
				{
					type: 'list',
					items: [
						'Works offline. No account, no API key, no network calls, no telemetry.',
						'Zero dependencies beyond the Python 3.12+ standard library.',
						'Ships the Fencepost crawler table with the operators’ published IP ranges.'
					]
				}
			]
		},
		{
			heading: 'Usage',
			blocks: [
				{ type: 'code', lang: 'sh', code: CLI_USAGE },
				{
					type: 'p',
					text: 'Reads nginx/Apache combined logs, JSON lines (Vercel log drains, Cloudflare Logpush, GCP, most CDNs) and Caddy JSON. `.gz` files and stdin work too.'
				}
			]
		},
		{
			heading: 'Options',
			blocks: [
				{ type: 'table', ...CLI_OPTIONS },
				{
					type: 'p',
					text: 'Malformed lines are counted and skipped, never fatal. Exit code is 0 when at least one request was read, 1 when none could be parsed, 2 on a usage or file error.'
				}
			]
		},
		{
			heading: 'How classification works',
			blocks: [
				{
					type: 'list',
					ordered: true,
					items: [
						'The user agent is matched against every UA token in the table, case-insensitively; the longest matching token wins (`Applebot-Extended` beats `Applebot`).',
						'If the matched family or search engine publishes IP ranges, the request IP is checked against them: inside is **verified**, outside is an **impersonator**.',
						'If the operator publishes no ranges the request is **unverifiable** offline. The hosted service also verifies Web Bot Auth signatures; the CLI deliberately doesn’t, so it never touches the network.',
						'Raw HTTP tooling (curl, python-requests, Go-http-client, Scrapy, …) is **unverified automation**. Everything else is **human or unknown**.'
					]
				},
				{
					type: 'p',
					text: 'The bytes line only appears when the log carries a response size. No cost estimates: bytes are what the log says, nothing more.'
				}
			]
		}
	]
};
