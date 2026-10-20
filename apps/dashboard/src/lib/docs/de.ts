/**
 * German docs. The shell (navigation, index cards, page titles and leads) and
 * the body of every page are German; code samples stay as they are. The
 * German words of each page live in ./pages/de and are laid over the English
 * page (./pages/de/text.ts), so code and anchors cannot drift apart. A page
 * missing from FULL_DE would fall back to its English body, marked
 * `lang="en"` with an "English only" note (README: "Docs in German").
 */
import type { Locale } from '$lib/i18n/locale.svelte';
import { PAGES, type NavGroup } from './content';
import { DE_TEXT } from './pages/de';
import { germanPage } from './pages/de/text';
import { NEXT_INSTALL, NEXT_MIDDLEWARE } from './pages/nextjs';
import type { DocPage } from './types';

export const GROUP_DE: Record<string, string> = {
	'Start here': 'Erste Schritte',
	Install: 'Installation',
	Concepts: 'Konzepte',
	Reference: 'Referenz',
	Tools: 'Werkzeuge'
};

/** Title and lead of every page in German (sidebar, index cards, page head). */
export const META_DE: Record<string, { title: string; lead: string }> = {
	'getting-started': {
		title: 'Erste Schritte',
		lead: 'Middleware installieren, Traffic im Überwachungsmodus beobachten, prüfen, was blockiert worden wäre, dann durchsetzen – Route für Route.'
	},
	nextjs: {
		title: 'Next.js',
		lead: 'Das SDK `@fencepost/node` bringt einen Next.js-Middleware-Wrapper mit. Keine Laufzeitabhängigkeiten, Node 18+, ESM und CJS.'
	},
	fastapi: {
		title: 'FastAPI / ASGI',
		lead: 'Reine ASGI-Middleware für FastAPI, Starlette, Django ASGI, Litestar – alles, was ASGI spricht. Einzige Laufzeitabhängigkeit ist `httpx`.'
	},
	go: {
		title: 'Go (net/http)',
		lead: '`net/http`-Middleware für Go 1.23+, nur Standardbibliothek. Passt zu chi, gorilla/mux und allem anderen, was auf `net/http` aufbaut.'
	},
	ruby: {
		title: 'Ruby (Rack)',
		lead: 'Rack-Middleware für Ruby 3.0+, nur Standardbibliothek. Passt zu Rails, Sinatra, Hanami, Roda und allem anderen, was auf Rack aufbaut.'
	},
	php: {
		title: 'PHP (PSR-15)',
		lead: 'Eine PSR-15-Middleware für PHP 8.1+ (Slim, Mezzio und jede PSR-15-Pipeline), Rezepte für Laravel und Symfony und ein Guard für Skripte ohne Framework.'
	},
	'cloudflare-worker': {
		title: 'Cloudflare Worker',
		lead: 'Ein eigenständiger Worker zum Kopieren für Websites ohne änderbaren Code. Eine Vorlage, kein veröffentlichtes Paket, mit denselben sechs Verhaltensweisen wie `@fencepost/node`.'
	},
	detection: {
		title: 'So funktioniert die Erkennung',
		lead: 'Erkennung ist ein geschichteter Score, keine einzelne Regel. Jede Schicht fügt einem Automatisierungs-Score von 0–100 und einer wahrscheinlichsten Familie gewichtete Belege hinzu; die Website-Richtlinie macht daraus eine Entscheidung.'
	},
	policies: {
		title: 'Richtlinien',
		lead: 'Eine Website-Richtlinie ordnet jeder Gruppe je Route eine Aktion zu, im Überwachungs- oder Durchsetzungsmodus. Bearbeitet wird sie im Dashboard; die Decision-API übernimmt eine kompilierte Fassung innerhalb von 60 Sekunden.'
	},
	privacy: {
		title: 'Datenschutz & Daten',
		lead: 'Was das SDK sendet, was Fencepost speichert, was veröffentlicht wird und wie lange. Diese Seite beschreibt das System; sie ist keine Rechtsberatung.'
	},
	trust: {
		title: 'Vertrauen & Sicherheit',
		lead: 'Wie Fencepost Ihre Daten schützt, was heute umgesetzt ist, was noch nicht, und wie Sie den AVV erhalten. Fencepost hat keinen SOC-2-Bericht und keine andere Zertifizierung.'
	},
	connectivity: {
		title: 'Konnektivität & API',
		lead: 'Wer mit wem spricht, die Decision-API auf dem Draht, was jeder Teil erreichen muss, die Timeouts und Caches dazwischen – und wie Sie erkennen, welcher Abschnitt gestört ist.'
	},
	'management-api': {
		title: 'Management-API',
		lead: 'Alles, was das Dashboard tut, läuft über die `/api/v1`-API der Control Plane – Websites, Schlüssel, Richtlinien, Zulassungslisten, Nutzung und Events –, skriptbar mit einem organisationsweiten Management-Token.'
	},
	'alert-webhooks': {
		title: 'Alarm-Webhooks',
		lead: 'Senden Sie jeden Alarm – Regelalarme und die Systemalarme (unsicherer Traffic, Wochenbericht, Anomalien, Inhaltsdiebstahl) – als signierten JSON-POST an Ihren eigenen HTTPS-Endpunkt.'
	},
	mcp: {
		title: 'MCP-Server',
		lead: 'Lassen Sie einen KI-Assistenten – Claude Desktop, Claude Code oder einen anderen MCP-Client – Ihren Bot-Traffic ansehen und Ihre Bot-Richtlinie verwalten, mit Vorschau und ausdrücklicher Bestätigung vor jeder Änderung.'
	},
	cli: {
		title: 'Log-Analyse-CLI',
		lead: 'Wer crawlt mich? Richten Sie `fencepost-cli` auf ein Access-Log und sehen Sie, welche KI-Crawler, Suchmaschinen und Scraping-Tools Ihre Website besucht haben – und welche davon Imitatoren sind.'
	}
};

