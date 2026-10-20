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
	'install.hbOk': 'Connected',
	'install.hbStale': 'Stale',
	'install.hbNever': 'Never seen',
	'install.hbOkHint': 'The SDK reported within the last 10 minutes.',
	'install.hbStaleHint':
		'No report from the SDK for more than 10 minutes. Check the deployment and its key.',
	'install.hbStaleIdle':
		'An SDK on a long-running server (Node.js, Python, Go, Ruby) sends a keep-alive every 5 minutes, so an idle site stays connected. Serverless and edge installs (Vercel, Next.js middleware on the edge runtime, Cloudflare Workers, AWS Lambda) cannot run in the background and only report while they serve requests: an idle site shows stale there. With PHP, run the keep-alive from cron or your scheduler every 5 minutes (see the SDK docs).',
	'install.hbNeverHint':
		'The SDK has never reported for this site. Install it with the site key and send a request through it.',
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
	'install.hbOk': 'Verbunden',
	'install.hbStale': 'Veraltet',
	'install.hbNever': 'Nie gesehen',
	'install.hbOkHint': 'Das SDK hat sich in den letzten 10 Minuten gemeldet.',
	'install.hbStaleHint':
		'Seit über 10 Minuten keine Meldung vom SDK. Prüfen Sie das Deployment und seinen Schlüssel.',
	'install.hbStaleIdle':
		'Ein SDK auf einem dauerhaft laufenden Server (Node.js, Python, Go, Ruby) sendet alle 5 Minuten ein Keep-alive, sodass eine Website ohne Traffic verbunden bleibt. Serverless- und Edge-Installationen (Vercel, Next.js-Middleware in der Edge-Runtime, Cloudflare Workers, AWS Lambda) können nicht im Hintergrund laufen und melden sich nur, während sie Anfragen bedienen: Eine Website ohne Traffic wird dort als veraltet angezeigt. Bei PHP führen Sie das Keep-alive alle 5 Minuten per Cronjob oder Scheduler aus (siehe SDK-Doku).',
	'install.hbNeverHint':
		'Das SDK hat sich für diese Website noch nie gemeldet. Installieren Sie es mit dem Site-Key und schicken Sie eine Anfrage hindurch.',
	'install.sdkVersion': 'SDK-Version',
	'install.fastPath': 'Fast-Path-Tabelle',
	'install.frameworks': 'Framework',
	'install.copySnippet': 'Snippet kopieren',
	'install.copiedAnnounce': 'In die Zwischenablage kopiert'
};
