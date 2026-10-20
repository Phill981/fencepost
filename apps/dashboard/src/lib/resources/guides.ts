/**
 * The resources hub (/resources/<slug>): guides written from the product and
 * its docs only. Rules: no invented statistics (nothing is measured yet), every
 * number either comes from the operator table at build time or from the docs,
 * and each guide lists the repo files it is written from. Bodies use the docs
 * block model (src/lib/docs/types.ts) and render with DocBlocks.
 */
import type { Locale } from '$lib/i18n/locale.svelte';
import type { DocSection } from '$lib/docs/types';
import { FAMILIES, SEARCH_ENGINES, RAW_TOOLS } from '$lib/marketing/bots-data';
import { countByVerify } from '$lib/marketing/directory';
import { SHOW_AGENCIES } from '$lib/marketing/site';

export interface GuideBody {
	title: string;
	lead: string;
	sections: DocSection[];
}

export interface Guide {
	slug: string;
	minutes: number;
	/** ISO date of the last content review. */
	updated: string;
	sources: string[];
	body: Record<Locale, GuideBody>;
}

const V = countByVerify(FAMILIES);
const N = FAMILIES.length;

const RDNS_CHECK = `# 1. Reverse lookup: which name does the address claim?
host 66.249.66.1
# → crawl-66-249-66-1.googlebot.com

# 2. Forward lookup: does that name point back to the same address?
host crawl-66-249-66-1.googlebot.com
# → 66.249.66.1   (match + allowed suffix = verified)`;

const ROBOTS_EXAMPLE = `# Ask training crawlers to stay away, keep AI search
User-agent: GPTBot
User-agent: CCBot
User-agent: Google-Extended
Disallow: /

User-agent: OAI-SearchBot
Allow: /

User-agent: *
Disallow: /admin/`;

const TRAFFIC_FLAG = `import { analyticsSnippet, createFencepost } from "@fencepost/node";

const fp = createFencepost({ key: process.env.FENCEPOST_KEY, exposeTrafficClass: true });

// Per HTML request, print the flag BEFORE the analytics tag:
const d = await fp.handle({ method: req.method, path: req.url, headers: req.headers });
const head = analyticsSnippet(d); // <script>window.fencepostTraffic="human";</script>

// GA4: label every event, register "fp_traffic" as a custom dimension
gtag("config", "G-XXXX", { fp_traffic: window.fencepostTraffic || "unclassified" });`;

const EXPORT_CALL = `GET /api/v1/export/human-traffic?range=7d&granularity=day&format=csv`;

