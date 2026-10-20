import type { Translation } from '../types';

/** Org-wide two-factor requirement (Settings, the (app) shell gate) and data-subject requests by IP prefix. */
export const en = {
	'dsr.nav': 'Data requests',
	'dsr.title': 'Data-subject requests by IP address',
	'dsr.intro':
		"Visitor data is stored only by network: the /24 (IPv4) or /48 (IPv6) the request came from, never the address. Enter the address from the request or one of those networks; the search runs in each site's own data region and changes nothing.",
	'dsr.prefixLabel': 'IP address or network',
	'dsr.scope': 'Sites',
	'dsr.allSites': 'All sites of this organisation',
	'dsr.search': 'Search',
	'dsr.network': 'Network searched:',
	'dsr.site': 'Site',
	'dsr.region': 'Region',
	'dsr.events': 'Events',
	'dsr.ledger': 'Crawl ledger',
	'dsr.features': 'Model features',
	'dsr.firstSeen': 'First seen',
	'dsr.lastSeen': 'Last seen',
	'dsr.absent': 'not in this store',
	'dsr.notConfigured': 'No analytics store is configured for this region; nothing was searched.',
	'dsr.noStore':
		"No analytics store is configured for these sites' region, so there is no visitor data to search or delete here.",
	'dsr.someUnsearched': {
		one: '{count} site was not searched: its region has no analytics store configured.',
		other: '{count} sites were not searched: their region has no analytics store configured.'
	},
	'dsr.nothing': 'Nothing is stored for this network.',
	'dsr.willDelete': {
		one: 'Deleting removes {count} row for good.',
		other: 'Deleting removes {count} rows for good.'
	},
	'dsr.typeToConfirm': 'Type {prefix} to confirm',
	'dsr.delete': 'Delete these rows',
	'dsr.notCovered':
		'Hourly totals hold no network and stay; crawl-ledger rows older than the 30-day event retention can no longer be tied to a network; backups follow their own retention.',
	'dsr.deleted': {
		one: '{count} row of {prefix} was deleted.',
		other: '{count} rows of {prefix} were deleted.'
	},
	'dsr.receiptId': 'Confirmation',
	'dsr.download': 'Download confirmation (JSON)',
	'dsr.failed': 'The request could not be completed.',
	'dsr.ownersOnly': 'Only owners can search and delete visitor data.',
	'orgmfa.nav': 'Two-factor rule',
	'orgmfa.title': 'Require two-factor authentication',
	'orgmfa.intro':
		'Every member must use an authenticator app to sign in. After the grace period, members without two-factor can only open the setup screen until they finish it. Management tokens are not affected.',
	'orgmfa.on': 'Required',
	'orgmfa.off': 'Not required',
	'orgmfa.offBody': 'Members decide for themselves whether they use two-factor authentication.',
	'orgmfa.enforced': 'Members without two-factor can only open the setup screen.',
	'orgmfa.graceUntil': 'Members without two-factor have until {date} to set it up.',
	'orgmfa.allHave': 'Every member uses two-factor authentication.',
	'orgmfa.without': {
		one: '{count} member does not use two-factor authentication yet.',
		other: '{count} members do not use two-factor authentication yet.'
	},
	'orgmfa.grace': 'Grace period',
	'orgmfa.graceNone': 'None (applies at once)',
	'orgmfa.graceDays': { one: '{count} day', other: '{count} days' },
	'orgmfa.turnOn': 'Require two-factor',
	'orgmfa.turnOff': 'Stop requiring',
	'orgmfa.changeGrace': 'Change grace period',
	'orgmfa.ownFirst': 'Turn on two-factor authentication for your own account first.',
	'orgmfa.ownFirstLink': 'Set it up',
	'orgmfa.ownersOnly': 'Only owners can change this setting.',
	'orgmfa.confirmNow': {
		one: '{count} member without two-factor will be limited to the setup screen at once and gets an email.',
		other:
			'{count} members without two-factor will be limited to the setup screen at once and get an email.'
	},
	'orgmfa.confirmGrace': {
		one: '{count} member without two-factor gets an email and has {days} days to set it up.',
		other: '{count} members without two-factor get an email and have {days} days to set it up.'
	},
	'orgmfa.confirmOff': 'Members will no longer need two-factor authentication to use Fencepost.',
	'orgmfa.failed': 'The setting could not be saved.',
	'orgmfa.tokens': 'Management tokens keep working whatever this setting says.',
	'orgmfa.column': 'Two-factor',
	'orgmfa.memberOn': 'on',
	'orgmfa.memberOff': 'off',
	'orgmfa.gateTitle': 'Set up two-factor authentication',
	'orgmfa.gateBody':
		'Your organisation requires two-factor authentication. Set it up below; the dashboard opens again as soon as it is on.',
	'orgmfa.banner': 'Your organisation requires two-factor authentication from {date}.',
	'orgmfa.setUpNow': 'Set it up now'
};

