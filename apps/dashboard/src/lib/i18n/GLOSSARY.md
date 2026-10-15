# German UI glossary

Formal address ("Sie") throughout, short imperative button labels
("Speichern", not "Bitte speichern Sie"). Brand and technical terms Germans
keep in English stay English. When a term below does not fit a sentence,
rephrase the sentence rather than inventing a synonym.

| English                        | Deutsch                                        | Note                                                    |
| ------------------------------ | ---------------------------------------------- | ------------------------------------------------------- |
| bot family                     | Bot-Familie                                    | plural Bot-Familien                                     |
| operator                       | Betreiber                                      |                                                         |
| policy                         | Richtlinie                                     | "Standardrichtlinie" for the site default               |
| route rule                     | Routenregel                                    |                                                         |
| verdict                        | Entscheidung                                   | what decide returned for a request                      |
| action                         | Aktion                                         |                                                         |
| allow / block                  | zulassen / blockieren                          | nouns: Zulassen / Blockieren                            |
| limit                          | drosseln                                       | rate limit = Ratenbegrenzung                            |
| cache, tarpit                  | Cache, Tarpit                                  | kept                                                    |
| charge (pay-per-crawl)         | berechnen                                      | Pay-per-Crawl kept                                      |
| monitor mode / enforce         | Überwachen / Durchsetzen                       | "Überwachungsmodus", "würde blockieren" for would-have  |
| allowlist                      | Zulassungsliste                                |                                                         |
| request                        | Anfrage                                        | traffic stays "Traffic"                                 |
| human                          | Mensch                                         |                                                         |
| verified / unverified          | verifiziert / nicht verifiziert                |                                                         |
| AI                             | KI                                             | KI-Crawler, KI-Training, KI-Suche, KI-Agenten           |
| crawler, scraper, bot          | Crawler, Scraper, Bot                          | kept                                                    |
| site                           | Website                                        | the customer's property                                 |
| organisation                   | Organisation                                   |                                                         |
| member, role, owner, viewer    | Mitglied, Rolle, Inhaber, Betrachter           | admin = Admin                                           |
| invite                         | Einladung / einladen                           |                                                         |
| API key, site key              | API-Schlüssel, Site-Key                        |                                                         |
| management token               | Management-Token                               |                                                         |
| SDK, API, webhook, JA4, ASN    | SDK, API, Webhook, JA4, ASN                    | kept                                                    |
| alert, alert rule, destination | Alarm, Alarmregel, Ziel                        |                                                         |
| billing, plan, invoice         | Abrechnung, Tarif, Rechnung                    |                                                         |
| trial, spend cap, usage        | Testphase, Ausgabenlimit, Nutzung              |                                                         |
| overage                        | Mehrverbrauch                                  |                                                         |
| sign in / sign up / sign out   | Anmelden / Registrieren / Abmelden             |                                                         |
| magic link                     | Anmeldelink                                    |                                                         |
| two-factor code                | Bestätigungscode (Zwei-Faktor)                 |                                                         |
| settings, overview, install    | Einstellungen, Übersicht, Installation         |                                                         |
| flag / flagged                 | markieren / Markiert                           | a flag = Markierung                                     |
| data region                    | Datenregion                                    |                                                         |
| audit log                      | Audit-Log                                      |                                                         |
| score, fingerprint             | Score, Fingerprint                             | kept                                                    |
| dashboard, docs                | Dashboard, Doku                                | "Dokumentation" in running text                         |
| time range                     | Zeitraum                                       |                                                         |
| refresh                        | aktualisieren                                  |                                                         |

Numbers, dates and currency come from Intl with the `de` locale
(`12.345`, `5. Jan. 2026`, `1.234,50 $`); never hand-format them. Compact
counts use "Tsd." and "Mio." (`src/lib/utils/format.ts`).
