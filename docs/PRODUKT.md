# Fencepost — Was das Produkt kann und wie es aussieht

Stand: 20.10.2026 (Branch `main`). Diese Datei beschreibt den tatsächlichen Funktionsumfang des
Repositorys, nicht die Roadmap. Was noch fehlt, steht am Ende unter „Offen“.

---

## 1. In einem Satz

Fencepost zeigt Website-Betreibern jeden KI-Crawler und Scraper mit Namen, lässt sie pro
Bot-Familie und pro Route entscheiden, wie damit umgegangen wird, und setzt das über eine
einzige Middleware-Zeile in der eigenen App durch: ohne DNS-Umstellung, ohne Proxy davor,
fail-open, mit EU-Datenregion als Standard.

**Positionierung:** „The 1-Line EU-Native AI Bot Defender. Zero DNS friction. Zero GDPR headaches.“
Kategorie: *AI Traffic Governance & Monetization Platform*.

**Zielgruppen:** Entwickler und CTOs (Ingress-Kosten, keine DNS-Komplexität), Publisher und
Content-Sites (Inhalte schützen, saubere Analytics), E-Commerce, Agenturen (Portfolio und
White-Label-Reports für Kunden).

---

## 2. So funktioniert es

1. **Installieren:** ein Paket, eine Middleware-Zeile. Das SDK entscheidet bekannte Bots lokal
   über eine Fast-Path-Tabelle und fragt nur bei Unbekanntem die Decision-API.
2. **Beobachten:** Jede Site startet im Monitor-Modus. Alles wird bewertet und aufgezeichnet,
   nichts wird blockiert; das Dashboard zeigt, was passiert *wäre*.
3. **Entscheiden und durchsetzen:** Pro Bot-Gruppe und Route eine Aktion wählen, dann im
   Dashboard auf „Durchsetzen“ schalten. Das SDK übernimmt die Änderung innerhalb von etwa
   zwei Minuten, ohne Redeploy.

**Aktionen:** `allow` (durchlassen) · `limit` (Rate-Limit, 429) · `cache` (Snapshot
ausliefern) · `tarpit` (verzögern) · `block` (403) · `charge` (Pay-per-Crawl, 402 mit Preis, Beta).

**Ausfallsicherheit:** Hartes Zeitlimit von 25 ms; antwortet die Decision-API nicht, wird die
Anfrage durchgelassen. Abgelaufene oder fehlende Lizenz → das SDK wird zum No-op. Die Website
fällt nie wegen Fencepost aus. Notschalter: `mode: "off"`.

---

## 3. Erkennung: fünf Ebenen

Jede Ebene addiert dokumentierte Gewichte zu einem Automatisierungs-Score von 0–100 und einer
Familien-Vermutung. Kein einzelnes spätes Signal kann allein blockieren.

| Ebene | Was geprüft wird |
|---|---|
| 1 · Identität | User-Agent gegen den Betreiber-Katalog (33 Familien), verifiziert über veröffentlichte IP-Bereiche, Reverse DNS oder **Web Bot Auth** (RFC 9421, Ed25519-Signaturen). Erkennt Gespoofte („spoofed:GPTBot“). |
| 2 · Netzwerk | Rechenzentrums-Bereiche, Roh-Tool-User-Agents (curl, python-requests, Scrapy …), fehlende Browser-Header. |
| 3 · Rate | Anfragerate pro Quelle (Redis, mit hartem 10-ms-Budget). |
| 4 · Späte Ebenen | nur bei unklarem Score: **Verhalten** (Honeypot-Pfade mit Täter-Gedächtnis, HTML-zu-Asset-Verhältnis, metronomisches Timing), **JA4**-TLS-Fingerprint, **HTTP/2-Fingerprint**, optionale **Client-Challenge** (Proof of Work). |
| 5 · Geteilte Reputation | abklingende Aggregate pro Netzpräfix und Fingerprint aus allen zustimmenden Sites. |

