import type { Translation } from '../types';

/**
 * /gdpr — GDPR-first positioning. Every claim mirrors the docs pages
 * /docs/privacy and /docs/trust (src/lib/docs/pages/privacy.ts, trust.ts);
 * change those first, then this.
 */
export const en = {
	'gdpr.title': 'GDPR-first AI bot protection, built in Austria · Fencepost',
	'gdpr.description':
		'EU data region by default, IP prefixes instead of addresses, hashed User-Agents, 30-day raw retention, an Art. 28 DPA template and security docs your DPO can read. What is in place and what is not.',
	'gdpr.eyebrow': 'GDPR-first · built in Austria',
	'gdpr.h1': 'Bot protection your DPO can sign off on',
	'gdpr.sub':
		'Fencepost reads request metadata, never your traffic. It keeps the EU region by default, stores network prefixes instead of IP addresses and hashes instead of User-Agents, and writes down what it does — including what is not in place yet.',
	'gdpr.ctaDocs': 'Privacy & data in the docs',
	'gdpr.ctaTrust': 'Trust & security',
	'gdpr.factsTitle': 'The facts, as the docs state them',
	'gdpr.fact.region.title': 'EU data region by default',
	'gdpr.fact.region.body':
		'Every site has a data region: eu (the default) or us (opt-in). The license names it, and the software writes and reads a site’s events only in its own region’s store. A region without a store drops events rather than writing them elsewhere. The region locks once a key has been used or data stored.',
	'gdpr.fact.metadata.title': 'Metadata only, no proxy',
	'gdpr.fact.metadata.body':
		'No CDN, no DNS change: your traffic never routes through Fencepost. Per request the SDK sends IP, User-Agent, a few headers, path and method — no bodies, no cookies other than the Fencepost token, no auth headers.',
	'gdpr.fact.ip.title': 'No raw IPs or User-Agents in analytics',
	'gdpr.fact.ip.body':
		'At ingest the decision API reduces the IP to its /24 or /48 prefix and the User-Agent to a 64-bit hash, before the row is queued. The raw values never reach the analytics store. The decision call itself does see the full IP and User-Agent, because verdicts depend on them.',
	'gdpr.fact.retention.title': '30-day retention',
	'gdpr.fact.retention.body':
		'Raw request events expire after 30 days. An hourly rollup of counts per site, family and verdict is kept for 13 months; shared-reputation entries expire after 6 hours.',
	'gdpr.fact.cookies.title': 'No cookies on your visitors',
	'gdpr.fact.cookies.body':
		'Fencepost sets no cookie unless you enable the client challenge; then one _fencepost token holds the solved proof of work for 30 minutes.',
	'gdpr.fact.dpa.title': 'DPA template and SOC 2-lite docs',
	'gdpr.fact.dpa.body':
		'You are the controller, Fencepost is your processor. An Art. 28 DPA template with technical and organisational measures (each naming the file that implements it) and security documents structured like the SOC 2 criteria are available on request. No certification is claimed.',
	'gdpr.dpoTitle': 'What your DPO will ask, answered in writing',
	'gdpr.dpoLead':
		'The usual questions about a bot-protection vendor, with the answer and where it is documented.',
	'gdpr.q.where': 'Where is the data stored?',
	'gdpr.a.where':
		'In the site’s data region, eu by default. Where each region physically runs depends on the production deployment, which the DPA marks “to be confirmed before signing”.',
	'gdpr.q.what': 'Which personal data is processed?',
	'gdpr.a.what':
		'IP address and User-Agent per request for the decision; stored are only the network prefix and a hash, plus path, method and the verdict.',
	'gdpr.q.long': 'For how long?',
	'gdpr.a.long':
		'30 days for raw events, 13 months for hourly counts without any per-request data.',
	'gdpr.q.subs': 'Which sub-processors?',
	'gdpr.a.subs':
		'The DPA template lists the intended ones: Hetzner, Fly.io, Stripe and an email provider.',
	'gdpr.q.breach': 'What happens in a breach?',
	'gdpr.a.breach':
		'Affected customers are notified without undue delay, so each can meet its 72-hour GDPR deadline.',
	'gdpr.q.delete': 'Can we delete or export everything?',
	'gdpr.a.delete':
		'Owners can purge a site (analytics in its own region included), delete or export the whole organisation; users can delete their account.',
	'gdpr.gapsTitle': 'Not in place yet',
	'gdpr.gapsLead': 'Listed on the trust page, and repeated here so nobody has to find them:',
	'gdpr.gap1': 'No SOC 2 report or other certification, and no external penetration test yet.',
	'gdpr.gap2': 'Production backups with tested restores, monitoring and on-call are open items.',
	'gdpr.gap3':
		'Residency covers stored analytics, not the request path: which decision API the SDK calls is a deployment choice.',
	'gdpr.gap4':
		'Searching or deleting single event rows for a data-subject request is manual today.',
	'gdpr.gap5':
		'The DPA and the legal pages are templates and need a lawyer’s review before signing.',
	'gdpr.notLegal': 'This page describes the system; it is not legal advice.',
	'gdpr.linksTitle': 'Read the sources',
	'gdpr.linkPrivacy': 'Privacy & data (docs)',
	'gdpr.linkTrust': 'Trust & security (docs)',
	'gdpr.linkDpa': 'The DPA template (docs)',
	'gdpr.linkPolicy': 'Privacy policy of this website',
	'gdpr.linkImprint': 'Impressum'
};