const gettingStartedDe: DocPage = {
	slug: 'getting-started',
	title: META_DE['getting-started'].title,
	group: GROUP_DE['Start here'],
	lead: META_DE['getting-started'].lead,
	sources: [
		'docs/build-plan.txt',
		'packages/sdk-node/README.md',
		'packages/sdk-python/README.md',
		'packages/sdk-ruby/README.md',
		'packages/sdk-php/README.md'
	],
	sections: [
		{
			heading: 'Wie Fencepost sich einfügt',
			id: 'how-fencepost-fits-in',
			blocks: [
				{
					type: 'p',
					text: 'Fencepost ist ein gehosteter Dienst zum Filtern von KI-Scrapern. Ein kleines Open-Source-SDK läuft in Ihrer App, erfasst einige Fakten der Anfrage, fragt die Decision-API von Fencepost nach einer Entscheidung (`allow`, `limit`, `cache`, `tarpit` oder `block`) und setzt sie um. Es gibt keinen CDN- oder DNS-Proxy: Ihr Traffic läuft nie über Fencepost, nur die Metadaten der Anfrage.'
				},
				{
					type: 'p',
					text: 'Die Grundhaltung ist **fail-open** und **zuerst überwachen**: Das SDK wirft auf dem Pfad Ihrer Anfrage nie einen Fehler, und eine neue Website protokolliert erst, was sie getan hätte, bevor sie irgendetwas umsetzt.'
				}
			]
		},
		{
			heading: '1. Installieren und im Überwachungsmodus ausrollen',
			id: 'install',
			blocks: [
				{
					type: 'p',
					text: 'Installieren Sie das Paket, hinterlegen Sie Ihren geheimen Schlüssel (`fp_live_…` oder `fp_test_…`, nur serverseitig) als `FENCEPOST_KEY` und rollen Sie mit `mode: "monitor"` aus. Zum Durchsetzen müssen Sie nicht neu ausrollen: Das wird im Dashboard umgestellt. Das Dashboard füllt sich innerhalb von Minuten.'
				},
				{ type: 'code', lang: 'sh', code: NEXT_INSTALL },
				{ type: 'code', lang: 'ts', code: NEXT_MIDDLEWARE, title: 'middleware.ts' },
				{
					type: 'p',
					text: 'Kein Next.js? Nutzen Sie die [FastAPI-/ASGI-Middleware](/docs/fastapi), die [Go-Middleware](/docs/go), die [Ruby-(Rack-)Middleware](/docs/ruby), die [PHP-(PSR-15-)Middleware](/docs/php), die [Cloudflare-Worker-Vorlage](/docs/cloudflare-worker) oder die Kern-API `createFencepost()` aus [dem Node-SDK](/docs/nextjs#core-api-any-node-server) in jedem Node-Server.'
				}
			]
		},
		{
			heading: '2. Überwachen',
			id: 'monitor',
			blocks: [
				{
					type: 'p',
					text: 'Im Überwachungsmodus protokolliert das SDK jede Entscheidung, **setzt aber nie durch**: Jede Anfrage erreicht Ihre App. Die Decision-API erzwingt für Entscheidungen im Überwachungsmodus außerdem HTTP-Status 200. Überwachen ist für die ersten 7 Tage jeder Website der Standard.'
				},
				{
					type: 'p',
					text: 'Noch vor dem ersten Deployment können Sie sich mit dem [Offline-Log-Analyzer](/docs/cli) aus einem bestehenden Access-Log ein erstes Bild machen.'
				}
			]
		},
		{
			heading: '3. Prüfen',
			id: 'review',
			blocks: [
				{
					type: 'p',
					text: 'Prüfen Sie nach einigen Tagen im Dashboard die Ansicht „was blockiert worden wäre“ und setzen Sie Überraschendes auf die Zulassungsliste. Verifizierte Suchmaschinen sind standardmäßig zugelassen.'
				}
			]
		},
		{
			heading: '4. Durchsetzen, Route für Route',
			id: 'enforce',
			blocks: [
				{
					type: 'list',
					ordered: true,
					items: [
						'Stellen Sie im Dashboard einzelne Routen auf Durchsetzen, beginnend mit `/blog` oder `/docs`. Ohne neues Deployment: Das SDK übernimmt den Modus der Route innerhalb von etwa zwei Minuten (Kompilieren der Richtlinie plus der 60-Sekunden-Cache des SDK). Beobachten Sie das Diagramm der Blockierrate.',
						'Stellen Sie die Standardrichtlinie der Website auf Durchsetzen.',
						'Schalten Sie optional die [Client-Challenge](/docs/policies#client-challenge) für HTML-Routen ein.'
					]
				},
				{
					type: 'p',
					text: 'Maßgeblich für das SDK ist der Modus der Website-Richtlinie, je Route oder als Standard; die SDK-Option `mode` ist nur der Standard für Entscheidungen ohne API (Fast Path, fail-open). Siehe [Richtlinien](/docs/policies#monitor-vs-enforce).'
				},
				{
					type: 'note',
					tone: 'warn',
					text: 'Stimmt etwas nicht? Stellen Sie die Route im Dashboard zurück auf Überwachen. Im Notfall setzen Sie `FENCEPOST_MODE=off` (verbunden mit der SDK-Option `mode`) und rollen neu aus oder starten neu: Das SDK tut dann gar nichts mehr, und jede Anfrage geht direkt durch.'
				}
			]
		},
		{
			heading: 'Installation mit dem Testbed prüfen',
			id: 'testbed',
			blocks: [
				{
					type: 'p',
					text: '`apps/testbed` im Repository ist eine kleine Next.js-Website mit installierter Middleware, die jeden Schritt live zeigt: ob das SDK lizenziert ist, ob es die Decision-API und die Control-Plane erreicht, welche Entscheidung jede Anfrage bekommen hat und warum, ob Ereignisse im Dashboard ankommen und ob ein Wechsel von Überwachen zu Durchsetzen ankommt. Richten Sie es mit `FENCEPOST_KEY`, `FENCEPOST_API` und `FENCEPOST_CONTROL_URL` (plus einem Management-Token für die Ereignis-Rundreise) auf Ihre Installation, öffnen Sie die Konsole unter `/`, drücken Sie die Buttons für simulierte Besucher — Browser, GPTBot, gefälschter GPTBot, `python-requests`, ein Schub von 50 Anfragen, ein Honeypot-Treffer — und sehen Sie zu, wie sich die Entscheidungstabelle füllt. `/troubleshoot` führt die Prüfungen einzeln aus und nennt zu jedem Fehlschlag die Abhilfe. Die Hops dahinter und eine Prüfliste mit `curl` finden Sie unter [Konnektivität & API](/docs/connectivity#verify).'
				},
				{
					type: 'note',
					text: 'Im Simulationslabor läuft das Testbed als Dienst `testbed` unter http://localhost:8090 gegen die Demo Site. Seine simulierten Besucher setzen `X-Forwarded-For`, dem das SDK glaubt, weil das Testbed `trustedProxies` absichtlich so setzt, dass es jeder Adresse vertraut: Ein „verifizierter GPTBot“ aus dem Fixture-Bereich des Labors ist für SDK und Decision-API echt, sagt aber nichts über Ihre Proxy-Kette aus. Die README des Testbeds enthält die vollständige Tabelle „Was jede Lampe bedeutet“.'
				}
			]
		},
		{
			heading: 'Portfolio & Wechsel der Website',
			id: 'sites',
			blocks: [
				{
					type: 'p',
					text: 'Jede Website hat eigene Schlüssel, eine eigene Richtlinie und eigene Auswertungen. Jede Seite des Dashboards zeigt eine Website: Wählen Sie sie im Website-Wechsler oben in der Seitenleiste. Die Auswahl merkt sich der Browser, und jeder API-Aufruf überträgt sie als `?site=<id>`.'
				},
				{
					type: 'p',
					text: 'Mit mehreren Websites listet die Seite **Portfolio** alle Websites Ihrer Organisationen auf einem Bildschirm: Modus, Anfragen, automatisierte, blockierte und verifizierte Anteile (mit der Änderung gegenüber dem vorigen Zeitraum), Trend, Top-Familie und Alarme der letzten 24 h. Ein Klick auf eine Zeile öffnet die Übersicht dieser Website. Dieselben Daten liefert `GET /api/v1/portfolio`; siehe [Management-API](/docs/management-api#stats).'
				}
			]
		},
		{
			heading: 'Nächste Schritte',
			id: 'next-steps',
			blocks: [
				{
					type: 'list',
					items: [
						'[So funktioniert die Erkennung](/docs/detection) – die Scoring-Schichten und Score-Bereiche.',
						'[Richtlinien](/docs/policies) – Gruppen, Aktionen, Routenregeln und Vorrang.',
						'[Datenschutz & Daten](/docs/privacy) – was gespeichert wird und wie lange.'
					]
				}
			]
		}
	]
};

