import { tiersFor } from '$lib/marketing/pricing';
import { COMMISSION_PCT, OVERAGE_CENTS_PER_1M, TRIAL_DAYS, TRIAL_PLAN } from '$lib/plans';
import { COMPANY, type Company } from './company';
import { SRC } from './sources';
import type { LegalPageContent } from './types';

// Product facts the terms describe; each one is enforced in code:
// trial: apps/control/src/fencepost_control/config.py (trial_days), grace: services/jobs.py (GRACE_DAYS),
// suspension + fail-open: services/jobs.py, the SDK READMEs ("Fail-open guarantees"),
// plans, overage, commission, trial plan: services/plans.py (PLANS, OVERAGE_CENTS_PER_1M,
// PAY_PER_CRAWL_COMMISSION_PCT, TRIAL_PLAN), read through $lib/plans/catalog.json.
export const TERMS_FACTS = {
	trialDays: TRIAL_DAYS,
	trialPlan: TRIAL_PLAN.charAt(0).toUpperCase() + TRIAL_PLAN.slice(1),
	graceDays: 7,
	overageEur: OVERAGE_CENTS_PER_1M / 100,
	commissionPct: COMMISSION_PCT,
	decisionTimeoutMs: 25
} as const;

export function terms(c: Company = COMPANY): LegalPageContent {
	const f = TERMS_FACTS;
	const planList = (lang: 'de' | 'en') =>
		tiersFor(lang)
			.map((t) => `**${t.name}** ${t.price}${t.period}`)
			.join(' · ');
	return {
		slug: 'terms',
		nav: { de: 'AGB', en: 'Terms' },
		sources: [SRC.ugb, SRC.abgb, SRC.ecg, SRC.gdpr, SRC.cisg],
		docs: {
			de: {
				title: 'Allgemeine Geschäftsbedingungen',
				lead: `Allgemeine Geschäftsbedingungen von ${c.name} (im Folgenden „Fencepost“, „wir“) für den Software-as-a-Service-Dienst Fencepost. Stand: ${c.lastUpdated}.`,
				sections: [
					{
						id: 'scope',
						heading: '1. Geltungsbereich',
						blocks: [
							{
								type: 'list',
								items: [
									'Diese AGB gelten für alle Verträge über die Nutzung von Fencepost (Dashboard, Management-API, Entscheidungs-API, SDKs) zwischen Fencepost und ihren Kundinnen und Kunden („Kunde“).',
									'Fencepost richtet sich **ausschließlich an Unternehmer** im Sinne des § 1 UGB. Mit der Registrierung bestätigt der Kunde, als Unternehmer zu handeln. Verbraucher sind vom Vertragsabschluss ausgeschlossen.',
									'Abweichende Bedingungen des Kunden gelten nur, wenn Fencepost ihnen ausdrücklich schriftlich zustimmt.'
								]
							}
						]
					},
					{
						id: 'contract',
						heading: '2. Vertragsabschluss',
						blocks: [
							{
								type: 'list',
								items: [
									'Der Vertrag kommt zustande, wenn der Kunde seine E-Mail-Adresse über den Anmelde-Link bestätigt oder sich über GitHub anmeldet; dabei wird eine Organisation angelegt.',
									'Ein Wechsel in einen kostenpflichtigen Tarif erfolgt über den Bezahlvorgang (Stripe Checkout) im Dashboard und wird mit der Bestätigung der Zahlung wirksam.',
									'Vertragssprache ist Deutsch. [Prüfen: Verzicht auf §§ 9, 10 ECG im Unternehmergeschäft.]'
								]
							}
						]
					},
					{
						id: 'service',
						heading: '3. Leistungen',
						blocks: [
							{
								type: 'p',
								text: 'Fencepost erkennt automatisierte Zugriffe (z. B. KI-Crawler) auf Websites und APIs des Kunden und wendet die vom Kunden festgelegte Richtlinie an (erlauben, begrenzen, Cache, Tarpit, blockieren). Der Kunde bindet dafür ein SDK in seine eigene Anwendung ein; der Datenverkehr seiner Besucher läuft nicht über Fencepost.'
							},
							{
								type: 'p',
								text: 'Die Erkennung ist eine **bestmögliche Einschätzung** auf Grundlage von Signalen; Fencepost schuldet keine fehlerfreie Klassifizierung und ist keine Sicherheitsgarantie. Neue Funktionen in „Beta“ können geändert oder eingestellt werden.'
							}
						]
					},
					{
						id: 'plans',
						heading: '4. Tarife und Testphase',
						blocks: [
							{ type: 'p', text: `Tarife (monatlich): ${planList('de')}.` },
							{
								type: 'list',
								items: [
									`Neue Organisationen erhalten eine ${f.trialDays}-tägige Testphase im Tarif ${f.trialPlan}. Für die Testphase sind keine Zahlungsdaten erforderlich.`,
									'Wird bis zum Ende der Testphase kein kostenpflichtiger Tarif gewählt, wird die Organisation automatisch auf den kostenlosen Tarif „Free“ umgestellt; es entstehen keine Kosten.',
									'Leistungsumfang je Tarif (Anzahl der Websites, enthaltene Anfragen pro Monat, Funktionen) ergibt sich aus der [Preisübersicht](/pricing) zum Zeitpunkt der Bestellung. Eine „Anfrage“ ist eine vom Dienst klassifizierte Anfrage (eine Entscheidung).',
									'Der Tarif „Free“ umfasst ausschließlich den Überwachungsmodus: Entscheidungen werden protokolliert, aber nicht durchgesetzt. Durchsetzen (Blockieren, Drosseln usw.) setzt einen kostenpflichtigen Tarif voraus; endet dieser, werden bestehende Regeln automatisch wieder nur überwacht.',
									'Der Tarif „Agency“ ist ein Einstiegspreis („ab“); höhere Volumen, SLA und dedizierte Rechenkapazität werden gesondert vereinbart. [Prüfen: Einzelvertrag/Angebot für Agency.]'
								]
							}
						]
					},
					{
						id: 'fees',
						heading: '5. Entgelte und Mehrverbrauch',
						blocks: [
							{
								type: 'list',
								items: [
									'Alle Preise verstehen sich in Euro **zuzüglich der gesetzlichen Umsatzsteuer**. [Prüfen: Preisangaben auf der Preisseite entsprechend kennzeichnen, § 5 Abs. 2 ECG.]',
									'Das Grundentgelt wird monatlich im Voraus verrechnet.',
									`In kostenpflichtigen Tarifen werden Anfragen über das enthaltene Kontingent hinaus nutzungsabhängig verrechnet: ${f.overageEur} € je weitere 1.000.000 Anfragen, anteilig auf den Cent gerundet, monatlich im Nachhinein. Das Überschreiten des Kontingents führt nie zu einer Abschaltung (Fail-open).`,
									`Pay-per-Crawl (Beta): Für über Fencepost abgerechnete Crawl-Gebühren behält Fencepost eine Provision von ${f.commissionPct} % des abgerechneten Betrags ein. Die Abrechnung (Settlement) ist derzeit nicht in Betrieb; bis dahin wird weder eingezogen noch ausgezahlt. [Prüfen: Bedingungen für Auszahlung und Steuern vor dem Start des Settlements.]`,
									'Der Kunde kann im Dashboard eine Kostenobergrenze („Spend Cap“) für den Mehrverbrauch festlegen. Wird sie überschritten, werden die Websites der Organisation ausgesetzt (siehe Punkt 7); weiterer Mehrverbrauch entsteht dann nicht. [Prüfen: automatische Wiederaufnahme zu Monatsbeginn ist noch nicht umgesetzt.]'
								]
							}
						]
					},
					{
						id: 'payment',
						heading: '6. Zahlung und Zahlungsverzug',
						blocks: [
							{
								type: 'list',
								items: [
									'Die Zahlung erfolgt über den Zahlungsdienstleister Stripe mit den dort angebotenen Zahlungsmitteln. Rechnungen werden elektronisch bereitgestellt.',
									`Schlägt eine Zahlung fehl, informiert Fencepost den Eigentümer der Organisation per E-Mail. Der Dienst läuft während einer **Nachfrist von ${f.graceDays} Tagen** unverändert weiter.`,
									'Ist die Zahlung nach Ablauf der Nachfrist nicht eingegangen, werden die Websites der Organisation ausgesetzt (Punkt 7). Mit Eingang der Zahlung wird die Aussetzung aufgehoben.',
									'Bei Zahlungsverzug gelten die gesetzlichen Verzugszinsen im Unternehmergeschäft (§ 456 UGB) sowie der Pauschalbetrag für Betreibungskosten (§ 458 UGB).',
									'Wird das Abonnement beendet (z. B. bei Kündigung), wird die Organisation auf den Tarif „Free“ umgestellt.'
								]
							}
						]
					},
					{
						id: 'availability',
						heading: '7. Verfügbarkeit, Fail-open und Aussetzung',
						blocks: [
							{
								type: 'p',
								text: `Die SDKs sind so gebaut, dass ein Ausfall von Fencepost die Website des Kunden nicht beeinträchtigt („fail-open“): Antwortet die Entscheidungs-API nicht innerhalb von ${f.decisionTimeoutMs} ms oder tritt ein Fehler auf, lässt das SDK die Anfrage durch. Während eines Ausfalls oder einer Aussetzung findet daher **keine Filterung** statt.`
							},
							{
								type: 'p',
								text: 'Eine ausgesetzte Website wird nicht mehr gefiltert: Das SDK lässt alle Anfragen durch. Konfiguration und Daten bleiben erhalten.'
							},
							{
								type: 'p',
								text: 'Fencepost bemüht sich um eine hohe Verfügbarkeit, schuldet aber keine bestimmte Verfügbarkeit, soweit nicht gesondert schriftlich vereinbart. [Prüfen: Service Level für den Tarif Agency.] Den aktuellen Status zeigt die [Statusseite](/status).'
							}
						]
					},
					{
						id: 'duties',
						heading: '8. Pflichten des Kunden',
						blocks: [
							{
								type: 'list',
								items: [
									'SDK-Schlüssel und Management-Tokens geheim halten und bei Verdacht auf Missbrauch sofort rotieren bzw. widerrufen.',
									'Richtlinien selbst festlegen und prüfen. Der Kunde entscheidet, welche Zugriffe erlaubt oder blockiert werden, einschließlich der Folgen für Suchmaschinen-Sichtbarkeit und Geschäftsbeziehungen.',
									'Fencepost nur für eigene oder zur Nutzung berechtigte Websites einsetzen und die für seine Websites geltenden Gesetze einhalten, insbesondere die Informationspflichten gegenüber seinen Besuchern.',
									'Den Dienst nicht missbräuchlich nutzen (etwa durch Umgehung von Tarifgrenzen, Lasttests gegen die Entscheidungs-API ohne Absprache oder Angriffe auf die Infrastruktur).',
									'Korrekte Kontakt- und Rechnungsdaten angeben und aktuell halten.'
								]
							}
						]
					},
					{
						id: 'data',
						heading: '9. Datenschutz und Auftragsverarbeitung',
						blocks: [
							{
								type: 'p',
								text: 'Für die Daten der Besucher seiner Websites ist der Kunde Verantwortlicher, Fencepost Auftragsverarbeiter im Sinne von Art. 28 DSGVO. Die Parteien schließen dazu einen Auftragsverarbeitungsvertrag; die Vorlage („Data Processing Agreement“, `docs/legal/dpa-template.md`) ist auf Anfrage erhältlich und beschreibt Datenkategorien, technische und organisatorische Maßnahmen und Unterauftragsverarbeiter. Details zum Datenumfang: [Privacy & data](/docs/privacy).'
							},
							{
								type: 'p',
								text: 'Für die Daten der Nutzer des Dashboards ist Fencepost selbst Verantwortlicher; siehe die [Datenschutzerklärung](/legal/privacy).'
							}
						]
					},
					{
						id: 'liability',
						heading: '10. Haftung',
						blocks: [
							{
								type: 'list',
								items: [
									'Fencepost haftet unbeschränkt für Vorsatz und grobe Fahrlässigkeit sowie für Personenschäden.',
									'Für leichte Fahrlässigkeit haftet Fencepost nicht. [Prüfen: Zulässigkeit im Hinblick auf § 879 Abs. 3 ABGB; ggf. Haftung bei Verletzung wesentlicher Pflichten begrenzt auf den vorhersehbaren Schaden.]',
									'Die Haftung für entgangenen Gewinn, Folgeschäden und Schäden aus fehlerhafter Klassifizierung von Zugriffen ist ausgeschlossen, soweit gesetzlich zulässig.',
									'Die Haftung ist der Höhe nach mit den vom Kunden in den letzten zwölf Monaten vor dem Schadensereignis bezahlten Entgelten begrenzt, soweit gesetzlich zulässig. [Betrag prüfen.]',
									'Schadenersatzansprüche verjähren in einem Jahr ab Kenntnis von Schaden und Schädiger. [Prüfen.]'
								]
							}
						]
					},
					{
						id: 'term',
						heading: '11. Laufzeit und Kündigung',
						blocks: [
							{
								type: 'list',
								items: [
									'Kostenpflichtige Tarife laufen monatlich und verlängern sich jeweils um einen Monat. Der Kunde kann jederzeit zum Ende des laufenden Abrechnungszeitraums kündigen oder in einen anderen Tarif wechseln.',
									'Fencepost kann mit einer Frist von [30] Tagen zum Monatsende kündigen.',
									'Das Recht zur außerordentlichen Kündigung aus wichtigem Grund bleibt unberührt, insbesondere bei Missbrauch des Dienstes oder Zahlungsverzug über die Nachfrist hinaus.',
									'Nach Vertragsende werden die Daten des Kunden nach Maßgabe des Auftragsverarbeitungsvertrags gelöscht. [Prüfen: Lösch- und Exportwerkzeuge sind noch nicht vollständig umgesetzt.]'
								]
							}
						]
					},
					{
						id: 'changes',
						heading: '12. Änderungen',
						blocks: [
							{
								type: 'p',
								text: 'Fencepost kann diese AGB und die Preise mit Wirkung für die Zukunft ändern. Änderungen werden mindestens [30] Tage vor Inkrafttreten per E-Mail angekündigt. Widerspricht der Kunde nicht bis zum Inkrafttreten, gelten sie als angenommen; im Fall des Widerspruchs kann jede Partei zum Inkrafttreten kündigen. Auf diese Folge wird in der Ankündigung hingewiesen.'
							}
						]
					},
					{
						id: 'law',
						heading: '13. Anwendbares Recht und Gerichtsstand',
						blocks: [
							{
								type: 'list',
								items: [
									'Es gilt österreichisches Recht unter Ausschluss der Verweisungsnormen des internationalen Privatrechts und des UN-Kaufrechts (CISG).',
									`Gerichtsstand ist ${c.venue}.`,
									'Sollte eine Bestimmung unwirksam sein, bleibt der Rest des Vertrags wirksam.'
								]
							}
						]
					}
				]
			},
			en: {
				title: 'Terms of Service',
				lead: `Terms of Service of ${c.name} ("Fencepost", "we") for the software-as-a-service Fencepost. Last reviewed: ${c.lastUpdated}. This English version is a convenience translation; the German version prevails.`,
				sections: [
					{
						id: 'scope',
						heading: '1. Scope',
						blocks: [
							{
								type: 'list',
								items: [
									'These terms govern every contract for the use of Fencepost (dashboard, management API, decision API, SDKs) between Fencepost and its customers ("Customer").',
									'Fencepost is offered **to businesses only**. By signing up, the Customer confirms it acts as a business. Consumers cannot enter into a contract.',
									"The Customer's own terms apply only if Fencepost expressly agrees to them in writing."
								]
							}
						]
					},
					{
						id: 'contract',
						heading: '2. Conclusion of contract',
						blocks: [
							{
								type: 'list',
								items: [
									'The contract is concluded when the Customer confirms its email address through the sign-in link or signs in with GitHub; an organisation is created at that point.',
									'A paid plan starts through the checkout (Stripe Checkout) in the dashboard and takes effect once the payment is confirmed.',
									'The contract language is German. [Review: waiver of §§ 9, 10 ECG between businesses.]'
								]
							}
						]
					},
					{
						id: 'service',
						heading: '3. Service',
						blocks: [
							{
								type: 'p',
								text: "Fencepost detects automated access (for example AI crawlers) to the Customer's websites and APIs and applies the policy the Customer sets (allow, limit, cache, tarpit, block). The Customer embeds an SDK in its own application; its visitors' traffic does not route through Fencepost."
							},
							{
								type: 'p',
								text: 'Detection is a **best-effort assessment** based on signals; Fencepost does not owe error-free classification and is not a security guarantee. Features marked "beta" may change or be discontinued.'
							}
						]
					},
					{
						id: 'plans',
						heading: '4. Plans and trial',
						blocks: [
							{ type: 'p', text: `Plans (monthly): ${planList('en')}.` },
							{
								type: 'list',
								items: [
									`New organisations get a ${f.trialDays}-day trial of the ${f.trialPlan} plan. No payment details are needed for the trial.`,
									'If no paid plan is chosen by the end of the trial, the organisation moves to the Free plan automatically; nothing is charged.',
									'What each plan includes (number of sites, requests included per month, features) is listed on the [pricing page](/pricing) at the time of the order. A "request" is one request classified by the service (one decision).',
									'The Free plan is monitor mode only: decisions are recorded but not enforced. Enforcement (blocking, limiting and so on) requires a paid plan; when it ends, existing rules automatically go back to monitoring.',
									'The Agency plan is an entry price ("from"); larger volumes, the SLA and dedicated compute are agreed separately. [Review: individual contract/quote for Agency.]'
								]
							}
						]
					},
					{
						id: 'fees',
						heading: '5. Fees and overage',
						blocks: [
							{
								type: 'list',
								items: [
									'All prices are in euro **plus statutory VAT**. [Review: label prices on the pricing page accordingly, § 5 (2) ECG.]',
									'The base fee is charged monthly in advance.',
									`On paid plans, requests beyond the included quota are charged by usage: €${f.overageEur} per additional 1,000,000 requests, pro-rated and rounded to the cent, monthly in arrears. Exceeding the quota never cuts the service off (fail-open).`,
									`Pay-per-crawl (beta): on crawl tolls settled through Fencepost, Fencepost keeps a commission of ${f.commissionPct} % of the settled amount. Settlement is not in operation yet; until it is, nothing is collected or paid out. [Review: payout and tax terms before settlement launches.]`,
									"The Customer can set a spend cap for overage in the dashboard. Once it is exceeded, the organisation's sites are suspended (see section 7), so no further overage accrues. [Review: automatic resumption at the start of the month is not built yet.]"
								]
							}
						]
					},
					{
						id: 'payment',
						heading: '6. Payment and late payment',
						blocks: [
							{
								type: 'list',
								items: [
									'Payment is processed by the payment provider Stripe with the payment methods offered there. Invoices are provided electronically.',
									`If a payment fails, Fencepost informs the organisation owner by email. The service keeps running unchanged during a **grace period of ${f.graceDays} days**.`,
									"If the payment has not arrived when the grace period ends, the organisation's sites are suspended (section 7). The suspension ends once the payment arrives.",
									'Late payment carries the statutory default interest between businesses (§ 456 UGB) and the flat collection-cost compensation (§ 458 UGB).',
									'When the subscription ends (for example on cancellation), the organisation moves to the Free plan.'
								]
							}
						]
					},
					{
						id: 'availability',
						heading: '7. Availability, fail-open and suspension',
						blocks: [
							{
								type: 'p',
								text: `The SDKs are built so that an outage of Fencepost does not affect the Customer's website ("fail-open"): if the decision API does not answer within ${f.decisionTimeoutMs} ms or an error occurs, the SDK lets the request through. During an outage or a suspension there is therefore **no filtering**.`
							},
							{
								type: 'p',
								text: 'A suspended site is not filtered: the SDK lets every request through. Configuration and data are kept.'
							},
							{
								type: 'p',
								text: 'Fencepost aims for high availability but does not owe a specific availability unless agreed separately in writing. [Review: service level for the Agency plan.] Current status: the [status page](/status).'
							}
						]
					},
					{
						id: 'duties',
						heading: "8. Customer's obligations",
						blocks: [
							{
								type: 'list',
								items: [
									'Keep SDK keys and management tokens secret, and rotate or revoke them at once if misuse is suspected.',
									'Set and review policies itself. The Customer decides which access is allowed or blocked, including the effects on search visibility and business relationships.',
									'Use Fencepost only for websites it owns or may operate, and comply with the laws that apply to its websites, in particular the information duties towards its visitors.',
									'Not misuse the service (for example by circumventing plan limits, load-testing the decision API without agreement, or attacking the infrastructure).',
									'Provide correct contact and billing details and keep them up to date.'
								]
							}
						]
					},
					{
						id: 'data',
						heading: '9. Data protection and processing',
						blocks: [
							{
								type: 'p',
								text: "For the data of its websites' visitors, the Customer is the controller and Fencepost the processor under Art. 28 GDPR. The parties conclude a data processing agreement; the template (`docs/legal/dpa-template.md`) is available on request and describes data categories, technical and organisational measures and sub-processors. What data is processed: [Privacy & data](/docs/privacy)."
							},
							{
								type: 'p',
								text: 'For the data of dashboard users, Fencepost itself is the controller; see the [privacy policy](/legal/privacy?lang=en).'
							}
						]
					},
					{
						id: 'liability',
						heading: '10. Liability',
						blocks: [
							{
								type: 'list',
								items: [
									'Fencepost is liable without limitation for intent and gross negligence and for personal injury.',
									'Fencepost is not liable for slight negligence. [Review: validity under § 879 (3) ABGB; possibly limit liability for breach of essential obligations to the foreseeable damage instead.]',
									'Liability for lost profit, consequential damage and damage from misclassified traffic is excluded as far as the law allows.',
									'Liability is capped at the fees the Customer paid in the twelve months before the event giving rise to the claim, as far as the law allows. [Review the amount.]',
									'Damage claims become time-barred one year after the Customer learns of the damage and the party liable. [Review.]'
								]
							}
						]
					},
					{
						id: 'term',
						heading: '11. Term and termination',
						blocks: [
							{
								type: 'list',
								items: [
									'Paid plans run monthly and renew by one month at a time. The Customer can cancel or change plans at any time, effective at the end of the current billing period.',
									'Fencepost can terminate with [30] days notice to the end of a month.',
									'The right to terminate for good cause remains, in particular on misuse of the service or non-payment beyond the grace period.',
									"After the contract ends, the Customer's data is deleted as set out in the data processing agreement. [Review: deletion and export tooling is not fully built yet.]"
								]
							}
						]
					},
					{
						id: 'changes',
						heading: '12. Changes',
						blocks: [
							{
								type: 'p',
								text: 'Fencepost can change these terms and its prices for the future. Changes are announced by email at least [30] days before they take effect. If the Customer does not object before then, they are accepted; on an objection, either party can terminate as of the effective date. The announcement points out this consequence.'
							}
						]
					},
					{
						id: 'law',
						heading: '13. Governing law and venue',
						blocks: [
							{
								type: 'list',
								items: [
									'Austrian law applies, excluding its conflict-of-law rules and the UN Convention on Contracts for the International Sale of Goods (CISG).',
									`Venue: ${c.venue}.`,
									'If a provision is invalid, the rest of the contract remains in force.'
								]
							}
						]
					}
				]
			}
		}
	};
}
