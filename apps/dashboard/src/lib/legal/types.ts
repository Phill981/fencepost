/** Inline text uses the docs syntax: `code`, **bold**, [label](href). */
export type LegalBlock =
	| { type: 'p'; text: string }
	| { type: 'list'; items: string[] }
	/** label → value rows (Impressum data, cookie tables) */
	| { type: 'rows'; rows: [string, string][] }
	| { type: 'note'; text: string };

export interface LegalSection {
	/** Same id in every language, so anchors survive a language switch. */
	id: string;
	heading: string;
	blocks: LegalBlock[];
}

export interface LegalDoc {
	title: string;
	lead: string;
	sections: LegalSection[];
}

export type Lang = 'de' | 'en';

export interface LegalSource {
	/** e.g. "§ 5 ECG" */
	label: string;
	href: string;
}

export interface LegalPageContent {
	slug: 'imprint' | 'terms' | 'privacy';
	/** Short label for the footer / switcher */
	nav: Record<Lang, string>;
	docs: Record<Lang, LegalDoc>;
	/** Statutes and guidance the template relies on */
	sources: LegalSource[];
}
