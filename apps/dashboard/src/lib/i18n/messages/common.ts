import type { Translation } from '../types';

/** Words shared by every screen: verdicts, actions, groups, time, buttons. */
export const en = {
	'time.agoSeconds': '{n}s ago',
	'time.agoMinutes': '{n}m ago',
	'time.agoHours': '{n}h ago',
	'time.agoDays': '{n}d ago',

	'verdict.human': 'human',
	'verdict.verified_search': 'verified search',
	'verdict.verified_ai_crawler': 'verified AI crawler',
	'verdict.unverified_automation': 'unverified automation',
	'verdict.unknown': 'unknown',

	'action.allow': 'allow',
	'action.limit': 'limit',
	'action.cache': 'cache',
	'action.tarpit': 'tarpit',
	'action.block': 'block',
	'action.charge': 'charge',

	'group.search_engine': 'Search engines',
	'group.ai_training': 'AI training',
	'group.ai_search': 'AI search',
	'group.ai_agent': 'AI agents',
	'group.unverified_automation': 'Unverified automation',
	'group.unknown': 'Unknown',

	'purpose.training': 'training',
	'purpose.search': 'search',
	'purpose.agent': 'agent',

	'common.cancel': 'Cancel',
	'common.confirm': 'Confirm',
	'common.save': 'Save',
	'common.saving': 'Saving…',
	'common.copy': 'Copy',
	'common.copied': 'Copied',
	'common.loading': 'Loading…',
	'common.back': 'Back',
	'common.next': 'Next',
	'common.continue': 'Continue',
	'common.done': 'Done',
	'common.requests': { one: '{count} request', other: '{count} requests' },
	'common.wouldHave': 'would have',
	'common.notFoundTitle': 'Page not found',
	'common.notFoundLede': 'This address does not exist (any more).',
	'common.errorTitle': 'Something went wrong',
	'common.errorLede': 'The page could not be shown. Try again in a moment.',
	'common.toHome': 'Go to the home page',
	'common.unreachable': 'The control plane could not be reached. Try again in a moment.',
	'common.answered': 'The control plane answered {status}.',
	'common.goToInstall': 'Go to Install',
	'common.englishOnly': 'English only',
	'common.vsPrev': 'vs prev',
	'common.trendSparkline': 'trend sparkline',
	'common.trendSummary': 'Trend over {n} buckets: from {from} to {to}, peak {max}',

	'header.timeRange': 'Time range',
	'header.refresh': 'Refresh',
	'header.refreshHint': 'Refresh data (r)',

	'drawer.close': 'Close drawer',
	'drawer.escClose': 'Esc · close',

	'theme.system': 'Theme: system',
	'theme.light': 'Theme: light',
	'theme.dark': 'Theme: dark',
	'theme.nameSystem': 'system',
	'theme.nameLight': 'light',
	'theme.nameDark': 'dark',
	'theme.switchTo': '{current}. Switch to {next}.',
	'theme.clickFor': '{current} (click for {next})',

	'lang.label': 'Language',

	'a11y.skipToContent': 'Skip to content'
};

export const de: Translation<typeof en> = {
	'time.agoSeconds': 'vor {n} s',
	'time.agoMinutes': 'vor {n} min',
	'time.agoHours': 'vor {n} h',
	'time.agoDays': 'vor {n} T.',

	'verdict.human': 'Mensch',
	'verdict.verified_search': 'verifizierte Suche',
	'verdict.verified_ai_crawler': 'verifizierter KI-Crawler',
	'verdict.unverified_automation': 'nicht verifizierter Bot',
	'verdict.unknown': 'unbekannt',

	'action.allow': 'zulassen',
	'action.limit': 'drosseln',
	'action.cache': 'Cache',
	'action.tarpit': 'Tarpit',
	'action.block': 'blockieren',
	'action.charge': 'berechnen',

	'group.search_engine': 'Suchmaschinen',
	'group.ai_training': 'KI-Training',
	'group.ai_search': 'KI-Suche',
	'group.ai_agent': 'KI-Agenten',
	'group.unverified_automation': 'Nicht verifizierte Automatisierung',
	'group.unknown': 'Unbekannt',

	'purpose.training': 'Training',
	'purpose.search': 'Suche',
	'purpose.agent': 'Agent',

	'common.cancel': 'Abbrechen',
	'common.confirm': 'Bestätigen',
	'common.save': 'Speichern',
	'common.saving': 'Wird gespeichert …',
	'common.copy': 'Kopieren',
	'common.copied': 'Kopiert',
	'common.loading': 'Wird geladen …',
	'common.back': 'Zurück',
	'common.next': 'Weiter',
	'common.continue': 'Weiter',
	'common.done': 'Fertig',
	'common.requests': { one: '{count} Anfrage', other: '{count} Anfragen' },
	'common.wouldHave': 'würde',
	'common.notFoundTitle': 'Seite nicht gefunden',
	'common.notFoundLede': 'Diese Adresse gibt es nicht (mehr).',
	'common.errorTitle': 'Etwas ist schiefgelaufen',
	'common.errorLede':
		'Die Seite konnte nicht angezeigt werden. Versuchen Sie es gleich noch einmal.',
	'common.toHome': 'Zur Startseite',
	'common.unreachable':
		'Die Control Plane ist nicht erreichbar. Versuchen Sie es gleich noch einmal.',
	'common.answered': 'Die Control Plane antwortete mit {status}.',
	'common.goToInstall': 'Zur Installation',
	'common.englishOnly': 'Nur auf Englisch',
	'common.vsPrev': 'ggü. Vorperiode',
	'common.trendSparkline': 'Trend-Sparkline',
	'common.trendSummary': 'Trend über {n} Intervalle: von {from} auf {to}, Spitze {max}',

	'header.timeRange': 'Zeitraum',
	'header.refresh': 'Aktualisieren',
	'header.refreshHint': 'Daten aktualisieren (r)',

	'drawer.close': 'Seitenleiste schließen',
	'drawer.escClose': 'Esc · schließen',

	'theme.system': 'Design: System',
	'theme.light': 'Design: hell',
	'theme.dark': 'Design: dunkel',
	'theme.nameSystem': 'System',
	'theme.nameLight': 'hell',
	'theme.nameDark': 'dunkel',
	'theme.switchTo': '{current}. Wechseln zu {next}.',
	'theme.clickFor': '{current} (klicken für {next})',

	'lang.label': 'Sprache',

	'a11y.skipToContent': 'Zum Inhalt springen'
};