Dazu im Schattenmodus: ein **ML-Scoring** (Gradient-Boosted Trees) protokolliert Feature-Vektoren
und bewertet parallel, ändert aber nie ein Urteil (ADR 0003).

---

## 4. Integrationen

| SDK / Vorlage | Einbindung |
|---|---|
| Node.js / Next.js | `@fencepost/node`, `@fencepost/node/next` (Middleware), Express-Hook |
| Cloudflare Worker | fertige Worker-Vorlage |
| Python | ASGI-Middleware (FastAPI, Starlette …) |
| Go | `net/http`-Middleware |
| Ruby | Rack (Rails, Sinatra, Hanami) |
| PHP | PSR-15 (Laravel, Symfony, Slim) |
| CLI | `uvx fencepost-cli access.log`: offline-Log-Analyse für nginx/Vercel/Caddy |
| MCP-Server | Traffic- und Richtlinien-Tools für KI-Assistenten, Schreiben nur mit Bestätigung |

Optional: `exposeTrafficClass` (human/automated-Flag für eigene Analytics), HTTP/2-Fingerprint
über Proxy-Header, `onDecision`-Hook und `status()` im Node-SDK.

Client-IP hinter Proxys: jedes SDK nimmt eine Liste vertrauenswürdiger Proxys (`trustedProxies`,
CIDRs, `loopback`, `private`, Plattformen `cloudflare`/`vercel`/`fly`/`netlify`) und liest
`X-Forwarded-For` von rechts; dieselben Testvektoren (`packages/testdata/client-ip.json`) in allen
Sprachen. Ohne Einstellung bleibt die alte Regel, mit einer einmaligen Warnung.

---

## 5. Das Dashboard (Produkt)

**Monitor**
- **Übersicht:** Requests, Anteil automatisiert, blockiert, unverifiziert, jeweils mit Veränderung;
  Klassifikation über die Zeit, Top-Familien mit Trend und Aktion, Verifikations-Verlauf,
  Benchmarks, Herkunft (Länder, Netze, TLS-Fingerprints), HTTP- und Entscheidungs-Mix, SDK-Zustand
  mit Status „verbunden“ / „veraltet“ (über 10 Minuten keine Meldung) / „nie gesehen“, der auch in
  Installation und Portfolio steht (Heartbeat: decide meldet jede SDK-Anfrage je Site minütlich
  an die Control-Plane).
- **Traffic:** jede gesampelte Anfrage, filterbar (Familie, Klasse, Aktion, Route, Land, ASN,
  Freitext), gespeicherte Ansichten, Drawer mit allen Signalen und der Regel, die gegriffen hat.
- **Bots:** eine Zeile pro Betreiber-Familie mit Zweck, Verifikation, Trend, Aktion; darüber
  **Empfehlungen** aus zustimmenden ähnlichen Sites (ab 5 Sites aus 3 Organisationen).
- **Blockiert** und **Markiert** (eigene Markierungen für Nachverfolgung).

**Control**
- **Richtlinien:** Matrix Bot-Gruppe × Aktion, Routen-Regeln mit eigenem Modus, Allowlist,
  Klartext-Diff vor dem Veröffentlichen, Monitor/Enforce-Schalter, Vorschlags-Assistent.
- **Alarme:** Regeln für neue Familie, Spike, Block-Rate, unsichere Zuordnung, Wochen-Digest,
  Anomalie, Content-Diebstahl; Ziele E-Mail und Slack (mit Block/Allow-Buttons), Test-Versand, Historie.
- **Installation:** Snippets pro Framework, Key-Verwaltung, Status „erstes Event empfangen“.

**Grow**
- **KI-Sichtbarkeit:** welche KI-Suchmaschinen und Assistenten die Seite lesen, welche Routen,
  wie frisch; „blockiert, aber wertvoll“; Besuche, die KI-Assistenten vermitteln.
