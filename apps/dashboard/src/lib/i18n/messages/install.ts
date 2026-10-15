import type { Translation } from '../types';

export const en = {
	'install.title': 'Install',
	'install.sdkDocs': 'SDK docs',
	'install.addSdk': 'Add the SDK',
	'install.explain1':
		'The SDK classifies every request locally against the fast-path table and applies your',
	'install.policies': 'policies',
	'install.explain2': '; verdicts stream back here.',
	'install.siteKey': 'Site key',
	'install.mask': 'Mask',
	'install.reveal': 'Reveal',
	'install.copyKey': 'Copy site key',
	'install.rotate': 'Rotate',
	'install.rotateSummary':
		'Rotate the site key — every deployed SDK keeps working for 24 h on the old key, then must use the new one.',
	'install.rotateKey': 'Rotate key',
	'install.sdkStatus': 'SDK status',
	'install.heartbeat': 'heartbeat',
	'install.sdkVersion': 'sdk version',
	'install.fastPath': 'fast-path table',
	'install.frameworks': 'Framework',
	'install.copySnippet': 'Copy snippet',
	'install.copiedAnnounce': 'Copied to the clipboard'
};

export const de: Translation<typeof en> = {
	'install.title': 'Installation',
	'install.sdkDocs': 'SDK-Doku',
	'install.addSdk': 'SDK einbinden',
	'install.explain1':
		'Das SDK klassifiziert jede Anfrage lokal anhand der Fast-Path-Tabelle und wendet Ihre',
	'install.policies': 'Richtlinien',
	'install.explain2': ' an; die Entscheidungen fließen hierher zurück.',
	'install.siteKey': 'Site-Key',
	'install.mask': 'Verbergen',
	'install.reveal': 'Anzeigen',
	'install.copyKey': 'Site-Key kopieren',
	'install.rotate': 'Rotieren',
	'install.rotateSummary':
		'Site-Key rotieren – jedes ausgerollte SDK funktioniert noch 24 h mit dem alten Schlüssel und muss danach den neuen verwenden.',
	'install.rotateKey': 'Schlüssel rotieren',
	'install.sdkStatus': 'SDK-Status',
	'install.heartbeat': 'Heartbeat',
	'install.sdkVersion': 'SDK-Version',
	'install.fastPath': 'Fast-Path-Tabelle',
	'install.frameworks': 'Framework',
	'install.copySnippet': 'Snippet kopieren',
	'install.copiedAnnounce': 'In die Zwischenablage kopiert'
};