const ALL_GUIDES: Guide[] = [
	{
		slug: 'verify-ai-crawlers',
		minutes: 7,
		updated: '2026-10-20',
		sources: [
			'packages/bots/bots.json',
			'packages/bots/README.md',
			'src/lib/docs/pages/detection.ts'
		],
		body: {
			en: {
				title: 'How AI crawlers identify themselves — and how to verify them',
				lead: 'A user-agent string is a claim. Four ways an operator can make that claim checkable, which of them each AI crawler offers, and what to do when it offers none.',
				sections: [
					{
						heading: 'The user-agent is a name tag, not an ID',
						id: 'user-agent',
						blocks: [
							{
								type: 'p',
								text: 'Every well-behaved crawler sends a token in its `User-Agent` header: `GPTBot`, `ClaudeBot`, `PerplexityBot`. That is how robots.txt addresses them and how logs name them. It is also free to copy: any script can send `User-Agent: GPTBot`.'
							},
							{
								type: 'p',
								text: `Fencepost’s operator table lists ${N} AI crawler families, one entry per token, plus ${SEARCH_ENGINES.length} search-engine crawlers and ${RAW_TOOLS.length} raw HTTP tools. For each family it records how the operator lets you check the claim — the \`verify\` field. Today ${V.ip} families publish IP ranges, ${V.rdns} support reverse DNS, ${V.wba} signs requests with Web Bot Auth, and ${V.none} offer no verification at all.`
							},
							{
								type: 'note',
								text: 'Those counts come from the versioned table at build time, not from traffic. The [bot directory](/crawlers) shows the method for every family.'
							}
						]
					},
					{
						heading: 'Published IP ranges',
						id: 'ip-ranges',
						blocks: [
							{
								type: 'p',
								text: 'Some operators publish the networks their crawlers use, usually as a JSON file of CIDR prefixes. A request that says `GPTBot` and comes from inside OpenAI’s published GPTBot ranges is very likely GPTBot; the same name from a residential or random cloud address is not.'
							},
							{
								type: 'list',
								items: [
									'Fetch the list from the operator, not from a third party, and refresh it: ranges change. Fencepost’s updater polls each `ip_ranges_url` daily and versions every change.',
									'Match per token. One operator often has several crawlers with separate lists (training, search, user-triggered fetches).',
									'An empty list proves nothing either way. Anthropic, for example, publishes no range file, so its entries carry none.'
								]
							}
						]
					},
					{
						heading: 'Forward-confirmed reverse DNS',
						id: 'reverse-dns',
						blocks: [
							{
								type: 'p',
								text: 'Classic search engines verify by DNS: look up the name of the source address, check that it ends in the operator’s domain, then look that name up again and make sure it points back to the same address. Both directions must match, because anyone can set a reverse record for their own address.'
							},
							{ type: 'code', lang: 'sh', code: RDNS_CHECK, title: 'by hand' },
							{
								type: 'p',
								text: 'The operator table stores the allowed suffixes per search engine (for example `.googlebot.com` and `.google.com`). DNS lookups are slow on a request path, so a verifier caches results per address.'
							}
						]
					},
					{
						heading: 'Web Bot Auth: signed requests',
						id: 'web-bot-auth',
						blocks: [
							{
								type: 'p',
								text: 'The newest method does not depend on the network at all. The crawler signs each request with an HTTP Message Signature (RFC 9421) using an Ed25519 key, and publishes the public key in a key directory on its own origin. A valid signature proves the operator whatever the source address.'
							},
							{
								type: 'list',
								items: [
									'The request carries `signature`, `signature-input` and `signature-agent` headers; the verifier needs the `Host` the server saw, because it is part of what is signed.',
									'Only fetch key directories for origins you expect. Fencepost fetches only origins listed in the table (today `https://chatgpt.com` for ChatGPT-User) plus ones you configure.',
									'A valid signature overrides the IP check: an agent running in a user’s cloud region is still verified.'
								]
							}
						]
					},
					{
						heading: 'No verification: score behaviour instead',
						id: 'unverified',
						blocks: [
							{
								type: 'p',
								text: `For ${V.none} of the ${N} families there is nothing to check: no ranges, no DNS suffix, no key. Neither are there for raw tools such as \`python-requests\` or \`curl\`. Here identity cannot be proven, so the useful question changes from “who is this?” to “how does this behave?”.`
							},
							{
								type: 'list',
								items: [
									'Request rate per network prefix and per route, timing regularity, and whether the client ever loads the page’s assets.',
									'Fingerprints of the TLS and HTTP/2 stack: one fingerprint cycling through many user-agents is a scraper renaming itself.',
									'Honeypot paths that no human link leads to.'
								]
							},
							{
								type: 'p',
								text: 'Fencepost adds these as weighted evidence to one 0–100 score, never one signal alone. How the layers add up is in [How detection works](/docs/detection).'
							}
						]
					},
					{
						heading: 'Impersonators are their own category',
						id: 'impersonators',
						blocks: [
							{
								type: 'p',
								text: 'A request that names a verifiable crawler and fails the check is not “probably GPTBot”. It is someone pretending, and it should never inherit the real crawler’s allowance. Treat a failed verification as unverified automation, and keep verified search engines allowed so that blocking impostors never costs you search traffic.'
							}
						]
					}
				]
			},
			de: {
				title: 'Wie KI-Crawler sich ausweisen – und wie man sie verifiziert',
				lead: 'Ein User-Agent-String ist eine Behauptung. Vier Wege, auf denen ein Betreiber diese Behauptung überprüfbar macht, welcher KI-Crawler welchen anbietet und was zu tun ist, wenn es keinen gibt.',
				sections: [
					{
						heading: 'Der User-Agent ist ein Namensschild, kein Ausweis',
						id: 'user-agent',
						blocks: [
							{
								type: 'p',
								text: 'Jeder anständige Crawler sendet ein Token im `User-Agent`-Header: `GPTBot`, `ClaudeBot`, `PerplexityBot`. So spricht ihn die robots.txt an, so nennen ihn die Logs. Kopieren lässt es sich ebenso leicht: Jedes Skript kann `User-Agent: GPTBot` senden.'
							},
							{
								type: 'p',
								text: `Die Betreiber-Tabelle von Fencepost führt ${N} KI-Crawler-Familien, einen Eintrag je Token, dazu ${SEARCH_ENGINES.length} Suchmaschinen-Crawler und ${RAW_TOOLS.length} rohe HTTP-Werkzeuge. Für jede Familie hält sie fest, wie der Betreiber die Behauptung prüfbar macht – das Feld \`verify\`. Derzeit veröffentlichen ${V.ip} Familien IP-Bereiche, ${V.rdns} unterstützen Reverse-DNS, ${V.wba} signiert Anfragen mit Web Bot Auth, und ${V.none} bieten gar keine Verifizierung.`
							},
							{
								type: 'note',
								text: 'Diese Zahlen stammen beim Build aus der versionierten Tabelle, nicht aus Traffic. Das [Bot-Verzeichnis](/crawlers) zeigt die Methode jeder Familie.'
							}
						]
					},
					{
						heading: 'Veröffentlichte IP-Bereiche',
						id: 'ip-ranges',
						blocks: [
							{
								type: 'p',
								text: 'Manche Betreiber veröffentlichen die Netze ihrer Crawler, meist als JSON-Datei mit CIDR-Präfixen. Eine Anfrage, die `GPTBot` sagt und aus OpenAIs veröffentlichten GPTBot-Bereichen kommt, ist sehr wahrscheinlich GPTBot; derselbe Name von einem Privatanschluss oder einer beliebigen Cloud-Adresse ist es nicht.'
							},
							{
								type: 'list',
								items: [
									'Holen Sie die Liste beim Betreiber, nicht bei Dritten, und aktualisieren Sie sie: Bereiche ändern sich. Der Updater von Fencepost fragt jede `ip_ranges_url` täglich ab und versioniert jede Änderung.',
									'Prüfen Sie je Token. Ein Betreiber hat oft mehrere Crawler mit getrennten Listen (Training, Suche, vom Nutzer ausgelöste Abrufe).',
									'Eine leere Liste beweist nichts. Anthropic etwa veröffentlicht keine Bereichsdatei, daher haben seine Einträge keine.'
								]
							}
						]
					},
					{
						heading: 'Vorwärtsbestätigtes Reverse-DNS',
						id: 'reverse-dns',
						blocks: [
							{
								type: 'p',
								text: 'Klassische Suchmaschinen verifiziert man per DNS: den Namen zur Quelladresse nachschlagen, prüfen, dass er auf die Domain des Betreibers endet, dann diesen Namen erneut auflösen und sicherstellen, dass er auf dieselbe Adresse zeigt. Beide Richtungen müssen passen, denn einen Reverse-Eintrag kann jeder für die eigene Adresse setzen.'
							},
							{ type: 'code', lang: 'sh', code: RDNS_CHECK, title: 'von Hand' },
							{
								type: 'p',
								text: 'Die Betreiber-Tabelle speichert die erlaubten Suffixe je Suchmaschine (etwa `.googlebot.com` und `.google.com`). DNS-Abfragen sind im Anfragepfad langsam, daher speichert ein Prüfer die Ergebnisse je Adresse zwischen.'
							}
						]
					},
					{
						heading: 'Web Bot Auth: signierte Anfragen',
						id: 'web-bot-auth',
						blocks: [
							{
								type: 'p',
								text: 'Die neueste Methode hängt gar nicht vom Netz ab. Der Crawler signiert jede Anfrage mit einer HTTP-Message-Signatur (RFC 9421) und einem Ed25519-Schlüssel und veröffentlicht den öffentlichen Schlüssel in einem Schlüsselverzeichnis auf seinem eigenen Origin. Eine gültige Signatur belegt den Betreiber unabhängig von der Quelladresse.'
							},
							{
								type: 'list',
								items: [
									'Die Anfrage trägt die Header `signature`, `signature-input` und `signature-agent`; der Prüfer braucht den `Host`, den der Server gesehen hat, weil er Teil der Signatur ist.',
									'Rufen Sie Schlüsselverzeichnisse nur für erwartete Origins ab. Fencepost lädt nur Origins aus der Tabelle (derzeit `https://chatgpt.com` für ChatGPT-User) und solche, die Sie konfigurieren.',
									'Eine gültige Signatur geht vor der IP-Prüfung: Ein Agent, der in der Cloud-Region eines Nutzers läuft, gilt trotzdem als verifiziert.'
								]
							}
						]
					},
					{
						heading: 'Keine Verifizierung: Verhalten bewerten',
						id: 'unverified',
						blocks: [
							{
								type: 'p',
								text: `Für ${V.none} der ${N} Familien gibt es nichts zu prüfen: keine Bereiche, kein DNS-Suffix, kein Schlüssel. Ebenso wenig für rohe Werkzeuge wie \`python-requests\` oder \`curl\`. Hier lässt sich die Identität nicht beweisen, also ändert sich die nützliche Frage von „Wer ist das?“ zu „Wie verhält sich das?“.`
							},
							{
								type: 'list',
								items: [
									'Anfragerate je Netzwerk-Präfix und je Route, Regelmäßigkeit der Abstände und ob der Client je die Assets der Seite lädt.',
									'Fingerprints des TLS- und HTTP/2-Stacks: Ein Fingerprint, der viele User-Agents durchwechselt, ist ein Scraper, der sich umbenennt.',
									'Honeypot-Pfade, auf die kein Link für Menschen führt.'
								]
							},
							{
								type: 'p',
								text: 'Fencepost addiert das als gewichtete Belege zu einem Score von 0–100, nie ein Signal allein. Wie die Schichten zusammenspielen, steht unter [So funktioniert die Erkennung](/docs/detection).'
							}
						]
					},
					{
						heading: 'Hochstapler sind eine eigene Kategorie',
						id: 'impersonators',
						blocks: [
							{
								type: 'p',
								text: 'Eine Anfrage, die einen verifizierbaren Crawler nennt und die Prüfung nicht besteht, ist nicht „vermutlich GPTBot“. Da gibt sich jemand aus, und das darf nie die Freigabe des echten Crawlers erben. Behandeln Sie eine fehlgeschlagene Verifizierung als unverifizierte Automatisierung und lassen Sie verifizierte Suchmaschinen zugelassen, damit das Blockieren von Hochstaplern nie Suchtraffic kostet.'
							}
						]
					}
				]
			}
		}
	},
	{
		slug: 'robots-txt-is-a-request',
		minutes: 6,
		updated: '2026-10-20',
		sources: [
			'packages/bots/README.md',
			'src/lib/docs/pages/policies.ts',
			'apps/control/src/fencepost_control/services/llms_txt.py'
		],
		body: {
			en: {
				title: 'robots.txt is a request. Enforcement is a decision.',
				lead: 'What robots.txt and llms.txt can and cannot do against AI crawlers, the opt-out tokens that look like crawlers but are not, and how to keep what you ask and what you enforce in step.',
				sections: [
					{
						heading: 'What robots.txt is',
						id: 'what',
						blocks: [
							{
								type: 'p',
								text: 'robots.txt (RFC 9309) is a plain text file at the root of your site. Groups of `User-agent` lines are followed by `Allow` and `Disallow` rules; a crawler uses the group that names its token and falls back to `User-agent: *` only when none does. Compliance is voluntary: the file states your wishes, nothing more.'
							},
							{ type: 'code', lang: 'text', code: ROBOTS_EXAMPLE, title: 'robots.txt' },
							{
								type: 'p',
								text: 'A common surprise: once a crawler has its own group, the `*` group no longer applies to it. In the example above, OAI-SearchBot may fetch `/admin/`, because its own group says `Allow: /`.'
							}
						]
					},
					{
						heading: 'What it cannot do',
						id: 'limits',
						blocks: [
							{
								type: 'list',
								items: [
									'It cannot stop anyone. A crawler that ignores the file meets no resistance at all.',
									'It cannot tell a real crawler from an impostor. A scraper that copies a polite crawler’s user-agent reads the same rules — and then does what it wants.',
									'It cannot address what never names itself. Scrapers sending a browser user-agent or a bare `python-requests` are not in any group.',
									'It cannot rate-limit. There is no standard rule for “slower”, only allow and disallow.',
									'Whether a given crawler follows robots.txt is something only its operator can promise; the operator table records how to verify a crawler, not whether it obeys.'
								]
							}
						]
					},
					{
						heading: 'Opt-out tokens are not crawlers',
						id: 'opt-out-tokens',
						blocks: [
							{
								type: 'p',
								text: '`Google-Extended` and `Applebot-Extended` appear in robots.txt like crawlers, but no request ever carries them as a user-agent. They are switches: disallowing them asks the operator not to use content its regular crawler already fetched for AI training. Blocking them in middleware does nothing, because the traffic arrives as Googlebot or Applebot — which you usually want to keep.'
							}
						]
					},
					{
						heading: 'llms.txt is a guide, not a rule',
						id: 'llms-txt',
						blocks: [
							{
								type: 'p',
								text: 'llms.txt (llmstxt.org) is a Markdown file at `/llms.txt` that points language models at the pages worth reading. It grants and refuses nothing. Publishing one is useful when you want AI answers to cite your best pages; it is no substitute for a policy.'
							}
						]
					},
					{
						heading: 'Enforcement: decide per family and per route',
						id: 'enforce',
						blocks: [
							{
								type: 'p',
								text: 'Enforcement happens where the request arrives: in your server, before the page is rendered. That is where a decision can depend on whether the crawler is verified, how it behaves, and which route it asks for — and where the answer can be more than yes or no.'
							},
							{
								type: 'list',
								items: [
									'**Allow** verified search engines and the AI search crawlers that cite you.',
									'**Limit** or **serve cached** to crawlers that are welcome but expensive.',
									'**Tarpit** or **block** training crawlers and unverified automation on the routes you want to protect.',
									'**Charge** verified crawlers per request with 402 and a price (pay-per-crawl, in beta).'
								]
							},
							{
								type: 'p',
								text: 'Start in monitor mode: every verdict is recorded and nothing is enforced, so you see what a rule would do before it does it.'
							}
						]
					},
					{
						heading: 'Keep the two in step',
						id: 'in-step',
						blocks: [
							{
								type: 'p',
								text: 'If robots.txt allows what the middleware blocks, polite crawlers waste requests on 403s; if it disallows what the middleware allows, you lose AI answers you meant to keep. Fencepost generates robots.txt `Disallow` lines and the “Allowed for AI” section of a managed llms.txt from the same compiled policy the decision API enforces — see [Policies](/docs/policies#robots-txt).'
							},
							{
								type: 'p',
								text: 'To see what your current robots.txt says to every AI crawler in the table, run the [Scraper Radar](/radar).'
							}
						]
					}
				]
			},
			de: {
				title: 'robots.txt ist eine Bitte. Durchsetzung ist eine Entscheidung.',
				lead: 'Was robots.txt und llms.txt gegen KI-Crawler leisten können und was nicht, die Opt-out-Tokens, die wie Crawler aussehen, aber keine sind, und wie Bitte und Durchsetzung zusammenpassen.',
				sections: [
					{
						heading: 'Was robots.txt ist',
						id: 'what',
						blocks: [
							{
								type: 'p',
								text: 'Die robots.txt (RFC 9309) ist eine Textdatei im Stammverzeichnis Ihrer Website. Auf Gruppen von `User-agent`-Zeilen folgen `Allow`- und `Disallow`-Regeln; ein Crawler nutzt die Gruppe, die sein Token nennt, und fällt nur dann auf `User-agent: *` zurück, wenn keine das tut. Die Einhaltung ist freiwillig: Die Datei äußert Ihre Wünsche, mehr nicht.'
							},
							{ type: 'code', lang: 'text', code: ROBOTS_EXAMPLE, title: 'robots.txt' },
							{
								type: 'p',
								text: 'Eine häufige Überraschung: Sobald ein Crawler eine eigene Gruppe hat, gilt die `*`-Gruppe für ihn nicht mehr. Im Beispiel oben darf OAI-SearchBot `/admin/` abrufen, weil seine eigene Gruppe `Allow: /` sagt.'
							}
						]
					},
					{
						heading: 'Was sie nicht kann',
						id: 'limits',
						blocks: [
							{
								type: 'list',
								items: [
									'Sie hält niemanden auf. Ein Crawler, der die Datei ignoriert, trifft auf keinerlei Widerstand.',
									'Sie unterscheidet keinen echten Crawler von einem Hochstapler. Ein Scraper, der den User-Agent eines höflichen Crawlers kopiert, liest dieselben Regeln – und tut dann, was er will.',
									'Sie erreicht nichts, was sich nie zu erkennen gibt. Scraper mit Browser-User-Agent oder nacktem `python-requests` stehen in keiner Gruppe.',
									'Sie kann nicht drosseln. Es gibt keine Standardregel für „langsamer“, nur Allow und Disallow.',
									'Ob ein Crawler die robots.txt befolgt, kann nur sein Betreiber zusagen; die Betreiber-Tabelle hält fest, wie man einen Crawler verifiziert, nicht ob er gehorcht.'
								]
							}
						]
					},
					{
						heading: 'Opt-out-Tokens sind keine Crawler',
						id: 'opt-out-tokens',
						blocks: [
							{
								type: 'p',
								text: '`Google-Extended` und `Applebot-Extended` stehen in der robots.txt wie Crawler, aber keine Anfrage trägt sie je als User-Agent. Es sind Schalter: Wer sie sperrt, bittet den Betreiber, Inhalte, die sein regulärer Crawler ohnehin abruft, nicht für KI-Training zu verwenden. In der Middleware zu blockieren bewirkt nichts, denn der Traffic kommt als Googlebot oder Applebot – und den wollen Sie meist behalten.'
							}
						]
					},
					{
						heading: 'llms.txt ist ein Wegweiser, keine Regel',
						id: 'llms-txt',
						blocks: [
							{
								type: 'p',
								text: 'Die llms.txt (llmstxt.org) ist eine Markdown-Datei unter `/llms.txt`, die Sprachmodelle auf die lesenswerten Seiten hinweist. Sie erlaubt und verbietet nichts. Sinnvoll ist sie, wenn KI-Antworten Ihre besten Seiten zitieren sollen; eine Richtlinie ersetzt sie nicht.'
							}
						]
					},
					{
						heading: 'Durchsetzung: je Familie und je Route entscheiden',
						id: 'enforce',
						blocks: [
							{
								type: 'p',
								text: 'Durchgesetzt wird dort, wo die Anfrage ankommt: in Ihrem Server, bevor die Seite gerendert wird. Nur dort kann eine Entscheidung davon abhängen, ob der Crawler verifiziert ist, wie er sich verhält und welche Route er anfragt – und nur dort kann die Antwort mehr sein als ja oder nein.'
							},
							{
								type: 'list',
								items: [
									'**Zulassen**: verifizierte Suchmaschinen und die KI-Such-Crawler, die Sie zitieren.',
									'**Drosseln** oder **aus dem Cache bedienen**: Crawler, die willkommen, aber teuer sind.',
									'**Ausbremsen** oder **blockieren**: Trainings-Crawler und unverifizierte Automatisierung auf den Routen, die Sie schützen wollen.',
									'**Kassieren**: verifizierte Crawler je Anfrage mit 402 und einem Preis (Pay-per-Crawl, in der Beta).'
								]
							},
							{
								type: 'p',
								text: 'Beginnen Sie im Überwachungsmodus: Jede Entscheidung wird aufgezeichnet, nichts wird durchgesetzt – Sie sehen also, was eine Regel tun würde, bevor sie es tut.'
							}
						]
					},
					{
						heading: 'Beides im Gleichklang halten',
						id: 'in-step',
						blocks: [
							{
								type: 'p',
								text: 'Erlaubt die robots.txt, was die Middleware blockiert, verschwenden höfliche Crawler Anfragen auf 403-Antworten; verbietet sie, was die Middleware zulässt, verlieren Sie KI-Antworten, die Sie behalten wollten. Fencepost erzeugt die `Disallow`-Zeilen der robots.txt und den Abschnitt „Allowed for AI“ einer verwalteten llms.txt aus derselben kompilierten Richtlinie, die die Decision-API durchsetzt – siehe [Richtlinien](/docs/policies#robots-txt).'
							},
							{
								type: 'p',
								text: 'Was Ihre aktuelle robots.txt jedem KI-Crawler der Tabelle sagt, zeigt der [Scraper-Radar](/radar).'
							}
						]
					}
				]
			}
		}
	},
	{
		slug: 'bot-free-analytics',
		minutes: 6,
		updated: '2026-10-20',
		sources: [
			'packages/sdk-node/README.md',
			'apps/control/src/fencepost_control/api/export.py',
			'src/routes/(app)/analytics-check/+page.svelte'
		],
		body: {
			en: {
				title: 'Bot-free analytics: cleaning GA4 and Plausible',
				lead: 'Why automated traffic ends up in your pageviews and conversion rates, and two ways to get it out: compare against a server-side human count, or label automated page loads in the tag itself.',
				sections: [
					{
						heading: 'Why the analytics tag cannot tell',
						id: 'why',
						blocks: [
							{
								type: 'p',
								text: 'GA4 and Plausible count what happens in the browser. A headless browser runs your tag like any visitor; a scraper that does not run JavaScript is invisible to the tag but still costs you a render. Analytics tools filter some well-known bots on their own, but they never see how your server classified the request.'
							},
							{
								type: 'p',
								text: 'Fencepost scores each request on the server before the page is rendered. That classification is what is missing in the analytics report, and the question is how to bring the two together without sending your visitors’ data anywhere new.'
							},
							{
								type: 'note',
								tone: 'warn',
								text: 'How large the automated share is differs per site and has not been measured across customers; this guide makes no claim about a typical number. The dashboard’s Analytics check shows yours.'
							}
						]
					},
					{
						heading: 'Option 1: compare, do not change',
						id: 'compare',
						blocks: [
							{
								type: 'p',
								text: 'No code change at all. Download the human-traffic export from the control plane and put `human_requests` next to your analytics’ pageviews per page and day.'
							},
							{ type: 'code', lang: 'text', code: EXPORT_CALL, title: 'export (CSV or JSON)' },
							{
								type: 'p',
								text: 'This is the honest default: your analytics stay untouched, and you get a second, server-side number to judge them by. The Analytics check screen does the comparison per route.'
							}
						]
					},
					{
						heading: 'Option 2: label automated page loads',
						id: 'label',
						blocks: [
							{
								type: 'p',
								text: 'Off by default. With `exposeTrafficClass: true` the SDK gives each classified pass decision a coarse flag, `human` or `automated`, and `analyticsSnippet()` prints it into the page before your tag runs.'
							},
							{ type: 'code', lang: 'ts', code: TRAFFIC_FLAG, title: 'Node SDK' },
							{
								type: 'list',
								items: [
									'**GA4:** register `fp_traffic` as an event-scoped custom dimension, then exclude `automated` in reports and comparisons.',
									'**Plausible:** skip automated loads entirely, or record the flag as a custom property and filter on it.',
									'A request the SDK could not classify (bypassed route, no key, decision API unreachable) carries no flag, so the page never claims “human” without evidence.'
								]
							}
						]
					},
					{
						heading: 'Before you turn the flag on',
						id: 'caveats',
						blocks: [
							{
								type: 'list',
								items: [
									'**Caching.** The flag is per request. A page served from a shared cache would hand one visitor’s flag to everyone: use it only on HTML rendered per request, or read the `x-fencepost-traffic` header in a log pipeline instead.',
									'**It tells a bot it was detected.** A bot operator can read the flag in the page. If that matters, stay with option 1.',
									'Only the coarse flag reaches the page. Scores, families and request ids never do, and the events reported to Fencepost are unchanged.'
								]
							}
						]
					},
					{
						heading: 'For agencies',
						id: 'agencies',
						blocks: [
							{
								type: 'p',
								text: 'Clean numbers are a service your clients can see. The portfolio view puts every client site on one screen, and the white-label client report carries your name and logo. More on [the Agency Engine](/agencies).'
							}
						]
					}
				]
			},
			de: {
				title: 'Botfreie Analytics: GA4 und Plausible bereinigen',
				lead: 'Warum automatisierter Traffic in Ihren Seitenaufrufen und Konversionsraten landet, und zwei Wege, ihn herauszuholen: Vergleich mit einer serverseitigen Zählung menschlicher Besuche oder Markierung automatisierter Seitenaufrufe direkt im Tag.',
				sections: [
					{
						heading: 'Warum das Analytics-Tag es nicht erkennt',
						id: 'why',
						blocks: [
							{
								type: 'p',
								text: 'GA4 und Plausible zählen, was im Browser passiert. Ein Headless-Browser führt Ihr Tag aus wie jeder Besucher; ein Scraper ohne JavaScript ist für das Tag unsichtbar, kostet Sie aber trotzdem ein Rendering. Analytics-Werkzeuge filtern einige bekannte Bots selbst, sehen aber nie, wie Ihr Server die Anfrage eingestuft hat.'
							},
							{
								type: 'p',
								text: 'Fencepost bewertet jede Anfrage auf dem Server, bevor die Seite gerendert wird. Genau diese Einstufung fehlt im Analytics-Bericht – die Frage ist, wie man beides zusammenbringt, ohne die Daten Ihrer Besucher an einen neuen Ort zu schicken.'
							},
							{
								type: 'note',
								tone: 'warn',
								text: 'Wie groß der automatisierte Anteil ist, unterscheidet sich je Website und wurde über Kunden hinweg nicht gemessen; dieser Leitfaden behauptet keinen typischen Wert. Der Analytics-Check im Dashboard zeigt Ihren.'
							}
						]
					},
					{
						heading: 'Weg 1: vergleichen statt verändern',
						id: 'compare',
						blocks: [
							{
								type: 'p',
								text: 'Ganz ohne Codeänderung. Laden Sie den Export des menschlichen Traffics aus der Control-Plane und legen Sie `human_requests` je Seite und Tag neben die Seitenaufrufe Ihrer Analytics.'
							},
							{ type: 'code', lang: 'text', code: EXPORT_CALL, title: 'Export (CSV oder JSON)' },
							{
								type: 'p',
								text: 'Das ist der ehrliche Standard: Ihre Analytics bleiben unberührt, und Sie bekommen eine zweite, serverseitige Zahl, an der Sie sie messen. Der Analytics-Check vergleicht je Route.'
							}
						]
					},
					{
						heading: 'Weg 2: automatisierte Seitenaufrufe markieren',
						id: 'label',
						blocks: [
							{
								type: 'p',
								text: 'Standardmäßig aus. Mit `exposeTrafficClass: true` gibt das SDK jeder eingestuften Durchlass-Entscheidung ein grobes Flag, `human` oder `automated`, und `analyticsSnippet()` schreibt es in die Seite, bevor Ihr Tag läuft.'
							},
							{ type: 'code', lang: 'ts', code: TRAFFIC_FLAG, title: 'Node-SDK' },
							{
								type: 'list',
								items: [
									'**GA4:** `fp_traffic` als ereignisbezogene benutzerdefinierte Dimension registrieren und `automated` in Berichten und Vergleichen ausschließen.',
									'**Plausible:** automatisierte Aufrufe ganz überspringen oder das Flag als Custom Property erfassen und danach filtern.',
									'Eine Anfrage, die das SDK nicht einstufen konnte (umgangene Route, kein Schlüssel, Decision-API nicht erreichbar), trägt kein Flag – die Seite behauptet also nie „human“ ohne Beleg.'
								]
							}
						]
					},
					{
						heading: 'Bevor Sie das Flag einschalten',
						id: 'caveats',
						blocks: [
							{
								type: 'list',
								items: [
									'**Caching.** Das Flag gilt je Anfrage. Eine Seite aus einem geteilten Cache gäbe das Flag eines Besuchers an alle weiter: Nutzen Sie es nur bei HTML, das je Anfrage gerendert wird, oder lesen Sie stattdessen den Header `x-fencepost-traffic` in einer Log-Pipeline.',
									'**Es verrät einem Bot, dass er erkannt wurde.** Ein Bot-Betreiber kann das Flag in der Seite lesen. Wenn das wichtig ist, bleiben Sie bei Weg 1.',
									'Nur das grobe Flag erreicht die Seite. Scores, Familien und Anfrage-IDs nie, und die an Fencepost gemeldeten Ereignisse bleiben unverändert.'
								]
							}
						]
					},
					{
						heading: 'Für Agenturen',
						id: 'agencies',
						blocks: [
							{
								type: 'p',
								text: 'Saubere Zahlen sind ein Service, den Ihre Kunden sehen. Die Portfolio-Ansicht zeigt jede Kunden-Website auf einem Bildschirm, und der White-Label-Kunden-Report trägt Ihren Namen und Ihr Logo. Mehr zur [Agency Engine](/agencies).'
							}
						]
					}
				]
			}
		}
	}
];

/** The agency sections stay in the source; they show once the agency page is public. */
export const GUIDES: Guide[] = ALL_GUIDES.map((g) => ({
	...g,
	body: Object.fromEntries(
		Object.entries(g.body).map(([lang, b]) => [
			lang,
			{ ...b, sections: b.sections.filter((s) => SHOW_AGENCIES || s.id !== 'agencies') }
		])
	) as Guide['body']
}));

export function guideBySlug(slug: string): Guide | undefined {
	return GUIDES.find((g) => g.slug === slug);
}
