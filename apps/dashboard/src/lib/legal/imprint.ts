import { COMPANY, addressLine, type Company } from './company';
import { SRC } from './sources';
import type { LegalPageContent } from './types';

export function imprint(c: Company = COMPANY): LegalPageContent {
	const address = addressLine(c);
	return {
		slug: 'imprint',
		nav: { de: 'Impressum', en: 'Imprint' },
		sources: [SRC.ecg, SRC.ugb, SRC.medieng, SRC.odrRepeal, SRC.wko],
		docs: {
			de: {
				title: 'Impressum',
				lead: 'Informationen gemäß § 5 E-Commerce-Gesetz (ECG), Angaben gemäß § 14 Unternehmensgesetzbuch (UGB) und Offenlegung gemäß § 25 Mediengesetz (MedienG).',
				sections: [
					{
						id: 'provider',
						heading: 'Diensteanbieter und Medieninhaber',
						blocks: [
							{
								type: 'rows',
								rows: [
									['Firma', c.name],
									['Rechtsform', c.legalForm],
									['Geschäftsführung', c.managingDirectors],
									['Sitz', c.seat],
									['Anschrift', address],
									['E-Mail', c.email],
									['Telefon', c.phone],
									['Firmenbuchnummer', c.registerNumber],
									['Firmenbuchgericht', c.registerCourt],
									['UID-Nummer', c.vatId]
								]
							}
						]
					},
					{
						id: 'trade',
						heading: 'Gewerbe- und berufsrechtliche Angaben',
						blocks: [
							{
								type: 'rows',
								rows: [
									['Unternehmensgegenstand', c.businessPurpose],
									['Aufsichtsbehörde', c.supervisoryAuthority],
									['Kammerzugehörigkeit', c.chamber],
									['Anwendbare Rechtsvorschriften', c.professionalRules]
								]
							}
						]
					},
					{
						id: 'disclosure',
						heading: 'Offenlegung gemäß § 25 MedienG',
						blocks: [
							{
								type: 'p',
								text: `Medieninhaber: ${c.name}, ${c.seat}. Unternehmensgegenstand: ${c.businessPurpose}.`
							},
							{
								type: 'p',
								text: 'Diese Website dient der Darstellung des Unternehmens und seiner Leistungen und enthält keine darüber hinausgehenden meinungsbildenden Inhalte; daher gelten die eingeschränkten Angaben nach § 25 Abs. 5 MedienG („kleine Website“). Werden redaktionelle Inhalte ergänzt (etwa ein Blog mit allgemeinen Beiträgen), ist die volle Offenlegung nach § 25 Abs. 2 bis 4 MedienG mit grundlegender Richtung des Mediums zu prüfen.'
							}
						]
					},
					{
						id: 'disputes',
						heading: 'Streitbeilegung',
						blocks: [
							{
								type: 'p',
								text: 'Die Online-Streitbeilegungsplattform der EU (OS-Plattform) wurde eingestellt: Die Verordnung (EU) Nr. 524/2013 wurde durch die Verordnung (EU) 2024/3228 mit Wirkung vom 20. Juli 2025 aufgehoben. Ein Hinweis auf die Plattform und ein Link dorthin sind daher nicht mehr vorgesehen.'
							},
							{
								type: 'p',
								text: 'Fencepost richtet sich ausschließlich an Unternehmer. Eine Teilnahme an Verfahren vor einer Verbraucherschlichtungsstelle ist nicht vorgesehen. [Prüfen und gegebenenfalls anpassen.]'
							}
						]
					},
					{
						id: 'contact',
						heading: 'Kontakt',
						blocks: [
							{
								type: 'p',
								text: `Für Anfragen zur Website und zum Dienst: ${c.email}. Datenschutzanfragen: ${c.privacyEmail} (siehe [Datenschutzerklärung](/legal/privacy)).`
							}
						]
					}
				]
			},
			en: {
				title: 'Imprint',
				lead: 'Information under § 5 of the Austrian E-Commerce Act (ECG), details under § 14 of the Austrian Commercial Code (UGB), and disclosure under § 25 of the Austrian Media Act (MedienG). The German version is authoritative.',
				sections: [
					{
						id: 'provider',
						heading: 'Service provider and media owner',
						blocks: [
							{
								type: 'rows',
								rows: [
									['Company name', c.name],
									['Legal form', c.legalForm],
									['Managing director(s)', c.managingDirectors],
									['Registered seat', c.seat],
									['Address', address],
									['Email', c.email],
									['Phone', c.phone],
									['Company register number', c.registerNumber],
									['Register court', c.registerCourt],
									['VAT ID', c.vatId]
								]
							}
						]
					},
					{
						id: 'trade',
						heading: 'Trade and professional details',
						blocks: [
							{
								type: 'rows',
								rows: [
									['Business purpose', c.businessPurpose],
									['Supervisory authority', c.supervisoryAuthority],
									['Chamber membership', c.chamber],
									['Applicable rules', c.professionalRules]
								]
							}
						]
					},
					{
						id: 'disclosure',
						heading: 'Disclosure under § 25 MedienG',
						blocks: [
							{
								type: 'p',
								text: `Media owner: ${c.name}, ${c.seat}. Business purpose: ${c.businessPurpose}.`
							},
							{
								type: 'p',
								text: 'This website presents the company and its services and carries no other opinion-forming content, so the reduced disclosure of § 25 (5) MedienG ("small website") applies. If editorial content is added (for example a blog with general articles), the full disclosure under § 25 (2) to (4) MedienG has to be reviewed.'
							}
						]
					},
					{
						id: 'disputes',
						heading: 'Dispute resolution',
						blocks: [
							{
								type: 'p',
								text: "The EU's Online Dispute Resolution (ODR) platform has been discontinued: Regulation (EU) No 524/2013 was repealed by Regulation (EU) 2024/3228 with effect from 20 July 2025, so a notice and link to the platform are no longer provided."
							},
							{
								type: 'p',
								text: 'Fencepost is offered to businesses only. Participation in proceedings before a consumer dispute resolution body is not foreseen. [Review and adjust if needed.]'
							}
						]
					},
					{
						id: 'contact',
						heading: 'Contact',
						blocks: [
							{
								type: 'p',
								text: `Questions about the website and the service: ${c.email}. Privacy requests: ${c.privacyEmail} (see the [privacy policy](/legal/privacy?lang=en)).`
							}
						]
					}
				]
			}
		}
	};
}
