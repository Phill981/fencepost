/**
 * The operator's details, filled ONCE here for the Impressum, terms and
 * privacy policy. Every value in [brackets] is a placeholder; replace it
 * before launch. Keep it in sync with the control plane's FENCEPOST_COMPANY_*
 * settings (apps/control/src/fencepost_control/config.py), which put the same
 * data into the email footer.
 */
export const COMPANY = {
	/** Firma laut Firmenbuch (§ 14 UGB) */
	name: '[Firmenname]',
	/** e.g. GmbH, FlexKapG, e.U.; with "in Liquidation" where applicable (§ 14 UGB) */
	legalForm: '[Rechtsform, z. B. GmbH]',
	/** Managing director(s); not strictly required by § 5 ECG, recommended by the WKO */
	managingDirectors: '[Geschäftsführer:in]',
	/** Full geographic address of the actual establishment (§ 5 Abs. 1 Z 2 ECG) */
	street: '[Straße Hausnummer]',
	postalCode: '[PLZ]',
	city: '[Ort]',
	country: 'Österreich',
	/** Sitz laut Firmenbuch (§ 14 UGB, § 25 MedienG) */
	seat: '[Sitz, z. B. Wien]',
	/** Two direct contact channels (§ 5 Abs. 1 Z 3 ECG) */
	email: '[Kontakt-E-Mail]',
	phone: '[Telefonnummer]',
	/** Firmenbuchnummer and Firmenbuchgericht (§ 14 UGB, § 5 Abs. 1 Z 4 ECG) */
	registerNumber: '[Firmenbuchnummer]',
	registerCourt: '[Firmenbuchgericht]',
	/** UID-Nummer (§ 5 Abs. 1 Z 7 ECG) */
	vatId: '[UID-Nummer]',
	/** Gewerbe / Unternehmensgegenstand (§ 25 Abs. 5 MedienG) */
	businessPurpose:
		'[Unternehmensgegenstand, z. B. Dienstleistungen in der automatischen Datenverarbeitung und Informationstechnik]',
	/** Gewerbebehörde / Aufsichtsbehörde (§ 5 Abs. 1 Z 5 ECG) */
	supervisoryAuthority: '[Aufsichtsbehörde, z. B. Magistratisches Bezirksamt …]',
	/** Kammer / Berufsverband membership (§ 5 Abs. 1 Z 6 ECG) */
	chamber: '[Kammer/Berufsrecht, z. B. Mitglied der WKÖ, Fachgruppe UBIT]',
	/** Applicable trade/professional rules and where to read them (§ 5 Abs. 1 Z 6 ECG) */
	professionalRules: '[Gewerbeordnung (GewO), abrufbar unter https://www.ris.bka.gv.at]',
	/** Privacy contact; a data protection officer only if one is appointed (Art. 37 GDPR) */
	privacyEmail: '[Datenschutz-E-Mail]',
	/** Hosting provider of website, dashboard and control plane (privacy policy) */
	hosting: '[Hosting-Anbieter, Sitz, Serverstandort]',
	/** Provider that sends transactional email once sending is switched on */
	emailProvider: '[E-Mail-Versanddienstleister, Sitz]',
	/** Court with jurisdiction for disputes under the terms */
	venue: '[Gerichtsstand, z. B. das sachlich zuständige Gericht in Wien Innere Stadt]',
	/** Date the documents were last reviewed (ISO) */
	lastUpdated: '[Datum der letzten Prüfung]'
} as const;

export type Company = typeof COMPANY;

/** True while a value still is a [placeholder]. */
export const isPlaceholder = (value: string): boolean => /\[[^\]]+\]/.test(value);

export const addressLine = (c: Company = COMPANY): string =>
	`${c.street}, ${c.postalCode} ${c.city}, ${c.country}`;
