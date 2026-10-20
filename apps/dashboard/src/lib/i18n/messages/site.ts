import type { Translation } from '../types';

/** Marketing site shell: header, footer. */
export const en = {
	'site.nav': 'Site',
	'site.howItWorks': 'How it works',
	'site.bots': 'Bots',
	'site.pricing': 'Pricing',
	'site.docs': 'Docs',
	'site.status': 'Status',
	'site.signIn': 'Sign in',
	'site.signUp': 'Get started',
	'site.toApp': 'Continue to Fencepost',
	'site.footer': 'Footer',
	'site.builtIn': 'Built in Vienna',
	'site.legal': 'Legal',
	'site.imprint': 'Impressum',
	'site.terms': 'Terms',
	'site.privacy': 'Privacy',
	'site.home': 'Fencepost home',
	'site.product': 'Product',
	'site.radar': 'Radar',
	'site.agencies': 'For agencies',
	'site.gdpr': 'GDPR',
	'site.resources': 'Guides',
	'site.botDirectory': 'Bot directory',
	// Shown in the suggested language, on a page whose URL fixes the other one.
	'site.langHint': 'This page is also available in English.',
	'site.langHintGo': 'Read it in English',
	'site.langHintDismiss': 'Dismiss',
	'site.langHintLabel': 'Language suggestion',
	/** Badge on a directory page's OG image card. */
	'site.ogDefault': 'Default: {action}'
};

export const de: Translation<typeof en> = {
	'site.nav': 'Website',
	'site.howItWorks': 'So funktioniert es',
	'site.bots': 'Bots',
	'site.pricing': 'Preise',
	'site.docs': 'Doku',
	'site.status': 'Status',
	'site.signIn': 'Anmelden',
	'site.signUp': 'Registrieren',
	'site.toApp': 'Weiter zu Fencepost',
	'site.footer': 'Fußzeile',
	'site.builtIn': 'Entwickelt in Wien',
	'site.legal': 'Rechtliches',
	'site.imprint': 'Impressum',
	'site.terms': 'AGB',
	'site.privacy': 'Datenschutz',
	'site.home': 'Fencepost Startseite',
	'site.product': 'Produkt',
	'site.radar': 'Radar',
	'site.agencies': 'Für Agenturen',
	'site.gdpr': 'DSGVO',
	'site.resources': 'Leitfäden',
	'site.botDirectory': 'Bot-Verzeichnis',
	'site.langHint': 'Diese Seite gibt es auch auf Deutsch.',
	'site.langHintGo': 'Auf Deutsch lesen',
	'site.langHintDismiss': 'Ausblenden',
	'site.langHintLabel': 'Sprachvorschlag',
	'site.ogDefault': 'Standard: {action}'
};