- **Analytics-Check:** bot-freier Export (CSV/JSON) zum Abgleich mit GA4 und Plausible.
- **Pay-per-Crawl (Beta):** Preise pro Gruppe/Route, 402 mit `crawler-price`, Ledger pro
  Crawler. Abrechnung ist noch nicht live („würde abgerechnet“).
  - *Stufe 0 – Belege und Export (fertig, es fließt kein Geld):* Abrechenbar ist nur eine
    berechnete Anfrage eines per Web Bot Auth signierten und verifizierten Crawlers; sie
    bekommt eine nicht erratbare Beleg-ID (`crawler-receipt: fpr_…`, auch im Ledger).
    Monatsaufstellung je Crawler-Betreiber auf „Monetize“, z. B. „OpenAI hat im Oktober
    41.200 Seiten abgerufen, zu je 0,002 $ = 82,40 $“, mit Positionen, Fencepost-Provision
    15 % als Info-Zeile, separat ausgewiesen: nur per IP verifiziert, nicht verifiziert,
    402 abgelehnt, Überwachungsmodus. Export als CSV (alle Belege) und PDF (Aufstellung +
    SHA-256 über die Belegspalte der CSV) – Verhandlungsgrundlage und Nachweis für die
    eigene Rechnung des Website-Betreibers. Im Admin-Umsatz eine Zeile pro Monat.
  - *Stufe 1 (geplant):* Betreiber-Konten und Rechnungen über Stripe Billing.
  - *Stufe 2 (geplant):* Auszahlung über Stripe Connect, Provision wird einbehalten.
    Auslöser für beide: der erste zahlende Crawler-Betreiber.

**Account**
- **Portfolio:** alle Sites einer Organisation auf einem Bildschirm, White-Label-Kundenberichte.
- **Abrechnung:** Plan, Testphase, Verbrauch, Overage-Schätzung, Ausgabenlimit, Rechnungen,
  Checkout und Kundenportal (derzeit Fake-Stripe, live mit echten Keys ohne Codeänderung).
- **Einstellungen:** Mitglieder und Rollen, Einladungen, Management-Tokens mit Ablauf,
  Sites, Datenregion, Audit-Log.

**Rund um das Dashboard**
- **Login** per Einmal-Link (15 min) oder GitHub; es gibt keinen Demo-Zugang mehr. Ohne Session
  zeigt das Dashboard nichts an, ohne Control Plane „nicht verbunden“ statt Beispieldaten.
- **Registrierung in drei Schritten:**
  1. Geschäfts-E-Mail, Vor- und Nachname, Zustimmung zu AGB und Datenschutz, optional Newsletter.
     Wegwerf-Adressen werden abgelehnt.
  2. Firma: Name, Website, Land, USt-IdNr. (Formatprüfung je Land), Rolle, Größe, Ziele,
     „Wie hast du von uns gehört?“. Das Land bestimmt die Datenregion.
  3. Einrichtungs-Assistent: Site → Key → Installation → erstes Event → Plan.

  Jede Zustimmung wird mit Version, Zeit, IP-Präfix und User-Agent-Hash gespeichert.
  Eingeladene überspringen Schritt 2.
- **Einstellungen → Ihr Konto** (Seitennavigation links): Profil mit Initialen-Avatar,
  E-Mail-Adresse ändern (Link an die neue Adresse, 15 min, einmalig; Hinweis an die alte),
  TOTP-Zweitfaktor mit QR-Code und Wiederherstellungscodes, aktive Sitzungen (Gerät, IP-Netz,
  einzeln oder alle anderen abmelden), Benachrichtigungen je Art, Sprache (E-Mails und App)
  und Zeitzone, Datenexport als JSON, Konto löschen (nicht als letzter Inhaber einer
  Organisation mit Mitgliedern; Inhaberschaft direkt übertragbar).
- **E-Mails über Resend**, sobald der Key in der `.env` steht; sonst nur im Konsolen-Log.
  Benachrichtigungen haben einen Ein-Klick-Abmeldelink (schaltet alle ab), Transaktionsmails
  nicht; einzelne Arten schaltet man in den Einstellungen ab.
