import type { Translation } from '../types';

/** Blocked screen and its plain-language helpers (src/lib/api/blocked.ts). */
export const en = {
	'blocked.title': 'Blocked',
	'blocked.rejected': 'Could not apply {action} to {id} — the control plane rejected it.',
	'blocked.cleared':
		'Override on {family} cleared — route rules and site defaults apply again. SDKs pick this up within ~60 s.',
	'blocked.setTo':
		'{family} is now set to {action} site-wide{version}. SDKs pick this up within ~60 s.',
	'blocked.versionParen': ' (policy v{version})',
	'blocked.tabs': 'Blocked view',
	'blocked.tabFamilies': 'Blocked families',
	'blocked.tabAllowlist': 'Allowlist',
	'blocked.loading': 'loading…',
	'blocked.empty': 'Nothing blocked or limited',
	'blocked.emptyBody':
		'When the policy blocks or rate-limits a bot family, it shows up here with the rule that fired — and a one-click way to override it.',
	'blocked.allowEmpty': 'Nothing allowlisted',
	'blocked.allowEmptyBody':
		'Allowlist entries always pass, before any override, route rule or site default. Add them on the Policies screen.',
	'blocked.kind': 'Kind',
	'blocked.value': 'Value',
	'blocked.allowHint':
		'Allowlist entries outrank everything on this screen — allowlist > override > route rule > site default.',
	'blocked.editAllowlist': 'Edit the allowlist in Policies',
	'blocked.opt.allow': 'Allow',
	'blocked.opt.limit': 'Limit',
	'blocked.opt.block': 'Block',
	'blocked.opt.clear': 'Clear override',
	'blocked.colFamily': 'Family',
	'blocked.colOperator': 'Operator',
	'blocked.colWhy': 'Why',
	'blocked.colAction': 'Action',
	'blocked.colBlocked': 'Blocked',
	'blocked.colLimited': 'Limited',
	'blocked.colVolume': 'Volume',
	'blocked.colLastSeen': 'Last seen',
	'blocked.colOverride': 'Override',
	'blocked.barLabel': '{blocked} blocked, {limited} limited',
	'blocked.overrideFor': 'Override for {id}',
	'blocked.change': 'change…',
	'blocked.hint':
		'{n} requests blocked or limited in the selected range. An override applies site-wide and ships to SDKs within ~60 s; precedence: allowlist > override > route rule > site default.',
	'blocked.verb.allow': 'Allowed',
	'blocked.verb.block': 'Blocked',
	'blocked.verb.limit': 'Rate-limited',
	'blocked.verb.cache': 'Served from cache',
	'blocked.verb.tarpit': 'Tarpitted',
	'blocked.byOverride': '{verb} by a site-wide override (set here)',
	'blocked.byRoute': '{verb} by the {route} route rule',
	'blocked.byDefault': '{verb} by the site default for {group}',
	'blocked.perDay': '~{n} requests/day',
	'blocked.clearSummary':
		'Clear the site-wide override on {id} — route rules and site defaults apply again, {volume}',
	'blocked.replaces': 'replaces the current {action} override',
	'blocked.overridesRoute': 'overrides the {route} {action} rule',
	'blocked.overridesDefault': 'overrides the {action} site default',
	'blocked.summary': '{verb} {id} site-wide — {overrides}, {volume}'
};

export const de: Translation<typeof en> = {
	'blocked.title': 'Blockiert',
	'blocked.rejected':
		'{action} konnte nicht auf {id} angewendet werden – die Control Plane hat es abgelehnt.',
	'blocked.cleared':
		'Ausnahme für {family} aufgehoben – Routenregeln und Standardrichtlinie gelten wieder. Die SDKs übernehmen das innerhalb von ~60 s.',
	'blocked.setTo':
		'{family} ist jetzt auf der ganzen Website auf „{action}“ gesetzt{version}. Die SDKs übernehmen das innerhalb von ~60 s.',
	'blocked.versionParen': ' (Richtlinie v{version})',
	'blocked.tabs': 'Ansicht Blockiert',
	'blocked.tabFamilies': 'Blockierte Familien',
	'blocked.tabAllowlist': 'Zulassungsliste',
	'blocked.loading': 'wird geladen …',
	'blocked.empty': 'Nichts blockiert oder gedrosselt',
	'blocked.emptyBody':
		'Wenn die Richtlinie eine Bot-Familie blockiert oder drosselt, erscheint sie hier mit der auslösenden Regel – und einer Ausnahme per Klick.',
	'blocked.allowEmpty': 'Nichts auf der Zulassungsliste',
	'blocked.allowEmptyBody':
		'Einträge der Zulassungsliste kommen immer durch – vor jeder Ausnahme, Routenregel oder Standardrichtlinie. Hinzufügen können Sie sie unter Richtlinien.',
	'blocked.kind': 'Art',
	'blocked.value': 'Wert',
	'blocked.allowHint':
		'Die Zulassungsliste hat Vorrang vor allem auf dieser Seite – Zulassungsliste > Ausnahme > Routenregel > Standardrichtlinie.',
	'blocked.editAllowlist': 'Zulassungsliste unter Richtlinien bearbeiten',
	'blocked.opt.allow': 'Zulassen',
	'blocked.opt.limit': 'Drosseln',
	'blocked.opt.block': 'Blockieren',
	'blocked.opt.clear': 'Ausnahme aufheben',
	'blocked.colFamily': 'Familie',
	'blocked.colOperator': 'Betreiber',
	'blocked.colWhy': 'Grund',
	'blocked.colAction': 'Aktion',
	'blocked.colBlocked': 'Blockiert',
	'blocked.colLimited': 'Gedrosselt',
	'blocked.colVolume': 'Volumen',
	'blocked.colLastSeen': 'Zuletzt gesehen',
	'blocked.colOverride': 'Ausnahme',
	'blocked.barLabel': '{blocked} blockiert, {limited} gedrosselt',
	'blocked.overrideFor': 'Ausnahme für {id}',
	'blocked.change': 'ändern …',
	'blocked.hint':
		'{n} Anfragen im gewählten Zeitraum blockiert oder gedrosselt. Eine Ausnahme gilt für die ganze Website und erreicht die SDKs innerhalb von ~60 s; Vorrang: Zulassungsliste > Ausnahme > Routenregel > Standardrichtlinie.',
	'blocked.verb.allow': 'Zugelassen',
	'blocked.verb.block': 'Blockiert',
	'blocked.verb.limit': 'Gedrosselt',
	'blocked.verb.cache': 'Aus dem Cache bedient',
	'blocked.verb.tarpit': 'Per Tarpit ausgebremst',
	'blocked.byOverride': '{verb} durch eine websiteweite Ausnahme (hier gesetzt)',
	'blocked.byRoute': '{verb} durch die Routenregel {route}',
	'blocked.byDefault': '{verb} durch die Standardrichtlinie für {group}',
	'blocked.perDay': '~{n} Anfragen/Tag',
	'blocked.clearSummary':
		'Websiteweite Ausnahme für {id} aufheben – Routenregeln und Standardrichtlinie gelten wieder, {volume}',
	'blocked.replaces': 'ersetzt die aktuelle Ausnahme „{action}“',
	'blocked.overridesRoute': 'übersteuert die Regel {route} ({action})',
	'blocked.overridesDefault': 'übersteuert die Standardrichtlinie „{action}“',
	'blocked.summary': '{id} auf der ganzen Website: {verb} – {overrides}, {volume}'
};