function headDe(page: DocPage) {
	return {
		title: META_DE[page.slug]?.title ?? page.title,
		lead: META_DE[page.slug]?.lead ?? page.lead,
		group: GROUP_DE[page.group] ?? page.group
	};
}

/** Pages translated in full; a page not listed keeps its English body. */
export const FULL_DE: Record<string, DocPage> = {
	'getting-started': gettingStartedDe,
	...Object.fromEntries(
		PAGES.filter((p) => DE_TEXT[p.slug]).map((p) => [
			p.slug,
			germanPage(p, DE_TEXT[p.slug], headDe(p))
		])
	)
};

export interface LocalizedDoc {
	doc: DocPage;
	/** True when the body is the English original (German shell around it). */
	englishOnly: boolean;
}

export function localizeDoc(page: DocPage, locale: Locale): LocalizedDoc {
	if (locale === 'en') return { doc: page, englishOnly: false };
	const full = FULL_DE[page.slug];
	if (full) return { doc: full, englishOnly: false };
	return { doc: page, englishOnly: true };
}

/** German title / lead for the page head; the body may stay English. */
export function headOf(
	page: DocPage,
	locale: Locale
): { title: string; lead: string; group: string } {
	if (locale === 'en') return { title: page.title, lead: page.lead, group: page.group };
	const meta = META_DE[page.slug];
	return {
		title: meta?.title ?? page.title,
		lead: meta?.lead ?? page.lead,
		group: GROUP_DE[page.group] ?? page.group
	};
}

export function localizeNav(nav: NavGroup[], locale: Locale): NavGroup[] {
	if (locale === 'en') return nav;
	return nav.map((g) => ({
		label: GROUP_DE[g.label] ?? g.label,
		items: g.items.map((i) => ({ slug: i.slug, title: META_DE[i.slug]?.title ?? i.title }))
	}));
}
