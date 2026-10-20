import type { Translation } from '../types';

/** /agencies — the Agency Engine pitch and the inquiry form. */
export const en = {
	'ag.title': 'Fencepost for agencies — AI protection & clean analytics for every client site',
	'ag.description':
		'One portfolio across every client site, white-label bot reports under your logo, bot-free GA4 and Plausible data, and a recurring service you can sell: the AI Protection & Clean Analytics Suite.',
	'ag.eyebrow': 'For agencies and publishers',
	'ag.h1': 'The Agency Engine',
	'ag.sub':
		'Clean your clients’ GA4 data from AI noise, protect their sites from aggressive scrapers, and sell it as a white-label service with your name on the report.',
	'ag.ctaPrimary': 'Join the agency waitlist',
	'ag.ctaSecondary': 'See the portfolio view',
	'ag.pitchTitle': 'A recurring service, not a one-off audit',
	'ag.pitchLead':
		'Package it as the “AI Protection & Clean Analytics Suite”: a monthly line item per client, delivered from one dashboard, explained by a report your client can read.',
	'ag.pitch.protect.title': 'Protect',
	'ag.pitch.protect.body':
		'One middleware line per client site, monitor mode first. Block training crawlers, rate-limit AI search, keep verified search engines untouched — per family and per route.',
	'ag.pitch.clean.title': 'Clean',
	'ag.pitch.clean.body':
		'Bot-free numbers for the reports your client already reads: a human-traffic export to put next to GA4 or Plausible, or an opt-in flag that labels automated page loads in the tag itself.',
	'ag.pitch.report.title': 'Report',
	'ag.pitch.report.body':
		'A printable client report under your display name, logo, accent colour and footer text. Print it to PDF for the monthly email, or share an anonymized public report link in the pitch.',
	'ag.featuresTitle': 'What is in the product today',
	'ag.feat.portfolio.title': 'Portfolio across client sites',
	'ag.feat.portfolio.body':
		'Every site on one screen with its mode, automated and blocked shares, trend and alerts of the last 24 hours. The site switcher takes you into any client’s screens.',
	'ag.feat.whitelabel.title': 'White-label client reports',
	'ag.feat.whitelabel.body':
		'Branding per organisation: display name, https logo, accent colour with a contrast check, footer text, and the option to hide “Powered by Fencepost”. The report includes exact request counts and top pages.',
	'ag.feat.analytics.title': 'Clean GA4 and Plausible data',
	'ag.feat.analytics.body':
		'The Analytics check shows the human share per route. Export human traffic as CSV or JSON, or turn on the SDK’s traffic-class flag and exclude “automated” in GA4 or Plausible.',
	'ag.feat.public.title': 'Public report for the pitch',
	'ag.feat.public.body':
		'An opt-in, anonymized, revocable link with shares only — no routes, no IPs, no exact counts. Useful to show a prospect what a site like theirs sees.',
	'ag.feat.alerts.title': 'Alerts per client',
	'ag.feat.alerts.body':
		'New bot family, traffic spike, block-rate jump — to email or Slack, so you hear about a client’s scraper wave before they do.',
	'ag.feat.eu.title': 'EU data region by default',
	'ag.feat.eu.body':
		'Built in Austria. IP prefixes instead of addresses, hashed User-Agents, 30-day raw retention and a DPA template — the questions your clients’ DPOs ask, answered in writing.',
	'ag.howTitle': 'How it runs for an agency',
	'ag.how1.title': 'One organisation, every client site',
	'ag.how1.body':
		'Add each client as a site with its own key. Members and roles are per organisation; the portfolio sums them up.',
	'ag.how2.title': 'Install in monitor mode',
	'ag.how2.body':
		'Next.js, Node, Python, Go, Ruby, PHP or a Cloudflare Worker in front of a site you cannot change. No DNS move, nothing in your client’s critical path.',
	'ag.how3.title': 'Send the first report',
	'ag.how3.body':
		'After a week of monitor data, the client report shows what arrived and what would have been blocked. Then agree the policy with your client and enforce.',
	'ag.honestTitle': 'What is not built yet',
	'ag.honest1': 'Scheduled report emails: today you open the report and print or send it yourself.',
	'ag.honest2':
		'Reseller billing: each organisation is billed directly; there is no agency invoice per client yet.',
	'ag.honest3': 'Custom domains for the public report link.',
	'ag.formTitle': 'Join the agency waitlist',
	'ag.formLead':
		'Tell us how many client sites you run. We answer by email — no sales calls, no automated sequences.',
	'ag.email': 'Work email',
	'ag.company': 'Agency name',
	'ag.sites': 'Client sites (roughly)',
	'ag.message': 'Anything we should know?',
	'ag.optional': 'optional',
	'ag.honeypot': 'Leave this field empty',
	'ag.send': 'Send',
	'ag.sending': 'Sending…',
	'ag.sent': 'Thank you. Your message reached us; we answer by email.',
	'ag.error': 'The message was not sent ({reason}). You can also write to us directly.',
	'ag.mailto': 'Email us instead',
	'ag.mailtoMissing': 'The contact address is published in the Impressum once it is filled in.',
	'ag.privacy':
		'What you enter is delivered to us as an email and not stored by the website. Privacy policy:'
};

