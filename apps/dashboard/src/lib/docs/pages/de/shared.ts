/** German sentences the SDK pages share (their English originals are shared too). */

export const PPC_INTRO =
	'Berechnet die Richtlinie einer Website verifizierten KI-Crawlern Gebühren, antwortet die Decision-API mit HTTP 402 und einem Preis und lässt einen Crawler durch, sobald er erklärt, dass er zahlt (`crawler-max-price` oder `crawler-exact-price`, weitergegeben in `hdr`). Abgerechnet wird noch nichts: „berechnet“ heißt „würde in Rechnung gestellt“.';

export const PPC_HEAD = ['Entscheidung', 'Durchsetzen', 'Überwachen'];

export const PPC_402 = [
	'`block` + `status: 402`',
	'mit 402 antworten, mit den zugelassenen `headers` (`crawler-price`, `crawler-error`) und dem `body` von Decide, plus `X-Fencepost-Request-Id`',
	'durchlassen, nichts hinzufügen'
];

export function ppcCharged(where: string): string[] {
	return [
		'`allow` + `charged: true`',
		`durchlassen und die zugelassenen \`headers\` (\`crawler-charged\`) an ${where} hängen`,
		'durchlassen, nichts hinzufügen'
	];
}

export const PPC_NOTE =
	'Aus der `headers`-Map von Decide werden nur unbedenkliche Einträge übernommen: Namen, die `^crawler-[a-z0-9-]{1,48}$` entsprechen (ohne Groß-/Kleinschreibung), Werte aus höchstens 256 druckbaren ASCII-Zeichen (kein CR, LF oder NUL), höchstens 8 Einträge – `Set-Cookie`, `Location`, `Content-Type` und alles andere fällt weg. Der `body` von Decide wird verwendet, wenn er höchstens 2048 Bytes (UTF-8) hat, mit angehängter Request-ID; sonst der Standardtext. Eine Charge-Entscheidung wird nie gecacht.';

export const EVENTS_INTRO = 'Jede Event-Zeile enthält genau diese Felder:';
export const EVENTS_HEAD = ['Feld', 'Inhalt'];
export const ROW_RID = ['`rid`', 'Request-ID (auch als `X-Fencepost-Request-Id` gesendet)'];
export const ROW_TS_MS = ['`ts`', 'Millisekunden seit der Epoche'];
export const ROW_IP_UA = ['`ip`, `ua`', 'Client-IP und User-Agent, wie erfasst'];
export const ROW_IP_UA_1 = ['`ip`, `ua`', 'Client-IP und User-Agent, wie erfasst (Verhalten 1)'];
export const ROW_PATH = ['`path`, `method`', 'Pfad und Methode der Anfrage'];
export const ROW_CHARGED = [
	'`charged`',
	'nur bei Pay-per-Crawl-Entscheidungen (Beta): `true` für ein berechnetes Zulassen, sonst `false`'
];
export const ROW_REFERER = [
	'`referer_host`',
	'Host eines Referers von einer anderen Website, sonst `""`'
];
export const ROW_SAMPLE = [
	'`sample_rate`',
	'für wie viele Anfragen die Zeile steht: `10` bei einem Stichproben-Zulassen, sonst `1`'
];

export const REFERER_HOST =
	'`referer_host` ist nur der Host eines `http(s)`-Referers – kleingeschrieben, ohne Port, ohne führendes `www.` – und `""`, wenn der Referer auf den Host der Anfrage selbst zeigt. Pfad und Query des Referers kommen nie in ein Event.';

export const IP_REDUCED =
	'Die Decision-API kürzt `ip` auf das /24- bzw. /48-Präfix und ersetzt `ua` durch einen Hash, bevor etwas gespeichert wird, und bindet die Zeile an die Website der Lizenz. Details unter [Datenschutz & Daten](/docs/privacy#event-rows).';

/** The paragraph on `trustedProxies`; `peer` names where the socket address comes from. */
export function proxiesIntro(option: string, peer: string): string {
	return `\`${option}\` nennt die Proxys, deren \`X-Forwarded-For\`-Einträgen geglaubt wird: CIDRs oder Adressen, \`loopback\`, \`private\` oder eine Plattform, deren Client-IP-Header verbindlich ist (\`cloudflare\` → \`CF-Connecting-IP\`, \`vercel\` → \`X-Vercel-Forwarded-For\`, \`fly\` → \`Fly-Client-IP\`, \`netlify\` → \`X-Nf-Client-Connection-Ip\`). Liegt die Gegenstelle (${peer}) außerhalb der vertrauten Bereiche, ist sie der Client; sonst wird \`X-Forwarded-For\` von rechts gelesen, und die erste nicht vertraute Adresse gilt. Genaue Regeln, Voreinstellungen und die gemeinsamen Testvektoren: [Proxys und weitergeleitete Header](/docs/connectivity#proxies).`;
}

export const MODE_ROW =
	'`"monitor"` (nur protokollieren, nie eingreifen) oder `"enforce"` (Entscheidungen umsetzen) ist der Standard für Entscheidungen ohne eigenen Modus (Fast Path, fail-open): Sobald die Decision-API einen Modus liefert – den der Routenregel aus dem Dashboard –, folgt das SDK ihm. `"off"` ist der Notschalter: Das SDK tut nichts, ohne API-Aufrufe, Events oder Header. Jeder andere Wert bedeutet `"monitor"`.';

export const DECISION_ROWS = {
	verdict: '`allow` | `limit` | `cache` | `tarpit` | `block`',
	mode: 'wirksamer Modus: der der Decision-API, sonst der konfigurierte (`monitor` setzt nie durch; `off`, wenn ausgeschaltet)',
	source: '`fastpath` | `cache` | `api` | `error` | `noop` | `bypass` | `off`'
};

export const FAIL_OPEN_LICENSE =
	'Lizenzprobleme (402, Ablauf, nicht erreichbare API) machen das SDK zu einem wirkungslosen Durchreicher mit stündlicher Warnung.';
