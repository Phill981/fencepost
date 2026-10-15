import { imprint } from './imprint';
import { privacy } from './privacy';
import { terms } from './terms';
import type { Lang, LegalPageContent } from './types';

export { COMPANY, isPlaceholder } from './company';
export type { Lang, LegalPageContent } from './types';

export const LEGAL_PAGES: LegalPageContent[] = [imprint(), terms(), privacy()];

export const legalPage = (slug: LegalPageContent['slug']): LegalPageContent =>
	LEGAL_PAGES.find((p) => p.slug === slug)!;

/** Shown on every legal page, in both languages. */
export const TEMPLATE_NOTICE: Record<Lang, string> = {
	de: '**Vorlage, keine Rechtsberatung.** Dieser Text wurde vom Entwicklungsteam anhand des Produkts und der zitierten Rechtsgrundlagen erstellt. Werte in [eckigen Klammern] sind Platzhalter. Vor dem Launch muss er von einer österreichischen Rechtsanwältin oder einem österreichischen Rechtsanwalt geprüft werden.',
	en: '**Template, not legal advice.** The engineering team wrote this from the product and the statutes cited below. Values in [brackets] are placeholders. It must be reviewed by an Austrian lawyer before launch.'
};

export const parseLang = (value: string | null): Lang => (value === 'en' ? 'en' : 'de');