export const de: Translation<typeof en> = {
	'gdpr.title': 'DSGVO-konformer KI-Bot-Schutz, entwickelt in Österreich · Fencepost',
	'gdpr.description':
		'Standardmäßig EU-Datenregion, IP-Präfixe statt Adressen, gehashte User-Agents, 30 Tage Rohdaten-Aufbewahrung, eine AVV-Vorlage nach Art. 28 und Sicherheitsdokumente, die Ihre Datenschutzbeauftragten lesen können. Was umgesetzt ist und was nicht.',
	'gdpr.eyebrow': 'DSGVO zuerst · entwickelt in Österreich',
	'gdpr.h1': 'Bot-Schutz, den Ihr Datenschutz freigeben kann',
	'gdpr.sub':
		'Fencepost liest Metadaten der Anfragen, nie Ihren Traffic. Standardmäßig bleibt alles in der EU-Region, gespeichert werden Netzwerk-Präfixe statt IP-Adressen und Hashes statt User-Agents – und es ist schriftlich festgehalten, was das System tut, auch was noch fehlt.',
	'gdpr.ctaDocs': 'Datenschutz & Daten in der Doku',
	'gdpr.ctaTrust': 'Vertrauen & Sicherheit',
	'gdpr.factsTitle': 'Die Fakten, wie sie in der Doku stehen',
	'gdpr.fact.region.title': 'Standardmäßig EU-Datenregion',
	'gdpr.fact.region.body':
		'Jede Website hat eine Datenregion: eu (Standard) oder us (auf Wunsch). Die Lizenz nennt sie, und die Software schreibt und liest die Ereignisse einer Website nur im Speicher ihrer eigenen Region. Eine Region ohne Speicher verwirft Ereignisse, statt sie anderswo zu schreiben. Die Region ist fixiert, sobald ein Schlüssel benutzt oder Daten gespeichert wurden.',
	'gdpr.fact.metadata.title': 'Nur Metadaten, kein Proxy',
	'gdpr.fact.metadata.body':
		'Kein CDN, keine DNS-Änderung: Ihr Traffic läuft nie über Fencepost. Je Anfrage sendet das SDK IP, User-Agent, einige Header, Pfad und Methode – keine Inhalte, keine Cookies außer dem Fencepost-Token, keine Auth-Header.',
	'gdpr.fact.ip.title': 'Keine IP-Adressen oder User-Agents in der Analyse',
	'gdpr.fact.ip.body':
		'Beim Eingang kürzt die Decision-API die IP auf ihr /24- oder /48-Präfix und den User-Agent auf einen 64-Bit-Hash, bevor die Zeile in die Warteschlange geht. Die Rohwerte erreichen den Analysespeicher nie. Der Entscheidungsaufruf selbst sieht IP und User-Agent vollständig, weil die Entscheidung davon abhängt.',
	'gdpr.fact.retention.title': '30 Tage Aufbewahrung',
	'gdpr.fact.retention.body':
		'Rohe Anfrage-Ereignisse verfallen nach 30 Tagen. Eine stündliche Zusammenfassung der Zahlen je Website, Familie und Entscheidung bleibt 13 Monate; Einträge der geteilten Reputation verfallen nach 6 Stunden.',
	'gdpr.fact.cookies.title': 'Keine Cookies bei Ihren Besuchern',
	'gdpr.fact.cookies.body':
		'Fencepost setzt kein Cookie, außer Sie aktivieren die Client-Challenge; dann hält ein einzelnes _fencepost-Token den gelösten Proof of Work für 30 Minuten.',
	'gdpr.fact.dpa.title': 'AVV-Vorlage und SOC-2-lite-Dokumente',
	'gdpr.fact.dpa.body':
		'Sie sind Verantwortlicher, Fencepost ist Ihr Auftragsverarbeiter. Eine AVV-Vorlage nach Art. 28 mit technischen und organisatorischen Maßnahmen (jede mit der Datei, die sie umsetzt) und Sicherheitsdokumente nach dem Aufbau der SOC-2-Kriterien gibt es auf Anfrage. Eine Zertifizierung wird nicht behauptet.',
	'gdpr.dpoTitle': 'Was Ihr Datenschutz fragen wird – schriftlich beantwortet',
	'gdpr.dpoLead':
		'Die üblichen Fragen an einen Anbieter von Bot-Schutz, mit Antwort und Fundstelle.',
	'gdpr.q.where': 'Wo werden die Daten gespeichert?',
	'gdpr.a.where':
		'In der Datenregion der Website, standardmäßig eu. Wo jede Region physisch läuft, hängt vom Produktivbetrieb ab; die AVV markiert das als „vor Unterzeichnung zu bestätigen“.',
	'gdpr.q.what': 'Welche personenbezogenen Daten werden verarbeitet?',
	'gdpr.a.what':
		'IP-Adresse und User-Agent je Anfrage für die Entscheidung; gespeichert werden nur das Netzwerk-Präfix und ein Hash, dazu Pfad, Methode und die Entscheidung.',
	'gdpr.q.long': 'Wie lange?',
	'gdpr.a.long':
		'30 Tage für Roh-Ereignisse, 13 Monate für stündliche Zahlen ohne Daten einzelner Anfragen.',
	'gdpr.q.subs': 'Welche Unterauftragsverarbeiter?',
	'gdpr.a.subs':
		'Die AVV-Vorlage nennt die vorgesehenen: Hetzner, Fly.io, Stripe und einen E-Mail-Dienstleister.',
	'gdpr.q.breach': 'Was passiert bei einer Datenpanne?',
	'gdpr.a.breach':
		'Betroffene Kunden werden unverzüglich informiert, damit jeder seine 72-Stunden-Frist nach DSGVO einhalten kann.',
	'gdpr.q.delete': 'Können wir alles löschen oder exportieren?',
	'gdpr.a.delete':
		'Owner können eine Website samt Analysedaten in ihrer Region löschen und die ganze Organisation löschen oder exportieren; Nutzer können ihr Konto löschen.',
	'gdpr.gapsTitle': 'Noch nicht umgesetzt',
	'gdpr.gapsLead': 'Auf der Trust-Seite aufgeführt und hier wiederholt, damit niemand suchen muss:',
	'gdpr.gap1':
		'Kein SOC-2-Bericht oder andere Zertifizierung und noch kein externer Penetrationstest.',
	'gdpr.gap2':
		'Produktive Backups mit getesteter Wiederherstellung, Monitoring und Bereitschaft sind offene Punkte.',
	'gdpr.gap3':
		'Die Datenresidenz gilt für gespeicherte Analysedaten, nicht für den Anfragepfad: Welche Decision-API das SDK aufruft, ist eine Entscheidung des Betriebs.',
	'gdpr.gap4':
		'Einzelne Ereigniszeilen für eine Betroffenenanfrage suchen oder löschen geht heute nur manuell.',
	'gdpr.gap5':
		'AVV und Rechtstexte sind Vorlagen und müssen vor der Unterzeichnung anwaltlich geprüft werden.',
	'gdpr.notLegal': 'Diese Seite beschreibt das System; sie ist keine Rechtsberatung.',
	'gdpr.linksTitle': 'Die Quellen lesen',
	'gdpr.linkPrivacy': 'Datenschutz & Daten (Doku)',
	'gdpr.linkTrust': 'Vertrauen & Sicherheit (Doku)',
	'gdpr.linkDpa': 'Die AVV-Vorlage (Doku)',
	'gdpr.linkPolicy': 'Datenschutzerklärung dieser Website',
	'gdpr.linkImprint': 'Impressum'
};
