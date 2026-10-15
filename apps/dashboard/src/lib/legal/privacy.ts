import { COMPANY, addressLine, type Company } from './company';
import { SRC } from './sources';
import type { LegalPageContent } from './types';

/**
 * What the website and dashboard really store on the visitor's device. Each
 * entry names the code that sets it; legal.test.ts checks the names against
 * that code so the policy cannot drift from the product.
 */
export const DEVICE_STORAGE = {
	sessionCookie: 'fp_session', // apps/control/src/fencepost_control/config.py (session_cookie)
	// In production every auth cookie gets the __Host- prefix (config.py session_cookie_name etc.).
	sessionCookieProd: '__Host-fp_session',
	csrfCookie: 'fp_csrf', // config.py csrf_cookie_name
	csrfCookieProd: '__Host-fp_csrf',
	mfaCookie: 'fp_mfa', // config.py mfa_cookie_name
	mfaCookieMinutes: 5, // config.py mfa_challenge_max_age
	nextCookie: 'fp_next', // apps/control/src/fencepost_control/api/auth.py (NEXT_COOKIE)
	nextCookieMinutes: 10, // api/auth.py max_age=600
	sessionDays: 14, // config.py session_max_age
	magicLinkMinutes: 15, // config.py magic_link_max_age
	theme: 'fencepost-theme', // src/lib/theme.svelte.ts
	onboarding: 'fencepost.onboarding', // src/lib/onboarding/wizard.ts
	site: 'fencepost.site', // src/lib/api/site.ts
	savedViews: 'fencepost.savedViews.', // src/lib/api/savedFilters.ts (prefix)
	flags: 'fencepost.flags.v1', // src/lib/flags.svelte.ts
	flagDefs: 'fencepost.flagdefs.v1' // src/lib/flags.svelte.ts
} as const;

