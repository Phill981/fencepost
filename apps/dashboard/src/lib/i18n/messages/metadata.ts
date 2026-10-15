import type { Translation } from '../types';

/** Geography, networks and TLS fingerprint panels. */
export const en = {
	'meta.geoTitle': 'Where it comes from',
	'meta.country': 'Country',
	'meta.requests': 'Requests',
	'meta.share': 'Share',
	'meta.automated': 'Automated',
	'meta.topFamily': 'Top family',
	'meta.geoNote': 'IPs are truncated to /24 before storage; country and ASN come from the prefix.',
	'meta.asnTitle': 'Which networks',
	'meta.network': 'Network',
	'meta.type': 'Type',
	'meta.trend': 'Trend',
	'meta.datacenter': 'datacenter',
	'meta.residential': 'residential',
	'meta.mobile': 'mobile',
	'meta.asnTrend': 'request trend for {asn}',
	'meta.ja4Title': 'TLS fingerprints',
	'meta.uas': 'UAs',
	'meta.families': 'Families',
	'meta.verdicts': 'Verdicts',
	'meta.split': 'allow {allow} · limit {limit} · block {block}',
	'meta.splitLabel': 'verdict split: {split}',
	'meta.uaRotation': 'UA rotation',
	'meta.ja4Note':
		'A browser presents one TLS stack and one user-agent; one fingerprint cycling through many user-agents is a scraper changing its name, not its client.'
};

export const de: Translation<typeof en> = {
	'meta.geoTitle': 'Herkunft',
	'meta.country': 'Land',
	'meta.requests': 'Anfragen',
	'meta.share': 'Anteil',
	'meta.automated': 'Automatisiert',
	'meta.topFamily': 'Top-Familie',
	'meta.geoNote':
		'IP-Adressen werden vor dem Speichern auf /24 gekürzt; Land und ASN stammen aus dem Präfix.',
	'meta.asnTitle': 'Netzwerke',
	'meta.network': 'Netzwerk',
	'meta.type': 'Typ',
	'meta.trend': 'Trend',
	'meta.datacenter': 'Rechenzentrum',
	'meta.residential': 'Privatanschluss',
	'meta.mobile': 'Mobilfunk',
	'meta.asnTrend': 'Anfragetrend für {asn}',
	'meta.ja4Title': 'TLS-Fingerprints',
	'meta.uas': 'UAs',
	'meta.families': 'Familien',
	'meta.verdicts': 'Entscheidungen',
	'meta.split': 'zulassen {allow} · drosseln {limit} · blockieren {block}',
	'meta.splitLabel': 'Verteilung der Entscheidungen: {split}',
	'meta.uaRotation': 'UA-Rotation',
	'meta.ja4Note':
		'Ein Browser zeigt einen TLS-Stack und einen User-Agent; ein Fingerprint, der viele User-Agents durchwechselt, ist ein Scraper, der seinen Namen ändert, nicht seinen Client.'
};
