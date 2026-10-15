import type { LegalSource } from './types';

// Every statute cited by the legal templates, with the consolidated text on
// RIS (Austrian federal law) or EUR-Lex. Paragraph numbers were checked
// against these sources on 2026-10-16.
const RIS = (nr: string) =>
	`https://www.ris.bka.gv.at/GeltendeFassung.wxe?Abfrage=Bundesnormen&Gesetzesnummer=${nr}`;

export const SRC = {
	ecg: { label: 'E-Commerce-Gesetz (ECG), § 5', href: RIS('20001703') },
	ugb: { label: 'Unternehmensgesetzbuch (UGB), §§ 14, 212, 456, 458', href: RIS('10001702') },
	medieng: { label: 'Mediengesetz (MedienG), § 25', href: RIS('10000719') },
	tkg: { label: 'Telekommunikationsgesetz 2021 (TKG 2021), § 165 Abs. 3', href: RIS('20011678') },
	dsg: { label: 'Datenschutzgesetz (DSG)', href: RIS('10001597') },
	bao: { label: 'Bundesabgabenordnung (BAO), § 132', href: RIS('10003940') },
	abgb: {
		label: 'Allgemeines bürgerliches Gesetzbuch (ABGB), § 879 Abs. 3',
		href: RIS('10001622')
	},
	gdpr: {
		label: 'Regulation (EU) 2016/679 (GDPR / DSGVO), Art. 6, 13, 15–22, 28, 77',
		href: 'https://eur-lex.europa.eu/eli/reg/2016/679/oj'
	},
	odrRepeal: {
		label: 'Regulation (EU) 2024/3228 (repeal of the ODR Regulation 524/2013 from 20 July 2025)',
		href: 'https://eur-lex.europa.eu/eli/reg/2024/3228/oj'
	},
	cisg: {
		label: 'UN Convention on Contracts for the International Sale of Goods (CISG)',
		href: 'https://uncitral.un.org/en/texts/salegoods/conventions/sale_of_goods/cisg'
	},
	wko: {
		label: 'WKO, „Das korrekte Website-Impressum“ (Stand August 2025)',
		href: 'https://www.wko.at/oe/internetrecht/das-korrekte-website-impressum-eu.pdf'
	},
	dsb: { label: 'Österreichische Datenschutzbehörde', href: 'https://dsb.gv.at' }
} satisfies Record<string, LegalSource>;