export function privacy(c: Company = COMPANY): LegalPageContent {
	const s = DEVICE_STORAGE;
	return {
		slug: 'privacy',
		nav: { de: 'Datenschutz', en: 'Privacy' },
		sources: [SRC.gdpr, SRC.dsg, SRC.tkg, SRC.bao, SRC.ugb, SRC.dsb],
		docs: {
			de: {
				title: 'Datenschutzerklärung',
				lead: `Diese Erklärung gilt für die Website und das Dashboard von Fencepost, also für Besucherinnen und Besucher dieser Website und für Nutzer eines Fencepost-Kontos. Sie gilt nicht für die Besucher der Websites unserer Kunden: Dafür ist der jeweilige Kunde verantwortlich, Fencepost verarbeitet diese Daten nur in seinem Auftrag (siehe [Privacy & data](/docs/privacy)). Stand: ${c.lastUpdated}.`,
				sections: [
					{
						id: 'controller',
						heading: '1. Verantwortlicher',
						blocks: [
							{
								type: 'rows',
								rows: [
									['Verantwortlicher', `${c.name}, ${c.legalForm}`],
									['Anschrift', addressLine(c)],
									['E-Mail für Datenschutzanfragen', c.privacyEmail],
									[
										'Datenschutzbeauftragter',
										'[Nur angeben, falls bestellt (Art. 37 DSGVO); sonst diese Zeile entfernen]'
									]
								]
							}
						]
					},
					{
						id: 'website',
						heading: '2. Besuch der Website',
						blocks: [
							{
								type: 'p',
								text: `Die Website und das Dashboard werden bei ${c.hosting} gehostet. Beim Aufruf verarbeitet der Webserver technisch notwendige Daten (IP-Adresse, Zeitpunkt, aufgerufene Adresse, User-Agent), um die Seiten auszuliefern und die Sicherheit des Betriebs zu gewährleisten. [Prüfen: Umfang und Speicherdauer der Server-Logs beim Hosting-Anbieter.]`
							},
							{
								type: 'p',
								text: 'Wir setzen **keine Analyse- oder Tracking-Werkzeuge** und keine Werbe-Cookies ein. Schriftarten werden von unserem eigenen Server ausgeliefert, es werden keine Inhalte von Dritten (etwa Schriftarten-, Video- oder Kartendiensten) nachgeladen.'
							},
							{
								type: 'p',
								text: 'Die [Statusseite](/status) fragt aus Ihrem Browser den Zustand unserer eigenen Dienste ab; dabei werden keine weiteren Daten über Sie erhoben.'
							},
							{
								type: 'p',
								text: 'Rechtsgrundlage: berechtigtes Interesse am sicheren Betrieb der Website (Art. 6 Abs. 1 lit. f DSGVO).'
							}
						]
					},
					{
						id: 'device',
						heading: '3. Cookies und Speicherung im Browser',
						blocks: [
							{
								type: 'p',
								text: 'Wir speichern nur, was für den von Ihnen ausdrücklich gewünschten Dienst unbedingt erforderlich ist (§ 165 Abs. 3 TKG 2021); eine Einwilligung ist dafür nicht nötig.'
							},
							{
								type: 'rows',
								rows: [
									[
										`Cookie \`${s.sessionCookie}\` (im Produktivbetrieb \`${s.sessionCookieProd}\`)`,
										`Anmeldung im Dashboard: enthält nur eine signierte Kennung Ihrer Sitzung, die Sitzung selbst liegt auf unserem Server und endet mit der Abmeldung. \`HttpOnly\`, \`SameSite=Lax\`, im Produktivbetrieb \`Secure\`; gültig ${s.sessionDays} Tage oder bis zur Abmeldung.`
									],
									[
										`Cookie \`${s.csrfCookie}\` (im Produktivbetrieb \`${s.csrfCookieProd}\`)`,
										`Schutz vor untergeschobenen Anfragen (CSRF): ein an Ihre Sitzung gebundener Prüfwert, den das Dashboard bei jeder Änderung mitsendet. Für JavaScript lesbar, \`SameSite=Lax\`; gültig wie das Sitzungs-Cookie.`
									],
									[
										`Cookie \`${s.mfaCookie}\``,
										`Nur wenn Sie die Zwei-Faktor-Anmeldung aktiviert haben: merkt sich zwischen Anmelde-Link und Code-Eingabe, wer sich gerade anmeldet. \`HttpOnly\`; gültig ${s.mfaCookieMinutes} Minuten.`
									],
									[
										`Cookie \`${s.nextCookie}\``,
										`Nur bei der Anmeldung mit GitHub: merkt sich die Seite, auf die Sie danach zurückkehren; gültig ${s.nextCookieMinutes} Minuten.`
									],
									[`Local Storage \`${s.theme}\``, 'Ihre Wahl zwischen hellem und dunklem Design.'],
									[`Local Storage \`${s.site}\``, 'Die zuletzt im Dashboard gewählte Website.'],
									[
										`Local Storage \`${s.onboarding}\``,
										'Der erreichte Schritt der Ersteinrichtung.'
									],
									[
										`Local Storage \`${s.savedViews}…\``,
										'Gespeicherte Filteransichten, nur im Demo-Modus ohne Server.'
									],
									[
										`Local Storage \`${s.flags}\`, \`${s.flagDefs}\``,
										'Anfragen, die Sie in der Traffic-Ansicht zur Prüfung markieren (mit einer Kopie der Anfrage), und Ihre eigenen Markierungsnamen.'
									]
								]
							},
							{
								type: 'p',
								text: 'Local-Storage-Einträge verlassen Ihren Browser nicht und können jederzeit über die Browsereinstellungen gelöscht werden.'
							}
						]
					},
					{
						id: 'account',
						heading: '4. Konto und Anmeldung',
						blocks: [
							{
								type: 'list',
								items: [
									`**Anmeldung per E-Mail-Link:** Wir verarbeiten Ihre E-Mail-Adresse und senden einen signierten Anmelde-Link, der ${s.magicLinkMinutes} Minuten gültig ist und nur einmal funktioniert. Damit er nur einmal funktioniert, speichern wir nach dem Öffnen eine Zufallskennung des Links mit Ihrer E-Mail-Adresse; sie wird nach ${s.magicLinkMinutes} Minuten gelöscht.`,
									'**Anmeldung mit GitHub:** GitHub übermittelt uns Ihre verifizierte primäre E-Mail-Adresse. Das dabei ausgestellte Zugriffstoken verwenden wir nur für diese Abfrage und speichern es nicht.',
									'**Registrierung und Kontodaten:** E-Mail-Adresse, Ihr Name und der Name der Organisation (bei der Registrierung angegeben), Organisationen, Rolle (Owner, Admin, Member), Zeitpunkt der Anlage.',
									'**Protokoll (Audit-Log):** sicherheitsrelevante Änderungen in Ihrer Organisation (z. B. Schlüssel, Mitglieder, Richtlinien) mit Ihrer E-Mail-Adresse als handelnder Person.',
									'**Einladungen:** Lädt ein Admin Sie in eine Organisation ein, speichern wir Ihre E-Mail-Adresse und senden Ihnen eine Einladung.'
								]
							},
							{
								type: 'p',
								text: 'Rechtsgrundlage: Vertragserfüllung (Art. 6 Abs. 1 lit. b DSGVO); für das Audit-Log zusätzlich unser berechtigtes Interesse an der Nachvollziehbarkeit sicherheitsrelevanter Änderungen (Art. 6 Abs. 1 lit. f DSGVO).'
							}
						]
					},
					{
						id: 'email',
						heading: '5. E-Mails',
						blocks: [
							{
								type: 'p',
								text: `Wir senden Anmelde-Links, Einladungen, Hinweise zur Abrechnung sowie die Benachrichtigungen, die zum Dienst gehören (Wochenbericht, Alerts, Hinweise zu unklarem Datenverkehr). Für den Versand setzen wir ${c.emailProvider} als Auftragsverarbeiter ein. Benachrichtigungen können Sie im Dashboard unter Alerts verwalten.`
							},
							{
								type: 'p',
								text: 'Rechtsgrundlage: Vertragserfüllung (Art. 6 Abs. 1 lit. b DSGVO). Wir versenden keine Newsletter oder Werbung.'
							}
						]
					},
					{
						id: 'billing',
						heading: '6. Zahlung',
						blocks: [
							{
								type: 'p',
								text: 'Kostenpflichtige Tarife werden über Stripe abgewickelt. Wir übermitteln Stripe die E-Mail-Adresse für die Rechnung und die Kennung Ihrer Organisation sowie die monatlich verbrauchten Entscheidungen. Zahlungsdaten (z. B. Kartendaten) geben Sie direkt bei Stripe ein; wir erhalten sie nicht. [Prüfen: Rolle von Stripe (Auftragsverarbeiter bzw. eigener Verantwortlicher für Zahlungsdaten) und Übermittlung in Drittländer.]'
							},
							{
								type: 'p',
								text: 'Rechtsgrundlage: Vertragserfüllung (Art. 6 Abs. 1 lit. b DSGVO) und gesetzliche Aufbewahrungspflichten (Art. 6 Abs. 1 lit. c DSGVO).'
							}
						]
					},
					{
						id: 'recipients',
						heading: '7. Empfänger und Drittländer',
						blocks: [
							{
								type: 'list',
								items: [
									`Hosting: ${c.hosting}.`,
									`E-Mail-Versand: ${c.emailProvider}.`,
									'Zahlung: Stripe.',
									'Slack, nur wenn Sie selbst einen Slack-Kanal als Ziel für Alerts eintragen.'
								]
							},
							{
								type: 'p',
								text: 'Die Liste der Unterauftragsverarbeiter im Auftragsverarbeitungsvertrag (Anhang III) gilt entsprechend. [Prüfen: Übermittlungen in Drittländer und deren Grundlage, z. B. Angemessenheitsbeschluss (EU-US Data Privacy Framework) oder Standardvertragsklauseln.]'
							}
						]
					},
					{
						id: 'retention',
						heading: '8. Speicherdauer',
						blocks: [
							{
								type: 'list',
								items: [
									`Sitzungs-Cookie: ${s.sessionDays} Tage oder bis zur Abmeldung; Anmelde-Links verfallen nach ${s.magicLinkMinutes} Minuten.`,
									'Kontodaten und Audit-Log: für die Dauer des Vertrags, danach Löschung. [Frist für das Audit-Log festlegen.]',
									'Rechnungen und Buchungsbelege: sieben Jahre (§ 132 BAO, § 212 UGB).',
									'Server-Logs: [Frist ergänzen].'
								]
							}
						]
					},
					{
						id: 'rights',
						heading: '9. Ihre Rechte',
						blocks: [
							{
								type: 'p',
								text: `Sie haben das Recht auf Auskunft (Art. 15 DSGVO), Berichtigung (Art. 16), Löschung (Art. 17), Einschränkung der Verarbeitung (Art. 18), Datenübertragbarkeit (Art. 20) und Widerspruch gegen Verarbeitungen auf Grundlage berechtigter Interessen (Art. 21). Wenden Sie sich dazu an ${c.privacyEmail}. Über die Fencepost-API können Sie Ihr Benutzerkonto auch selbst löschen; Inhaber einer Organisation können deren Daten selbst exportieren (JSON/ZIP) und die Organisation samt ihrer Websites löschen.`
							},
							{
								type: 'p',
								text: 'Sie haben außerdem das Recht, sich bei einer Aufsichtsbehörde zu beschweren (Art. 77 DSGVO). In Österreich ist das die **Österreichische Datenschutzbehörde**, Barichgasse 40–42, 1030 Wien, [dsb.gv.at](https://dsb.gv.at).'
							},
							{
								type: 'p',
								text: 'Eine automatisierte Entscheidungsfindung im Sinne des Art. 22 DSGVO findet gegenüber Nutzern dieser Website und des Dashboards nicht statt.'
							}
						]
					}
				]
			},
			en: {
				title: 'Privacy policy',
				lead: `This policy covers the Fencepost website and dashboard: visitors of this website and users of a Fencepost account. It does not cover the visitors of our customers' websites: each customer is responsible for those, and Fencepost processes that data only on the customer's behalf (see [Privacy & data](/docs/privacy)). Last reviewed: ${c.lastUpdated}. The German version prevails.`,
				sections: [
					{
						id: 'controller',
						heading: '1. Controller',
						blocks: [
							{
								type: 'rows',
								rows: [
									['Controller', `${c.name}, ${c.legalForm}`],
									['Address', addressLine(c)],
									['Email for privacy requests', c.privacyEmail],
									[
										'Data protection officer',
										'[Only if appointed (Art. 37 GDPR); otherwise remove this row]'
									]
								]
							}
						]
					},
					{
						id: 'website',
						heading: '2. Visiting the website',
						blocks: [
							{
								type: 'p',
								text: `The website and dashboard are hosted by ${c.hosting}. When you open a page, the web server processes technically necessary data (IP address, time, requested address, User-Agent) to deliver the page and keep the service secure. [Review: scope and retention of the hosting provider's server logs.]`
							},
							{
								type: 'p',
								text: 'We use **no analytics or tracking tools** and no advertising cookies. Fonts are served from our own server; no content is loaded from third parties (such as font, video or map services).'
							},
							{
								type: 'p',
								text: 'The [status page](/status) asks our own services for their health from your browser; no further data about you is collected.'
							},
							{
								type: 'p',
								text: 'Legal basis: legitimate interest in operating the website securely (Art. 6 (1) (f) GDPR).'
							}
						]
					},
					{
						id: 'device',
						heading: '3. Cookies and browser storage',
						blocks: [
							{
								type: 'p',
								text: 'We store only what is strictly necessary for the service you explicitly asked for (§ 165 (3) TKG 2021); no consent is needed for that.'
							},
							{
								type: 'rows',
								rows: [
									[
										`Cookie \`${s.sessionCookie}\` (in production \`${s.sessionCookieProd}\`)`,
										`Dashboard sign-in: holds only a signed id of your session; the session itself is kept on our server and ends when you sign out. \`HttpOnly\`, \`SameSite=Lax\`, \`Secure\` in production; valid ${s.sessionDays} days or until you sign out.`
									],
									[
										`Cookie \`${s.csrfCookie}\` (in production \`${s.csrfCookieProd}\`)`,
										`Protection against forged requests (CSRF): a check value bound to your session that the dashboard sends with every change. Readable by JavaScript, \`SameSite=Lax\`; valid as long as the session cookie.`
									],
									[
										`Cookie \`${s.mfaCookie}\``,
										`Only if you turned on two-factor sign-in: remembers who is signing in between the sign-in link and the code entry. \`HttpOnly\`; valid ${s.mfaCookieMinutes} minutes.`
									],
									[
										`Cookie \`${s.nextCookie}\``,
										`GitHub sign-in only: remembers the page to return to afterwards; valid ${s.nextCookieMinutes} minutes.`
									],
									[`Local storage \`${s.theme}\``, 'Your choice of light or dark theme.'],
									[`Local storage \`${s.site}\``, 'The site you last picked in the dashboard.'],
									[`Local storage \`${s.onboarding}\``, 'How far you got in the setup wizard.'],
									[
										`Local storage \`${s.savedViews}…\``,
										'Saved filter views, only in demo mode without a server.'
									],
									[
										`Local storage \`${s.flags}\`, \`${s.flagDefs}\``,
										'Requests you flag for review in the Traffic view (with a copy of the request), and your custom flag names.'
									]
								]
							},
							{
								type: 'p',
								text: 'Local storage entries never leave your browser and can be cleared in your browser settings at any time.'
							}
						]
					},
					{
						id: 'account',
						heading: '4. Account and sign-in',
						blocks: [
							{
								type: 'list',
								items: [
									`**Sign-in by email link:** we process your email address and send a signed sign-in link that is valid for ${s.magicLinkMinutes} minutes and works once. To make it single-use, we store a random id of the link with your email address once it is opened; it is deleted after ${s.magicLinkMinutes} minutes.`,
									'**Sign-in with GitHub:** GitHub sends us your verified primary email address. We use the access token issued for that only for this lookup and do not store it.',
									'**Sign-up and account data:** email address, your name and the organisation name (given at sign-up), organisations, role (owner, admin, member), creation time.',
									'**Audit log:** security-relevant changes in your organisation (for example keys, members, policies) with your email address as the actor.',
									'**Invitations:** when an admin invites you to an organisation, we store your email address and send you an invitation.'
								]
							},
							{
								type: 'p',
								text: 'Legal basis: performance of the contract (Art. 6 (1) (b) GDPR); for the audit log also our legitimate interest in tracing security-relevant changes (Art. 6 (1) (f) GDPR).'
							}
						]
					},
					{
						id: 'email',
						heading: '5. Emails',
						blocks: [
							{
								type: 'p',
								text: `We send sign-in links, invitations, billing notices and the notifications that are part of the service (weekly digest, alerts, unsure-traffic notices). ${c.emailProvider} sends them as our processor. You can manage notifications in the dashboard under Alerts.`
							},
							{
								type: 'p',
								text: 'Legal basis: performance of the contract (Art. 6 (1) (b) GDPR). We send no newsletters or advertising.'
							}
						]
					},
					{
						id: 'billing',
						heading: '6. Payment',
						blocks: [
							{
								type: 'p',
								text: "Paid plans are handled by Stripe. We pass Stripe the billing email address, your organisation's id and the decisions used each month. You enter payment details (such as card data) directly at Stripe; we never receive them. [Review: Stripe's role (processor, or controller for payment data) and transfers to third countries.]"
							},
							{
								type: 'p',
								text: 'Legal basis: performance of the contract (Art. 6 (1) (b) GDPR) and statutory retention duties (Art. 6 (1) (c) GDPR).'
							}
						]
					},
					{
						id: 'recipients',
						heading: '7. Recipients and third countries',
						blocks: [
							{
								type: 'list',
								items: [
									`Hosting: ${c.hosting}.`,
									`Email delivery: ${c.emailProvider}.`,
									'Payment: Stripe.',
									'Slack, only if you add a Slack channel as an alert destination yourself.'
								]
							},
							{
								type: 'p',
								text: 'The sub-processor list in the data processing agreement (Annex III) applies accordingly. [Review: transfers to third countries and their basis, for example an adequacy decision (EU-US Data Privacy Framework) or standard contractual clauses.]'
							}
						]
					},
					{
						id: 'retention',
						heading: '8. Retention',
						blocks: [
							{
								type: 'list',
								items: [
									`Session cookie: ${s.sessionDays} days or until you sign out; sign-in links expire after ${s.magicLinkMinutes} minutes.`,
									'Account data and audit log: for the term of the contract, then deleted. [Set the audit log period.]',
									'Invoices and accounting records: seven years (§ 132 BAO, § 212 UGB).',
									'Server logs: [add period].'
								]
							}
						]
					},
					{
						id: 'rights',
						heading: '9. Your rights',
						blocks: [
							{
								type: 'p',
								text: `You have the right of access (Art. 15 GDPR), rectification (Art. 16), erasure (Art. 17), restriction of processing (Art. 18), data portability (Art. 20) and to object to processing based on legitimate interests (Art. 21). Write to ${c.privacyEmail}. Through the Fencepost API you can also delete your user account yourself; owners of an organisation can export its data themselves (JSON/ZIP) and delete the organisation with its sites.`
							},
							{
								type: 'p',
								text: 'You also have the right to lodge a complaint with a supervisory authority (Art. 77 GDPR). In Austria that is the **Austrian Data Protection Authority** (Österreichische Datenschutzbehörde), Barichgasse 40–42, 1030 Vienna, [dsb.gv.at](https://dsb.gv.at).'
							},
							{
								type: 'p',
								text: 'Users of this website and the dashboard are not subject to automated decision-making within the meaning of Art. 22 GDPR.'
							}
						]
					}
				]
			}
		}
	};
}