export const de: Translation<typeof en> = {
	'dsr.nav': 'Auskunftsanfragen',
	'dsr.title': 'Anfragen betroffener Personen nach IP-Adresse',
	'dsr.intro':
		'Besucherdaten werden nur nach Netz gespeichert: dem /24 (IPv4) oder /48 (IPv6), aus dem die Anfrage kam, nie die Adresse selbst. Geben Sie die Adresse aus der Anfrage oder eines dieser Netze ein; die Suche läuft in der Datenregion der jeweiligen Website und ändert nichts.',
	'dsr.prefixLabel': 'IP-Adresse oder Netz',
	'dsr.scope': 'Websites',
	'dsr.allSites': 'Alle Websites dieser Organisation',
	'dsr.search': 'Suchen',
	'dsr.network': 'Gesuchtes Netz:',
	'dsr.site': 'Website',
	'dsr.region': 'Region',
	'dsr.events': 'Ereignisse',
	'dsr.ledger': 'Crawl-Ledger',
	'dsr.features': 'Modellmerkmale',
	'dsr.firstSeen': 'Zuerst gesehen',
	'dsr.lastSeen': 'Zuletzt gesehen',
	'dsr.absent': 'nicht in diesem Speicher',
	'dsr.notConfigured':
		'Für diese Region ist kein Analysespeicher eingerichtet; es wurde nichts durchsucht.',
	'dsr.noStore':
		'Für die Region dieser Websites ist kein Analysespeicher eingerichtet, daher gibt es hier keine Besucherdaten zu durchsuchen oder zu löschen.',
	'dsr.someUnsearched': {
		one: '{count} Website wurde nicht durchsucht: Für ihre Region ist kein Analysespeicher eingerichtet.',
		other:
			'{count} Websites wurden nicht durchsucht: Für ihre Region ist kein Analysespeicher eingerichtet.'
	},
	'dsr.nothing': 'Für dieses Netz ist nichts gespeichert.',
	'dsr.willDelete': {
		one: 'Das Löschen entfernt {count} Zeile endgültig.',
		other: 'Das Löschen entfernt {count} Zeilen endgültig.'
	},
	'dsr.typeToConfirm': 'Geben Sie zur Bestätigung {prefix} ein',
	'dsr.delete': 'Diese Zeilen löschen',
	'dsr.notCovered':
		'Stündliche Summen enthalten kein Netz und bleiben; Crawl-Ledger-Zeilen, die älter als die 30-tägige Aufbewahrung der Ereignisse sind, lassen sich keinem Netz mehr zuordnen; Backups folgen ihrer eigenen Aufbewahrungsfrist.',
	'dsr.deleted': {
		one: '{count} Zeile von {prefix} wurde gelöscht.',
		other: '{count} Zeilen von {prefix} wurden gelöscht.'
	},
	'dsr.receiptId': 'Bestätigung',
	'dsr.download': 'Bestätigung herunterladen (JSON)',
	'dsr.failed': 'Die Anfrage konnte nicht abgeschlossen werden.',
	'dsr.ownersOnly': 'Nur Inhaber können Besucherdaten durchsuchen und löschen.',
	'orgmfa.nav': 'Zwei-Faktor-Pflicht',
	'orgmfa.title': 'Zwei-Faktor-Authentifizierung verlangen',
	'orgmfa.intro':
		'Jedes Mitglied muss sich mit einer Authenticator-App anmelden. Nach der Übergangsfrist können Mitglieder ohne Zwei-Faktor-Authentifizierung nur noch die Einrichtung öffnen, bis sie diese abgeschlossen haben. Management-Tokens sind nicht betroffen.',
	'orgmfa.on': 'Verpflichtend',
	'orgmfa.off': 'Freiwillig',
	'orgmfa.offBody':
		'Mitglieder entscheiden selbst, ob sie die Zwei-Faktor-Authentifizierung nutzen.',
	'orgmfa.enforced':
		'Mitglieder ohne Zwei-Faktor-Authentifizierung können nur noch die Einrichtung öffnen.',
	'orgmfa.graceUntil':
		'Mitglieder ohne Zwei-Faktor-Authentifizierung haben bis {date} Zeit, sie einzurichten.',
	'orgmfa.allHave': 'Alle Mitglieder nutzen die Zwei-Faktor-Authentifizierung.',
	'orgmfa.without': {
		one: '{count} Mitglied nutzt die Zwei-Faktor-Authentifizierung noch nicht.',
		other: '{count} Mitglieder nutzen die Zwei-Faktor-Authentifizierung noch nicht.'
	},
	'orgmfa.grace': 'Übergangsfrist',
	'orgmfa.graceNone': 'Keine (gilt sofort)',
	'orgmfa.graceDays': { one: '{count} Tag', other: '{count} Tage' },
	'orgmfa.turnOn': 'Zwei-Faktor verlangen',
	'orgmfa.turnOff': 'Nicht mehr verlangen',
	'orgmfa.changeGrace': 'Übergangsfrist ändern',
	'orgmfa.ownFirst':
		'Aktivieren Sie zuerst die Zwei-Faktor-Authentifizierung für Ihr eigenes Konto.',
	'orgmfa.ownFirstLink': 'Jetzt einrichten',
	'orgmfa.ownersOnly': 'Nur Inhaber können diese Einstellung ändern.',
	'orgmfa.confirmNow': {
		one: '{count} Mitglied ohne Zwei-Faktor-Authentifizierung kann sofort nur noch die Einrichtung öffnen und erhält eine E-Mail.',
		other:
			'{count} Mitglieder ohne Zwei-Faktor-Authentifizierung können sofort nur noch die Einrichtung öffnen und erhalten eine E-Mail.'
	},
	'orgmfa.confirmGrace': {
		one: '{count} Mitglied ohne Zwei-Faktor-Authentifizierung erhält eine E-Mail und hat {days} Tage Zeit für die Einrichtung.',
		other:
			'{count} Mitglieder ohne Zwei-Faktor-Authentifizierung erhalten eine E-Mail und haben {days} Tage Zeit für die Einrichtung.'
	},
	'orgmfa.confirmOff':
		'Mitglieder brauchen dann keine Zwei-Faktor-Authentifizierung mehr, um Fencepost zu nutzen.',
	'orgmfa.failed': 'Die Einstellung konnte nicht gespeichert werden.',
	'orgmfa.tokens': 'Management-Tokens funktionieren unabhängig von dieser Einstellung weiter.',
	'orgmfa.column': 'Zwei-Faktor',
	'orgmfa.memberOn': 'an',
	'orgmfa.memberOff': 'aus',
	'orgmfa.gateTitle': 'Zwei-Faktor-Authentifizierung einrichten',
	'orgmfa.gateBody':
		'Ihre Organisation verlangt die Zwei-Faktor-Authentifizierung. Richten Sie sie unten ein; das Dashboard öffnet sich wieder, sobald sie aktiv ist.',
	'orgmfa.banner': 'Ihre Organisation verlangt ab {date} die Zwei-Faktor-Authentifizierung.',
	'orgmfa.setUpNow': 'Jetzt einrichten'
};
