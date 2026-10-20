import type { Translation } from '../types';

/** Org-wide two-factor requirement (Settings → Organization, the (app) shell gate). */
export const en = {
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
