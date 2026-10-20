import type { Translation } from '../types';

/** The app's re-acceptance dialog after a material change to the terms or privacy policy. */
export const en = {
	'legalLive.title': 'Our terms have changed',
	'legalLive.lede':
		'We made a material change. Please read the summary and confirm the new version to keep using Fencepost.',
	'legalLive.version': 'Version {version}, effective from {date}',
	'legalLive.accept': 'Accept and continue',
	'legalLive.signOut': 'Sign out',
	'legalLive.acceptFailed': 'That did not work. Check your connection and try again.'
} as const;

export const de: Translation<typeof en> = {
	'legalLive.title': 'Unsere Bedingungen haben sich geändert',
	'legalLive.lede':
		'Wir haben eine wesentliche Änderung vorgenommen. Bitte lesen Sie die Zusammenfassung und bestätigen Sie die neue Version, um Fencepost weiter zu nutzen.',
	'legalLive.version': 'Version {version}, gültig ab {date}',
	'legalLive.accept': 'Zustimmen und weiter',
	'legalLive.signOut': 'Abmelden',
	'legalLive.acceptFailed':
		'Das hat nicht geklappt. Prüfen Sie Ihre Verbindung und versuchen Sie es erneut.'
};
