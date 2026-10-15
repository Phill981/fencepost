import type { Translation } from '../types';

/** App shell: rail navigation, site switcher, user menu. */
export const en = {
	'nav.primary': 'Primary',
	'nav.site': 'Site',
	'nav.portfolio': 'Portfolio',
	'nav.overview': 'Overview',
	'nav.traffic': 'Traffic',
	'nav.bots': 'Bots',
	'nav.policies': 'Policies',
	'nav.blocked': 'Blocked',
	'nav.visibility': 'AI visibility',
	'nav.analyticsCheck': 'Analytics check',
	'nav.monetize': 'Pay-per-crawl',
	'nav.flagged': 'Flagged',
	'nav.install': 'Install',
	'nav.alerts': 'Alerts',
	'nav.billing': 'Billing',
	'nav.settings': 'Settings',
	'nav.flaggedCount': { one: '{count} flagged request', other: '{count} flagged requests' },
	'nav.shortcut': 'Shortcut: g then {key}',
	'menu.account': 'Account menu',
	'menu.noOrg': 'No organisation',
	'menu.settings': 'Settings',
	'menu.signOut': 'Sign out',
	'menu.language': 'Language'
};

export const de: Translation<typeof en> = {
	'nav.primary': 'Hauptnavigation',
	'nav.site': 'Website',
	'nav.portfolio': 'Portfolio',
	'nav.overview': 'Übersicht',
	'nav.traffic': 'Traffic',
	'nav.bots': 'Bots',
	'nav.policies': 'Richtlinien',
	'nav.blocked': 'Blockiert',
	'nav.visibility': 'KI-Sichtbarkeit',
	'nav.analyticsCheck': 'Analytics-Check',
	'nav.monetize': 'Pay-per-Crawl',
	'nav.flagged': 'Markiert',
	'nav.install': 'Installation',
	'nav.alerts': 'Alarme',
	'nav.billing': 'Abrechnung',
	'nav.settings': 'Einstellungen',
	'nav.flaggedCount': { one: '{count} markierte Anfrage', other: '{count} markierte Anfragen' },
	'nav.shortcut': 'Tastenkürzel: g, dann {key}',
	'menu.account': 'Kontomenü',
	'menu.noOrg': 'Keine Organisation',
	'menu.settings': 'Einstellungen',
	'menu.signOut': 'Abmelden',
	'menu.language': 'Sprache'
};