export const de: Translation<typeof en> = {
	'ag.title': 'Fencepost für Agenturen – KI-Schutz & saubere Analytics für jede Kunden-Website',
	'ag.description':
		'Ein Portfolio über alle Kunden-Websites, White-Label-Bot-Reports mit Ihrem Logo, botfreie GA4- und Plausible-Daten und ein wiederkehrender Service zum Weiterverkaufen: die „AI Protection & Clean Analytics Suite“.',
	'ag.eyebrow': 'Für Agenturen und Verlage',
	'ag.h1': 'Die Agency Engine',
	'ag.sub':
		'Befreien Sie die GA4-Daten Ihrer Kunden von KI-Rauschen, schützen Sie ihre Websites vor aggressiven Scrapern und verkaufen Sie das als White-Label-Service mit Ihrem Namen auf dem Report.',
	'ag.ctaPrimary': 'Auf die Agentur-Warteliste',
	'ag.ctaSecondary': 'Portfolio-Ansicht ansehen',
	'ag.pitchTitle': 'Ein wiederkehrender Service, kein einmaliges Audit',
	'ag.pitchLead':
		'Verpacken Sie es als „AI Protection & Clean Analytics Suite“: eine monatliche Position je Kunde, geliefert aus einem Dashboard, erklärt durch einen Report, den Ihr Kunde versteht.',
	'ag.pitch.protect.title': 'Schützen',
	'ag.pitch.protect.body':
		'Eine Middleware-Zeile je Kunden-Website, zuerst im Überwachungsmodus. Trainings-Crawler blockieren, KI-Suche drosseln, verifizierte Suchmaschinen unangetastet lassen – je Familie und je Route.',
	'ag.pitch.clean.title': 'Bereinigen',
	'ag.pitch.clean.body':
		'Botfreie Zahlen für die Reports, die Ihr Kunde schon liest: ein Export des menschlichen Traffics neben GA4 oder Plausible, oder ein optionales Flag, das automatisierte Seitenaufrufe direkt im Tag markiert.',
	'ag.pitch.report.title': 'Berichten',
	'ag.pitch.report.body':
		'Ein druckbarer Kunden-Report unter Ihrem Anzeigenamen, Logo, Ihrer Akzentfarbe und Fußzeile. Als PDF drucken für die monatliche Mail oder einen anonymisierten öffentlichen Report-Link im Pitch teilen.',
	'ag.featuresTitle': 'Was das Produkt heute kann',
	'ag.feat.portfolio.title': 'Portfolio über alle Kunden-Websites',
	'ag.feat.portfolio.body':
		'Jede Website auf einem Bildschirm mit Modus, automatisiertem und blockiertem Anteil, Trend und Alarmen der letzten 24 Stunden. Über den Website-Wechsler gelangen Sie in die Ansichten jedes Kunden.',
	'ag.feat.whitelabel.title': 'White-Label-Kunden-Reports',
	'ag.feat.whitelabel.body':
		'Branding je Organisation: Anzeigename, https-Logo, Akzentfarbe mit Kontrastprüfung, Fußzeilentext und die Option, „Powered by Fencepost“ auszublenden. Der Report enthält exakte Anfragezahlen und Top-Seiten.',
	'ag.feat.analytics.title': 'Saubere GA4- und Plausible-Daten',
	'ag.feat.analytics.body':
		'Der Analytics-Check zeigt den menschlichen Anteil je Route. Exportieren Sie menschlichen Traffic als CSV oder JSON, oder aktivieren Sie das Traffic-Klassen-Flag des SDK und schließen Sie „automated“ in GA4 oder Plausible aus.',
	'ag.feat.public.title': 'Öffentlicher Report für den Pitch',
	'ag.feat.public.body':
		'Ein optionaler, anonymisierter, widerrufbarer Link nur mit Anteilen – keine Routen, keine IPs, keine exakten Zahlen. Praktisch, um einem Interessenten zu zeigen, was eine Website wie seine sieht.',
	'ag.feat.alerts.title': 'Alarme je Kunde',
	'ag.feat.alerts.body':
		'Neue Bot-Familie, Traffic-Spitze, Sprung der Blockrate – per E-Mail oder Slack, damit Sie von der Scraper-Welle eines Kunden vor ihm erfahren.',
	'ag.feat.eu.title': 'Standardmäßig EU-Datenregion',
	'ag.feat.eu.body':
		'Entwickelt in Österreich. IP-Präfixe statt Adressen, gehashte User-Agents, 30 Tage Rohdaten-Aufbewahrung und eine AVV-Vorlage – die Fragen der Datenschutzbeauftragten Ihrer Kunden, schriftlich beantwortet.',
	'ag.howTitle': 'So läuft es für eine Agentur',
	'ag.how1.title': 'Eine Organisation, alle Kunden-Websites',
	'ag.how1.body':
		'Legen Sie jeden Kunden als Website mit eigenem Schlüssel an. Mitglieder und Rollen gelten je Organisation; das Portfolio fasst alles zusammen.',
	'ag.how2.title': 'Im Überwachungsmodus installieren',
	'ag.how2.body':
		'Next.js, Node, Python, Go, Ruby, PHP oder ein Cloudflare Worker vor einer Website, die Sie nicht ändern können. Kein DNS-Umzug, nichts im kritischen Pfad Ihres Kunden.',
	'ag.how3.title': 'Den ersten Report senden',
	'ag.how3.body':
		'Nach einer Woche Überwachungsdaten zeigt der Kunden-Report, was angekommen ist und was blockiert worden wäre. Dann stimmen Sie die Richtlinie mit Ihrem Kunden ab und setzen durch.',
	'ag.honestTitle': 'Was noch nicht gebaut ist',
	'ag.honest1':
		'Geplanter Report-Versand per Mail: Heute öffnen Sie den Report und drucken oder senden ihn selbst.',
	'ag.honest2':
		'Wiederverkäufer-Abrechnung: Jede Organisation wird direkt abgerechnet; eine Agenturrechnung je Kunde gibt es noch nicht.',
	'ag.honest3': 'Eigene Domains für den öffentlichen Report-Link.',
	'ag.formTitle': 'Auf die Agentur-Warteliste',
	'ag.formLead':
		'Sagen Sie uns, wie viele Kunden-Websites Sie betreuen. Wir antworten per E-Mail – keine Verkaufsanrufe, keine automatisierten Sequenzen.',
	'ag.email': 'Geschäftliche E-Mail',
	'ag.company': 'Name der Agentur',
	'ag.sites': 'Kunden-Websites (ungefähr)',
	'ag.message': 'Sollten wir noch etwas wissen?',
	'ag.optional': 'optional',
	'ag.honeypot': 'Dieses Feld leer lassen',
	'ag.send': 'Senden',
	'ag.sending': 'Wird gesendet …',
	'ag.sent': 'Danke. Ihre Nachricht ist bei uns angekommen; wir antworten per E-Mail.',
	'ag.error':
		'Die Nachricht wurde nicht gesendet ({reason}). Sie können uns auch direkt schreiben.',
	'ag.mailto': 'Stattdessen per E-Mail',
	'ag.mailtoMissing': 'Die Kontaktadresse steht im Impressum, sobald sie eingetragen ist.',
	'ag.privacy':
		'Ihre Angaben werden uns als E-Mail zugestellt und von der Website nicht gespeichert. Datenschutzerklärung:'
};