- **Geführte Tour** beim ersten Login (10 Stationen, wiederholbar).
- **Öffentlicher Bot-Report** unter `/r/<token>` mit Link-Vorschau, jederzeit widerrufbar.
- Verwaltetes `llms.txt`, das der Richtlinie folgt.
- Deutsch und Englisch, heller und dunkler Modus, Barrierefreiheit nach WCAG 2.2 AA (automatisch geprüft).

---

## 5a. Drei Adressen und das Admin-Panel

| Adresse lokal | Produktion | Inhalt |
|---|---|---|
| `localhost:5173` | `fencepost.dev` | Website, Docs, Rechtstexte |
| `app.localhost:5173` | `app.fencepost.dev` | Login, Registrierung, Dashboard |
| `admin.localhost:5173/admin` | `admin.fencepost.dev` | Admin-Panel |

Das **Admin-Panel** ist nur für Admins (`FENCEPOST_ADMIN_EMAILS`) mit TOTP-Code der letzten 8 Stunden:
- KPIs aus der Datenbank: Nutzer, Organisationen, Aktivierungs-Funnel, MRR/ARR, Testphasen,
  Kündigungen, Overage, Nutzung, Pay-per-Crawl, Systemzustand, Herkunft der Registrierungen.
- Nutzer und Organisationen verwalten: sperren, Plan überschreiben, Testphase verlängern,
  Sessions beenden, Admin-Rechte, löschen. Jede Aktion steht im Audit-Log.
- Impressum, AGB und Datenschutz (de/en) mit Versionen, Vorschau und Diff bearbeiten. Die Website
  zeigt die veröffentlichte Fassung.
- Wesentliche Änderung an AGB oder Datenschutz: Sammel-Mail an alle Nutzer oder Owner, mit
  Fortschritt pro Empfänger. Nutzer bestätigen die neue Fassung beim nächsten Login.

---

## 6. Website und Doku

- **Landing Page:** Hero mit Entscheidungs-Stream, interaktive Erkennungs-Demo („Was passiert
  mit dieser Anfrage?“), Produkt-Tour mit echten Screenshots, Integrationen, Funktionen über das
  Blocken hinaus, Vertrauen & Compliance, Zielgruppen, ehrlicher Vergleich, Pricing, FAQ.
- **Pricing**, **Crawler-Verzeichnis**, **Status**, **Rechtliches** (Impressum, AGB,
  Datenschutz als Vorlagen mit Platzhaltern).
- **Docs:** Getting started, Erkennung, Richtlinien, Connectivity & API, Management-API,
  SDK-Seiten (Next.js, Worker, FastAPI, Go, Ruby, PHP), CLI, MCP, Privacy, Trust.
- Scraper-Radar (funktioniert ohne installiertes Fencepost), Bot Directory pro Familie,
  DSGVO-Seite, Ressourcen-Hub, neue Positionierungstexte.
- Die Agentur-Seite ist fertig, aber ausgeblendet (`SHOW_AGENCIES = false`).
- Statt „Zum Dashboard“ stehen überall „Anmelden“ und „Registrieren“.

---

## 7. Pläne

Alle Zahlen stehen als Konstanten in
`apps/control/src/fencepost_control/services/plans.py`, serverseitig durchgesetzt (402
`plan_required` mit Upgrade-Link in die Abrechnung). Neue Organisationen testen 14 Tage Growth
ohne Karte. Der frühere Tarif „Scale“ heißt jetzt „Agency“ (Migration vorhanden).

| Plan | Preis/Monat | Requests | Freischaltung |
|---|---|---|---|
| Free / Dev | 0 € | bis 50.000 | nur Beobachtung, Standard-Katalog |
| Starter | 29 € | bis 500.000 | Durchsetzung, GA4/Plausible-Export, Alarme per E-Mail und Slack, Routenregeln |
| Growth | 149 € | bis 5 Mio. | Pay-per-Crawl Beta, Client-Challenge, Benchmarks & Empfehlungen |
| Agency | ab 399 € | ab 15 Mio. | Portfolio, White-Label-Reports, SLA, dedizierte EU-Infrastruktur |

