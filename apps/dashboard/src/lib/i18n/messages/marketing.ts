import type { Translation } from '../types';

/** Marketing illustrations: globe, marquee, verdict feed, policy flip. */
export const en = {
	'mkt.pause': 'Pause animations',
	'mkt.play': 'Play animations',
	'mkt.globe':
		'A wireframe globe with small hub dots at world cities. Requests travel between hubs along raised arcs, colored green when allowed, amber when rate-limited and red when blocked; blocked ones stop just short while a fence pane briefly tints red.',
	'mkt.marquee': 'Crawler families Fencepost identifies by name',
	'mkt.verdicts': 'verdicts',
	'mkt.allowed': 'allowed',
	'mkt.blocked': 'blocked',
	'mkt.limited': 'limited',
	'mkt.illustration': 'Illustration — not live data',
	'mkt.feedLabel': 'Example verdict stream (illustration)',
	'mkt.routeRule': 'route rule',
	'mkt.blockUnverified': 'block · unverified AI crawlers',
	'mkt.monitor': 'monitor',
	'mkt.enforce': 'enforce',
	'mkt.thisMonth': 'requests this month',
	'mkt.wouldHave': 'would have blocked'
};

export const de: Translation<typeof en> = {
	'mkt.pause': 'Animationen anhalten',
	'mkt.play': 'Animationen abspielen',
	'mkt.globe':
		'Ein Drahtgitter-Globus mit kleinen Knotenpunkten an Städten weltweit. Anfragen wandern auf gewölbten Bögen zwischen den Knoten: grün, wenn zugelassen, bernsteinfarben, wenn gedrosselt, rot, wenn blockiert; blockierte enden kurz vor dem Ziel, während ein Zaunfeld kurz rot aufleuchtet.',
	'mkt.marquee': 'Crawler-Familien, die Fencepost mit Namen erkennt',
	'mkt.verdicts': 'Entscheidungen',
	'mkt.allowed': 'zugelassen',
	'mkt.blocked': 'blockiert',
	'mkt.limited': 'gedrosselt',
	'mkt.illustration': 'Illustration – keine Live-Daten',
	'mkt.feedLabel': 'Beispielhafter Entscheidungsstrom (Illustration)',
	'mkt.routeRule': 'Routenregel',
	'mkt.blockUnverified': 'blockieren · nicht verifizierte KI-Crawler',
	'mkt.monitor': 'Überwachen',
	'mkt.enforce': 'Durchsetzen',
	'mkt.thisMonth': 'Anfragen diesen Monat',
	'mkt.wouldHave': 'hätte blockiert'
};
