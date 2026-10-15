import type { Translation } from '../types';

/** Shared chart components: table toggles, tooltips, screen-reader labels. */
export const en = {
	'chart.viewTable': 'View as table',
	'chart.viewChart': 'View as chart',
	'chart.bucket': 'Bucket',
	'chart.total': 'total',
	'chart.openRequests': '{label}. Open these requests',
	'chart.barLabel': '{x}: {parts}, total {total}',
	'chart.score': 'Score',
	'chart.band': 'Band',
	'chart.requests': 'Requests',
	'chart.share': 'Share',
	'chart.requestsLower': 'requests',
	'chart.shareLower': 'share',
	'chart.scoreRange': 'score {from}–{to}',
	'chart.binLabel': 'score {from}–{to} ({band}): {count} requests, {pct}',
	'chart.legend': 'Series (toggle visibility)'
};

export const de: Translation<typeof en> = {
	'chart.viewTable': 'Als Tabelle anzeigen',
	'chart.viewChart': 'Als Diagramm anzeigen',
	'chart.bucket': 'Intervall',
	'chart.total': 'gesamt',
	'chart.openRequests': '{label}. Diese Anfragen öffnen',
	'chart.barLabel': '{x}: {parts}, gesamt {total}',
	'chart.score': 'Score',
	'chart.band': 'Bereich',
	'chart.requests': 'Anfragen',
	'chart.share': 'Anteil',
	'chart.requestsLower': 'Anfragen',
	'chart.shareLower': 'Anteil',
	'chart.scoreRange': 'Score {from}–{to}',
	'chart.binLabel': 'Score {from}–{to} ({band}): {count} Anfragen, {pct}',
	'chart.legend': 'Datenreihen (Sichtbarkeit umschalten)'
};