Overage 12 € pro weiterer Million, anteilig auf den Cent (fail-open, nie harte Abschaltung;
nur ein selbst gesetztes Ausgabenlimit stoppt), 15 % Provision auf abgerechnete
Pay-per-Crawl-Gebühren (Abrechnung noch nicht live). SLA und dedizierte EU-Rechenkapazität
sind bisher nur Text.

---

## 8. Datenschutz und Sicherheit

- **Datenregion** pro Site: `eu` (Standard) oder `us`; jede Schreib- und Lese-Operation bleibt in
  der Region, fehlt ein Speicher, werden Daten verworfen statt umgeleitet.
- **Gespeichert wird:** IP nur als /24- bzw. /48-Präfix, User-Agent nur als 64-Bit-Hash, Pfad ohne
  Query. Rohdaten 30 Tage, Stunden-Aggregate 13 Monate, Reputation 6 Stunden.
- AVV-Vorlage (Art. 28 DSGVO) und SOC-2-lite-Dokumente (keine Zertifizierung).
- CSRF-Schutz, serverseitige Sessions, `__Host-`-Cookies, Rate-Limits beim Login, Management-Tokens
  mit Ablauf, TOTP, Löschen und Export auf Org-, Site- und Nutzer-Ebene.
- Abhängigkeits-Scans in CI (pip-audit, pnpm audit, govulncheck, bundler-audit, composer audit) und ein Container-Image-Scan mit Trivy.

---

## 9. Architektur

| Komponente | Technik | Aufgabe |
|---|---|---|
| `apps/dashboard` | SvelteKit 2, Svelte 5, statische SPA | Website, Docs, Dashboard |
| `apps/control` | FastAPI, SQLAlchemy, Alembic, Postgres | Accounts, Richtlinien, Billing, Dashboard-API, Jobs |
| `services/decide` | Go | Decision-API im Hot Path, Lizenzen (JWT), Events |
| `services/scorer` | Python | Events aus Redpanda → ClickHouse, Reputation → Redis |
| `services/trainer` | Python, scikit-learn | ML-Training (Schattenmodus) |
| `packages/*` | 6 SDKs, Bot-Katalog, CLI, MCP | Integration |
| `apps/testbed` | Next.js | Test-Site mit Live-Konsole und Troubleshooting |
| `sim/` | Docker Compose | komplettes Labor mit Simulator (`make up`) |
| `deploy/coolify` | Docker Compose | Produktions-Stack, Anleitung in `docs/deploy/coolify.md` |
| `tests/e2e` | Playwright | ~190 Browser-Tests inkl. Barrierefreiheit |

Speicher: Postgres (Konten, Richtlinien), ClickHouse (Events, pro Region), Redis (Raten,
Reputation), Redpanda (Event-Bus).

---

## 10. Farbschema und Design

Ruhiges, modernes Developer-SaaS in warmem Creme und Salbeigrün. Die Farbwerte sind auf Kontrast
und Farbenblindheit geprüft; Quelle: `apps/dashboard/src/lib/styles/tokens.css`, Regeln in
`apps/dashboard/DESIGN.md`.

### Hell

| Token | Wert | Verwendung |
|---|---|---|
| `--bg` | `#f6f4ef` | Seitenhintergrund (Creme) |
| `--bg-panel` | `#edeae2` | Wells, Code-Blöcke, Tabellenkopf |
| `--surface` | `#ffffff` | Karten, Popover, Drawer |
| `--surface-2` | `#faf9f6` | Hover-Zeilen, Zebra |
| `--ink` | `#2b2b2b` | Primärtext |
| `--ink-2` | `#5a5a57` | Sekundärtext, Achsen |
| `--rule` | `#d9d5cc` | Trennlinien, Diagramm-Raster |
| `--border` | `rgba(43,43,43,.09)` | Karten- und Control-Rahmen |
| `--accent` | `#5c6d5b` | **Salbeigrün**: Primär-Buttons, aktive Navigation, „allow“ |
| `--accent-hover` | `#4f5f4e` | Hover des Primär-Buttons |
| `--warn` | `#8f5b26` | limit / cache / tarpit |
| `--block` | `#8a3b3b` | nur „block“, sparsam |
| `--accent-text` / `--warn-text` / `--block-text` | `#4a5a49` / `#7b4d1f` / `#8a3b3b` | farbiger Text auf Tönungen (AA) |

### Dunkel (eigens gestaltet, nicht invertiert)

| Token | Wert |
|---|---|
| `--bg` | `#1e1e1c` |
| `--bg-panel` / `--surface` | `#282826` |
| `--surface-2` | `#2e2e2b` |
| `--ink` / `--ink-2` | `#ece9e1` / `#a8a49b` |
| `--rule` | `#3a3936` |
| `--accent` | `#8fa48d` |
| `--warn` | `#d09050` |
| `--block` | `#d57d74` |

### Diagrammfarben (kategorial, feste Reihenfolge)

| | Hell | Dunkel | Klasse |
|---|---|---|---|
| `--cat-1` | `#bcb4a3` | `#c7bda8` | Menschen |
| `--cat-2` | `#6b7f6a` | `#6d896b` | verifizierte Suche |
| `--cat-3` | `#334c69` | `#8baed6` | verifizierte KI-Crawler |
| `--cat-4` | `#a66a2c` | `#b47638` | unverifizierte Automatisierung |
| `--cat-5` | `#6e4a62` | `#d0a0c0` | unbekannt |

Abgeleitete Töne entstehen per `color-mix` aus diesen Werten (`--*-soft`, `--*-tint`, Glows),
neue Farbtöne werden nicht eingeführt.

### Form und Typografie

- **Schrift:** Inter Variable für alles Lesbare, JetBrains Mono nur für Code, Keys, IDs und
  Datenwerte. Skala 12 · 13 · 15 · 18 · 22 · 28 · 40 px, Display 48–64 px mit −0,03 em Laufweite.
- **Radien:** 6 · 10 · 14 · 20 px, Pills (999 px) für Badges, Chips, Toggles und Segment-Controls.
- **Tiefe:** zweistufige weiche Schatten (`--shadow-sm/md/lg`), Glas-Header mit Unschärfe,
  weiche Glows in Salbei und Bernstein statt Rastertextur.
- **Maße:** Tabellenzeile 40 px, Buttons 34 px, Eingaben 36 px, Sidebar 240 px, Topbar 56 px.
- **Bewegung:** 150–220 ms mit `cubic-bezier(0.2, 0.8, 0.2, 1)`; respektiert
  `prefers-reduced-motion` und den „Animationen pausieren“-Schalter.
- **Icons:** eigenes Strich-Icon-Set mit 40 Icons, keine Abhängigkeit.
- Desktop-first (1040–1440 px), keine Handy-Layouts im MVP.

---

## 11. Offen

- Last- und Chaostest, Verteiler für die Bot-Tabellen an mehrere PoPs.
- Pay-per-Crawl-Abrechnung Stufe 1 (Stripe Billing) und 2 (Stripe Connect); Stufe 0
  (Belege, Monatsaufstellung, CSV/PDF) ist fertig.
- Echter Produktiv-Deploy auf Hetzner/Coolify, echte Stripe-Keys. Resend ist eingebaut und
  braucht nur noch Key und Absender in der `.env`.
- E-Mail-Vorlagen nur auf Englisch.
- Support-Übernahme eines Nutzerkontos im Admin-Panel.
- Firmendaten in den Rechtsvorlagen, anwaltliche Prüfung, externer Penetrationstest.
- Produkt-Screenshots der Landing Page im neuen Design neu aufnehmen.
- Marketplace-Listings (Vercel, Netlify, WordPress, Shopify).
