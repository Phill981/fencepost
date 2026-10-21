# Fencepost auf Coolify (Hetzner) betreiben

Schritt-für-Schritt-Anleitung für die Produktionsinstallation von Fencepost
als **eine** Coolify-Ressource vom Typ „Docker Compose“ aus diesem Repository.
Die Compose-Datei ist [`deploy/coolify/docker-compose.yml`](../../deploy/coolify/docker-compose.yml);
sie ist aus dem Sim-Lab (`sim/docker-compose.yml`) abgeleitet, aber ohne
Simulator, ohne Dev-Secrets und ohne veröffentlichte Ports.

```
Browser ──https://<domain> (Website) · https://app.<domain> (Produkt)──▶ dashboard (nginx, statische SPA)
                                      │ /api/v1 (Cookie, CORS)
                                      ▼
                        https://control.<domain> ──▶ control (FastAPI) ──▶ postgres, redis (db 2), clickhouse
                                                        ▲ /internal/v1 (Entitlements, Policies, Usage)
Kunden-SDK ──https://api.<domain>──▶ decide (Go) ──Events──▶ redpanda ──▶ scorer ──▶ clickhouse
                                        └── redis (db 0: Rate-Counter, Verhalten, fp:rep:* Reputation)
```

Alles außer den öffentlichen Hostnamen (Abschnitt 2) bleibt im internen Netz der
Ressource (`expose`, keine `ports`). TLS macht Coolifys Proxy (Traefik mit
Let's Encrypt), die Container sprechen untereinander HTTP.

Was die Dienste untereinander sprechen (jeder Hop mit Adresse, Credential,
Timeout und Cache), die Decide-API auf dem Draht, Cookies/CORS über Subdomains,
Uhren, Health-Endpunkte und eine allgemeine Fehlertabelle stehen in der
Docs-Seite **Connectivity & API** des Dashboards —
`https://<domain>/docs/connectivity` (im Repo:
`apps/dashboard/src/lib/docs/pages/connectivity.ts`). Diese Anleitung
wiederholt das nicht; sie beschreibt, was an der Coolify-Installation hängt.

## Inhalt

1. [Voraussetzungen](#1-voraussetzungen)
2. [Hostnamen und DNS](#2-hostnamen-und-dns)
3. [Ressource aus dem Repository anlegen](#3-ressource-aus-dem-repository-anlegen)
4. [Domains pro Service](#4-domains-pro-service)
5. [Umgebungsvariablen](#5-umgebungsvariablen)
6. [Erstes Deployment](#6-erstes-deployment)
7. [Erste Schritte nach dem Start](#7-erste-schritte-nach-dem-start)
8. [Erste Site, erster Key, SDK anbinden](#8-erste-site-erster-key-sdk-anbinden)
9. [Verifizieren mit curl](#9-verifizieren-mit-curl)
10. [Datenregion](#10-datenregion)
    - [10a. Mehrere Decide-PoPs: Tabellen-Publisher](#10a-mehrere-decide-pops-tabellen-publisher)
11. [Leichtere Variante ohne Redpanda und Scorer](#11-leichtere-variante-ohne-redpanda-und-scorer)
12. [Backups und Wiederherstellung](#12-backups-und-wiederherstellung)
13. [Updates und Rollback](#13-updates-und-rollback)
14. [Monitoring](#14-monitoring)
15. [Vorgebaute Images aus GHCR](#15-vorgebaute-images-aus-ghcr)
16. [Häufige Fehler](#16-häufige-fehler)
17. [Checkliste](#17-checkliste)

## 1. Voraussetzungen

- **Hetzner Cloud Server**, Ubuntu 24.04, x86. Der volle Stack (Postgres,
  Redis, ClickHouse, Redpanda, Scorer, Control, Decide, Dashboard) plus
  Coolify selbst braucht etwa 5–6 GB RAM im Leerlauf:
  - Minimum **CX32 / CPX31** (4 vCPU, 8 GB): funktioniert mit den Standard-Limits
    (`CLICKHOUSE_MEMORY_LIMIT=3g`, `REDPANDA_MEMORY=1G`), aber ohne Luft.
  - Empfohlen **CX42 / CPX41** (8 vCPU, 16 GB); dann `CLICKHOUSE_MEMORY_LIMIT=6g`.
  - Ohne Redpanda/Scorer ([Abschnitt 11](#11-leichtere-variante-ohne-redpanda-und-scorer))
    reicht die kleine Stufe gut.
  - Disk: 80 GB; ClickHouse hält 30 Tage Rohdaten (gesampelt), Redpanda ein paar
    Stunden Topic.
- **Coolify** (v4) auf dem Server installiert
  (`curl -fsSL https://cdn.coollabs.io/coolify/install.sh | bash`), Coolify-UI
  per Hetzner-Firewall nur von der eigenen IP erreichbar (Port 8000), sonst nur
  22, 80, 443 offen. Coolify selbst belegt auf dem Host die Ports 8000 (UI),
  80/443 (Proxy) und 6001/6002 — Fencepost veröffentlicht **keine** Host-Ports,
  es gibt also keinen Konflikt.
- **Domain** mit DNS-Zugriff, siehe nächster Abschnitt.
- Eine Uhr, die stimmt: Hetzner-Images laufen mit `systemd-timesyncd`, bitte
  nicht abschalten (Magic-Links 15 min, Lizenz-JWTs 24 h, TOTP ±30 s, Stripe-
  und Slack-Signaturen 5 min — alles hängt an der Systemzeit).
- Lokal: `git`, `openssl` (für die Secrets), `curl`.

## 2. Hostnamen und DNS

Sieben A-Records (plus AAAA, wenn der Server IPv6 hat) auf die Server-IP:

| Host | Service | Wer ruft ihn auf |
| --- | --- | --- |
| `<domain>` (Apex) | `dashboard` | Browser: Website — Landing, Docs, Pricing, Radar, Bot-Verzeichnis, Guides, Rechtliches, Status-Seite, öffentliche Reports `/r/*` |
| `www.<domain>` | `dashboard` | leitet per 301 auf `<domain>` um (nginx) |
| `app.<domain>` | `dashboard` | Browser: das Produkt — Login, Signup, Onboarding, Einladungen, alle App-Screens |
| `admin.<domain>` | `dashboard` | Browser: das Admin-Panel (`/admin`) — nur Admins mit TOTP ([Abschnitt 5a](#5a-admin-panel)) |
| `control.<domain>` | `control` | Browser (`/api/v1`, `/auth`), Stripe-/Slack-Webhooks |
| `api.<domain>` | `decide` | Kunden-SDKs (`/v1/license`, `/v1/decide`, `/v1/events`) |
| `decide.<domain>` | `decide` | zweiter Name für dasselbe (Python-SDK-Default) |

Warum genau so:

- **Cookies.** Mit `FENCEPOST_ENVIRONMENT=production` heißen die Session-Cookies
  `__Host-fp_session` / `__Host-fp_csrf`: `Secure`, `Path=/`, **ohne** `Domain`.
  Sie gehören also exakt dem Host `control.<domain>` und werden nur über https
  gesetzt. Website (`<domain>`) und Produkt (`app.<domain>`) schicken sie mit
  `credentials: 'include'` mit, weil `SameSite=Lax`-Cookies bei Aufrufen innerhalb
  derselben *Site* (gleiche registrierbare Domain `<domain>`) mitgehen. Dashboard
  und Control-Plane müssen deshalb **Subdomains derselben Domain** sein; zwei
  verschiedene Domains funktionieren nicht.
- **CORS und CSRF.** Die Control-Plane erlaubt Cookie-Aufrufe nur von
  `FENCEPOST_DASHBOARD_URL` (= `FENCEPOST_APP_URL`), `FENCEPOST_SITE_URL`,
  `FENCEPOST_BASE_URL` und dem optionalen `FENCEPOST_CORS_ORIGINS`; die
  Compose-Datei setzt sie aus den Variablen in Abschnitt 5.
  Jede Abweichung (http statt https, Schrägstrich am Ende, anderer Host) ist ein
  CORS- oder CSRF-Fehler.
- **`api.` für die Entscheidungs-API.** Die SDKs (Node, Go, PHP, Ruby, Worker)
  sprechen ohne Konfiguration `https://api.fencepost.dev` an, das Python-SDK
  `https://decide.fencepost.dev`. Beide Namen zeigen auf `decide`, damit die
  Defaults stimmen, wenn `<domain>` = `fencepost.dev` ist; andernfalls setzen
  Kunden `FENCEPOST_API_URL` (siehe [Abschnitt 8](#8-erste-site-erster-key-sdk-anbinden)).
  Die Control-Plane heißt deshalb `control.`, nicht `api.`.
- **Website und Produkt: ein Build, zwei Hosts.** Der `dashboard`-Service
  trägt beide Namen; nginx liefert für jeden denselben Build aus. Die SPA
  schickt jede Seite auf ihren Host (`apps/dashboard/README.md`, „Two hosts“):
  wer `https://<domain>/overview` tippt, landet ohne Flackern auf
  `https://app.<domain>/overview`, `https://app.<domain>/pricing` geht auf die
  Website, und `https://app.<domain>/` öffnet das Dashboard. Dafür werden
  `FENCEPOST_SITE_URL` und `FENCEPOST_APP_URL` beim Build als
  `PUBLIC_SITE_URL` / `PUBLIC_APP_URL` eingebacken. Sign-in-Links,
  Einladungen und Checkout-Rücksprünge zeigen auf `app.<domain>`, die
  Footer-Links der Mails und Report-Links (`/r/<token>`) auf `<domain>`.

## 3. Ressource aus dem Repository anlegen

Das Repository ist privat. Zwei Wege, Coolify hineinzulassen
([Coolify: CI/CD with Git Providers](https://coolify.io/docs/applications/ci-cd)):

- **GitHub App (empfohlen):** Coolify → *Sources* → *+ Add* → *GitHub App*,
  den Assistenten durchlaufen (App auf dem GitHub-Konto/der Organisation
  installieren, nur das Fencepost-Repo freigeben). Vorteil: Webhooks für
  Auto-Deploy bei Push werden automatisch eingerichtet.
- **Deploy Key:** Coolify → *Keys & Tokens* → neuen SSH-Key erzeugen, den
  Public Key als *Deploy key* (read-only) im GitHub-Repo eintragen. Webhooks
  dann von Hand (Repo → Settings → Webhooks → Coolify-URL aus der Ressource).

Dann die Ressource:

1. *Projects* → Projekt anlegen (z. B. „Fencepost“) → Environment `production`
   → **+ New** → *Private Repository (with GitHub App)* bzw. *(with Deploy Key)*.
2. Repository `fencepost`, Branch `main`.
3. **Build Pack: Docker Compose.**
4. **Base Directory: `/deploy/coolify`** und **Docker Compose Location:
   `/docker-compose.yml`**. Beides ist wichtig: Coolify startet Compose mit
   `--project-directory <Base Directory>`; die Build-Kontexte in der
   Compose-Datei (`../..` = Repo-Root) und alles andere sind relativ zu diesem
   Verzeichnis gerechnet. Mit Base Directory `/` würden die Kontexte aus dem
   Repository hinauszeigen.
5. Speichern. Coolify liest die Compose-Datei, zeigt die Services und legt
   für jede `${VAR}`-Referenz eine Umgebungsvariable an; `${VAR:?}` sind
   Pflichtfelder, ohne die kein Deploy startet
   ([Coolify: Docker Compose build pack](https://coolify.io/docs/applications/builds/docker-compose),
   „Environment variables“).

Einstellungen, die so bleiben wie sie sind: *Advanced → Docker compose →
Connect to predefined network* **aus** (sonst teilt sich der Stack ein Netz mit
Coolifys eigenem `redis`/`postgres`, und der Name `redis` ist nicht mehr
eindeutig — die Lektion aus dem Madison-Deployment). Dazu kommt die
Sicherheit: Redpanda hat **keine Authentifizierung** (Decide und Scorer haben
noch keine SASL-Einstellungen), sein eigenes Compose-Netz ist der einzige
Zugriffsschutz. Postgres, Redis und ClickHouse verlangen Passwörter, sind aber
ebenso nur in diesem Netz erreichbar (`expose`, keine `ports:`) — so muss es
bleiben. *Build arguments* auf dem
Default lassen: die beiden Build-Args des Dashboards stehen in der Compose-Datei.
*Preserve repository during deployment* ist nicht nötig, weil nichts aus dem
Repo per Bind-Mount in Container gelangt — alle Dateien (Schema, Init-Skripte,
Bot-Katalog) sind in die Images gebacken.

## 4. Domains pro Service

Bei einer Compose-Ressource bekommt jeder Service seine Domain(s) einzeln.
Coolify erzeugt die Proxy-Labels und das TLS-Zertifikat selbst; eigene
Traefik-Labels braucht und schreibt man nur im „Raw“-Modus
([Coolify: Docker Compose build pack, „Domains“](https://coolify.io/docs/applications/builds/docker-compose)).

Ressource → **Domains** → *Add domain* → Service wählen, dann die URL **mit
Container-Port**:

| Service | Domain (so eintragen) |
| --- | --- |
| `dashboard` | `https://<domain>:8080,https://www.<domain>:8080,https://app.<domain>:8080,https://admin.<domain>:8080` |
| `control` | `https://control.<domain>:8000` |
| `decide` | `https://api.<domain>:8080,https://decide.<domain>:8080` |

Mehrere Domains eines Services trennt man im Feld mit Kommas. Immer `https://` — das `Secure`-Cookie und die CORS-Origins hängen am Schema.
Der `:port` am Ende sagt dem Proxy, welchen Container-Port er anspricht;
öffentlich bleibt es 443. Das Dashboard-Image ist `nginx-unprivileged`
(läuft nicht als root) und lauscht deshalb auf **8080**, nicht auf 80 — wer von
einem älteren Stand kommt, ändert die vier Dashboard-Domains von `:80` auf
`:8080`, sonst antwortet der Proxy mit 502.

Die Compose-Datei deklariert auf den drei Services die magischen Variablen
`SERVICE_URL_CONTROL_8000`, `SERVICE_URL_DECIDE_8080` und
`SERVICE_URL_DASHBOARD_8080`. Coolify füllt sie aus der Domain-Konfiguration des
jeweiligen Services (Service-Name groß, Port als Suffix; `-` und `.` werden zu
`_`); daraus kommen `FENCEPOST_BASE_URL` und die Build-Args `PUBLIC_CONTROL_URL`
/ `PUBLIC_DECIDE_URL`. Welcher der drei Dashboard-Namen in
`SERVICE_URL_DASHBOARD_8080` landet, ist bei mehreren Domains nicht festgelegt;
deshalb liest die Compose-Datei Website und Produkt **nicht** daraus, sondern
aus `FENCEPOST_SITE_URL` und `FENCEPOST_APP_URL` (Abschnitt 5). Nach dem Eintragen der Domains unter *Environment Variables*
prüfen, dass die drei `SERVICE_URL_*` mit `https://…` und ohne Schrägstrich am
Ende gefüllt sind. Falls deine Coolify-Version sie leer lässt: einfach von Hand
eintragen, es sind gewöhnliche Variablen (bei `decide` die `api.`-URL).

## 5. Umgebungsvariablen

Ressource → *Environment Variables*. Secrets erzeugst du lokal:

```sh
openssl rand -hex 32     # einmal pro Secret ausführen
```

**Pflicht** (`${VAR:?}` in der Compose-Datei; ohne Wert startet kein Deploy):

| Variable | Wert | Wofür |
| --- | --- | --- |
| `POSTGRES_PASSWORD` | `openssl rand -hex 32` | Postgres-User `fencepost`; steckt auch in `FENCEPOST_DATABASE_URL` |
| `CLICKHOUSE_PASSWORD` | `openssl rand -hex 32` | ClickHouse-Admin `fencepost`; nur Init-Skript und Healthcheck melden sich damit an |
| `CLICKHOUSE_FP_PASSWORD` | `openssl rand -hex 32` | Service-User `fp` der Control-Plane: `SELECT` plus `ALTER DELETE` (Site-Löschung, Betroffenenanfragen) |
| `CLICKHOUSE_INGEST_PASSWORD` | `openssl rand -hex 32` | Service-User `fp_ingest` von Decide und Scorer: `INSERT` (`events`, `crawl_ledger`, `features`) plus `SELECT` auf genau die sechs `events`-Spalten, die die Materialized View `events_hourly` liest (keine IP-Präfixe, keine UA-Hashes) |
| `REDIS_PASSWORD` | `openssl rand -hex 32` | `requirepass` von Redis; steckt in den `REDIS_URL`s von Decide, Scorer und Control |
| `FENCEPOST_SECRET_KEY` | `openssl rand -hex 32` | signiert Sessions, Magic-Links, CSRF-Token; verschlüsselt TOTP-Secrets (Rotation = alle Authenticator-Apps ungültig) |
| `FENCEPOST_INTERNAL_TOKEN` | `openssl rand -hex 32` | `X-Internal-Token` zwischen Decide und Control |
| `FENCEPOST_JWT_SECRET` | `openssl rand -hex 32` | HS256-Secret der Lizenz-JWTs, die Decide an die SDKs ausgibt |
| `SERVICE_URL_CONTROL_8000` | `https://control.<domain>` | von Coolify gefüllt (Abschnitt 4) |
| `SERVICE_URL_DECIDE_8080` | `https://api.<domain>` | von Coolify gefüllt |
| `SERVICE_URL_DASHBOARD_8080` | eine der Dashboard-Domains | von Coolify gefüllt, wird nicht weiterverwendet |
| `FENCEPOST_SITE_URL` | `https://<domain>` | Website-Origin: Build-Arg `PUBLIC_SITE_URL` (Canonical/OG, Host-Weiche), Mail-Footer, Report-Links; CORS/CSRF |
| `FENCEPOST_APP_URL` | `https://app.<domain>` | Produkt-Origin: Build-Arg `PUBLIC_APP_URL`, `FENCEPOST_DASHBOARD_URL` (Sign-in-, Einladungs-, Checkout-Links, Mail-Buttons); CORS/CSRF. Beide gleich = Website und Produkt auf einem Origin |

| `FENCEPOST_ADMIN_URL` | `https://admin.<domain>` | Admin-Panel-Origin (empfohlen; [5a](#5a-admin-panel)): Build-Arg `PUBLIC_ADMIN_URL`, Ziel der Admin-Anmeldelinks; CORS/CSRF. Gesetzt, beantwortet die Admin-API nur noch Anfragen von genau diesem Origin. Leer = `/admin` auf `app.<domain>` |
| `FENCEPOST_METRICS_TOKEN` | `openssl rand -hex 32` | **Pflicht:** Bearer-Token für `/metrics` (listet sonst die Sites aller Kunden); ohne Token startet die Control-Plane nicht (die Compose-Datei verlangt ihn mit `:?`) |
| `FENCEPOST_STRIPE_SECRET_KEY` + `FENCEPOST_STRIPE_WEBHOOK_SECRET` **oder** `FENCEPOST_BILLING_OFFLINE=1` | Stripe-Keys / `1` | **Pflicht, eins von beiden:** Live-Billing (Schritte in `apps/control/README.md` → „Going live with Stripe“, Webhook-URL `https://control.<domain>/webhooks/stripe`) oder bewusst ohne Zahlungen: dann läuft FakeStripe, niemand kann einen Tarif kaufen (Tarife nur im Admin-Panel), und `/webhooks/stripe` lehnt jedes Ereignis ab. Ohne beides startet die Control-Plane nicht; das Start-Log nennt den Modus (`billing: …`) |

Die drei Datenbank-Passwörter (`CLICKHOUSE_FP_PASSWORD`,
`CLICKHOUSE_INGEST_PASSWORD`, `REDIS_PASSWORD`) landen in Verbindungs-URLs und
im SQL des Init-Skripts: nur Buchstaben, Ziffern und `._~-` — `openssl rand -hex
32` erfüllt das. Andere Zeichen lässt das ClickHouse-Init-Skript gar nicht
durch (`clickhouse-init: FP password may only contain …`). Alle vier
Passwörter müssen verschieden sein.

Die Control-Plane und Decide **verweigern den Start**, wenn eines ihrer Secrets
leer ist oder dem Dev-Default entspricht (`refusing to start … with the shipped
dev value`), sobald `FENCEPOST_ENVIRONMENT` nicht `dev`/`test` ist. Die
Control-Plane nimmt ohne Angabe ohnehin `production` an (nur ein ausdrückliches
`dev`/`test` schaltet Dev-Secrets, `dev_link`, `/docs` und FakeStripe-Webhooks
frei); die Compose-Datei setzt `production` zusätzlich fest. Ebenso verweigert
sie den Start ohne `FENCEPOST_METRICS_TOKEN` (solange Metriken an sind) und
ohne Billing-Konfiguration (Tabelle oben).

**Optional** (haben in der Compose-Datei einen leeren oder den Code-Default):

| Variable | Wann setzen |
| --- | --- |
| `FENCEPOST_RESEND_API_KEY`, `FENCEPOST_EMAIL_FROM` | echte Sign-in-Mails über [Resend](https://resend.com): API-Key plus eine bei Resend verifizierte Absenderadresse (`Fencepost <login@<domain>>`). Ohne Key loggt der Console-Emailer (Abschnitt 7) |
| `FENCEPOST_ALERT_FROM` | Absender für Alert-/Digest-Mails; versendet wird erst, wenn **beide** (Resend-Key + Alert-From) gesetzt sind |
| `FENCEPOST_EMAIL_REPLY_TO` | optional: `Reply-To` für alle Mails (ein betreutes Postfach) |
| `FENCEPOST_BLOCK_DISPOSABLE_EMAILS` | Standard `1`: Registrierungen mit Wegwerf-Adressen ablehnen |
| `FENCEPOST_STRIPE_AUTOMATIC_TAX` | nur live: Stripe Tax berechnet die USt im Checkout |
| `FENCEPOST_CONSOLE_EMAILER_UNSAFE` | nur für Weg B (Abschnitt 7): ohne Resend-Key stehen Mails samt Anmeldelinks im Log; danach wieder entfernen |
| `FENCEPOST_CORS_ORIGINS` | nur für einen weiteren Browser-Origin außer Website und Produkt (die beiden sind automatisch erlaubt) |
| `FENCEPOST_ADMIN_EMAILS` | kommagetrennte Adressen der Admins (nur hier in Coolify, nie im Repo); siehe [5a](#5a-admin-panel) |
| `FENCEPOST_COMPANY_NAME`, `_LEGAL_FORM`, `_ADDRESS`, `_REGISTER`, `_VAT_ID`, `_EMAIL` | Rückfall für das Impressum im Mail-Footer; das im Admin-Panel gepflegte Firmenprofil hat Vorrang |
| `FENCEPOST_GITHUB_CLIENT_ID`, `FENCEPOST_GITHUB_CLIENT_SECRET` | Login mit GitHub; OAuth-Callback `https://control.<domain>/auth/github/callback` |
| `FENCEPOST_SLACK_SIGNING_SECRET` | interaktive Slack-Alert-Buttons |
| `FENCEPOST_OTEL_ENDPOINT`, `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_TRACES_SAMPLER_ARG` | Tracing (Abschnitt 14) |
| `EVENTS_SINK` | `kafka` (Default) oder `clickhouse` (Abschnitt 11) |
| `REDIS_HOT_PATH_TIMEOUT` | Redis-Budget pro Entscheidung, Default `10ms` |
| `REDIS_BREAKER_FAILURES` | Default `50`: so viele Netzwerkfehler in Folge (ohne Erfolg seit 100 ms), dann fragt Decide Redis 1 s lang gar nicht mehr (fail-fast statt 10 ms Warten pro Entscheidung); `0` schaltet das ab |
| `FENCEPOST_TABLES_S3_*`, `FENCEPOST_TABLES_SIGNING_KEY`, `TABLES_S3_ACCESS_KEY`, `TABLES_S3_SECRET_KEY`, `TABLES_PUBLIC_KEY` | Tabellen-Publisher für mehrere PoPs ([10a](#10a-mehrere-decide-pops-tabellen-publisher)) |
| `CLICKHOUSE_MEMORY_LIMIT`, `REDPANDA_MEMORY`, `REDIS_MAXMEMORY` | Speicher-Limits (`3g` / `1G` / `256mb`) |
| `DECIDE_LOG_LEVEL` | `debug` für Request-Logs von Decide |
| `FENCEPOST_CLICKHOUSE_URL_US`, `CLICKHOUSE_URL_US`, `KAFKA_TOPIC_US`, `REPUTATION_REDIS_URL_US` | zweite Datenregion (Abschnitt 10) |

Fest in der Compose-Datei (nicht in der UI): `FENCEPOST_ENVIRONMENT=production`,
`FENCEPOST_AUTO_CREATE_DB=0` (nur Alembic ändert das Schema),
`FENCEPOST_SEED_DEMO=0` (kein Demo-Org, kein `fp_test_dev`),
`FENCEPOST_TRUSTED_PROXY_HOPS=1`
(Coolifys Proxy ist der eine vertrauenswürdige Hop für `X-Forwarded-For`,
sonst teilen sich alle Nutzer das Rate-Limit-Konto der Proxy-IP),
`FENCEPOST_ENABLE_SCHEDULER=1` (Tages-/Stundenjobs: Trial-Ablauf, Spend-Caps,
Alerts, Digest), `FEATURE_LOGGING=0`.

Secrets gehören außerdem in den Passwort-Manager (Business-Continuity-Liste in
`docs/security/business-continuity.md`): wer `FENCEPOST_SECRET_KEY` verliert,
loggt alle aus; wer `FENCEPOST_JWT_SECRET` verliert, invalidiert alle Lizenzen
(SDKs holen nach spätestens 24 h eine neue).

## 5a. Admin-Panel

`https://admin.<domain>/admin` ist das Admin-Panel des Betreibers: Nutzer und
Organisationen (sperren, Tarif setzen, Testphase verlängern, Sitzungen beenden,
löschen), Live-Kennzahlen (Registrierungen, Aktivierungstrichter, MRR/ARR,
Testphasen, Nutzung, Pay-per-Crawl, Systemzustand), die Rechtstexte
(Impressum, Nutzungsbedingungen, Datenschutz in DE/EN, versioniert) samt
Firmenprofil und die Rundmails bei wesentlichen Änderungen.

1. Domain `https://admin.<domain>:8080` beim `dashboard`-Service ergänzen
   (Abschnitt 4) und den DNS-Eintrag anlegen.
2. `FENCEPOST_ADMIN_URL=https://admin.<domain>` und `FENCEPOST_ADMIN_EMAILS=<deine
   Adresse>` setzen, **Redeploy** (die URL wird ins Dashboard-Image gebacken).
3. Mit dieser Adresse auf `https://app.<domain>` anmelden und unter
   *Einstellungen* die Zwei-Faktor-Authentifizierung (TOTP) einrichten — ohne
   sie zeigt das Panel nur den Hinweis „Zuerst Zwei-Faktor einrichten“.
4. `https://admin.<domain>/admin` öffnen, Anmeldelink anfordern, Code aus der
   Authenticator-App eingeben. Der Admin-Zugang gilt 8 Stunden ab der letzten
   TOTP-Prüfung (`FENCEPOST_ADMIN_SESSION_MAX_AGE`, Sekunden), danach fragt das
   Panel erneut nach einem Code.

Jede Änderung im Panel landet mit Vorher/Nachher im Admin-Audit-Log. Rundmails
gehen über denselben Emailer wie die Anmeldelinks (Resend, wenn
`FENCEPOST_RESEND_API_KEY` gesetzt ist), gedrosselt auf
`FENCEPOST_BROADCAST_PER_SECOND` (Default 2) und nach einem Neustart
automatisch fortgesetzt. Das Panel zeigt den Zustand von Decide über
`FENCEPOST_DECIDE_URL` (in der Compose-Datei `http://decide:8080`).

## 6. Erstes Deployment

**Deploy** klicken. Der erste Build dauert mehrere Minuten (Go, uv/Python,
pnpm; alle fünf Images werden auf dem Server gebaut). Was in den Logs auftauchen
muss:

| Container | Zeile |
| --- | --- |
| `clickhouse` | `clickhouse-init: applying /schema/001_events.sql into fencepost` … `clickhouse-init: done` |
| `control` | `[control] applying alembic migrations` → `INFO [alembic.runtime.migration] Running upgrade …` → `[control] seeding the bot catalog` → `Seeded 39 bot families; demo: {'skipped': True, 'reason': 'demo seed off'}` → `Uvicorn running on http://0.0.0.0:8000` |
| `decide` | `{"msg":"decide listening","addr":":8080","control_url":true,"redis":true,"clickhouse":true}` und `data regions with an event sink … ["eu"]` |
| `scorer` | alle 30 s eine Zeile `consumed= inserted= …` |

**Migrationen laufen automatisch:** der Einstiegspunkt des Control-Images
(`apps/control/docker-entrypoint.sh`) führt bei jedem Start `alembic upgrade
head` aus, dann den idempotenten Katalog-Seed, dann uvicorn. Schlägt eine
Migration fehl, bleibt der Container stehen (Healthcheck rot) — besser als eine
halb migrierte Datenbank. Der Seed legt in `production` **nur den Bot-Katalog**
an (aus dem eingebackenen `packages/bots/bots.json`), kein Demo-Org, keine
Demo-Site, keinen Demo-Key; das Demo-Material gibt es nur in `dev`/`test` oder
ausdrücklich mit `FENCEPOST_SEED_DEMO=1`.

Alle Container müssen in Coolify „healthy“ werden (Postgres, Redis, ClickHouse,
Redpanda, Scorer, Control über ihre Compose-Healthchecks; Decide und Dashboard
über die `HEALTHCHECK` im Image). Decide wartet auf Control, Control auf
Postgres/Redis/ClickHouse — ein roter Decide heißt meist „Control ist noch
nicht hoch“.

Schnelltest von außen:

```sh
curl -s https://control.<domain>/healthz     # {"ok":true,"service":"fencepost-control"}
curl -s https://api.<domain>/healthz         # {"ok":true}
curl -s https://app.<domain>/healthz         # {"ok":true,"service":"fencepost-dashboard"}
curl -s https://<domain>/healthz             # derselbe Container
curl -sI https://www.<domain>/pricing | grep -i location   # https://<domain>/pricing
curl -s https://control.<domain>/auth/config # {"open_dashboard":false,"github":false,"environment":"production","dev_links":false}
curl -sI https://app.<domain>/ | grep -i -E 'strict-transport|x-frame|content-security'
```

## 7. Erste Schritte nach dem Start

### Den ersten Account anlegen

Es gibt keinen vorangelegten Nutzer. Ein Account entsteht durch Sign-up mit
Magic-Link; **Passwörter gibt es nicht**. Zwei Wege:

**Weg A — Resend (der normale Produktionsweg).** `FENCEPOST_RESEND_API_KEY` und
`FENCEPOST_EMAIL_FROM` (verifizierte Domain bei Resend) setzen, redeployen, und
mit einer Testmail prüfen:

```sh
docker exec -it $(docker ps -q -f name=control) fencepost-control emails send-test du@example.com
```

(Exit-Code 0 = Resend hat angenommen, 1 = abgelehnt mit Grund, 3 = kein Key.)
Dann `https://app.<domain>/signup` ausfüllen (Schritt 1: E-Mail, Name,
AGB/Datenschutz). Der Link kommt per Mail, gilt 15 Minuten und genau einmal;
das Öffnen legt den Nutzer an und führt zu Schritt 2 (Firma, Website, Land,
optional UID, Rolle, Größe), der die Organisation (14 Tage Growth-Trial) und
die Owner-Rolle anlegt; danach das Onboarding. Steht die eigene Adresse in
`FENCEPOST_ADMIN_EMAILS`, bekommt der Account Betreiber-Rechte.

**Weg B — ohne Resend: der Link steht im Log.** Ohne Resend-Key benutzt die
Control-Plane den *Console-Emailer*: er versendet nichts. In `production`
schreibt er standardmäßig nur Empfänger und Betreff ins Log, nie den Inhalt —
ein Anmeldelink im Log wäre für jeden mit Log-Zugriff ein Generalschlüssel.
Für den allerersten Account setzen Sie deshalb vorübergehend
`FENCEPOST_CONSOLE_EMAILER_UNSAFE=1` (Coolify → Environment Variables,
neu deployen); dann steht die ganze Mail im Log. Den `dev_link` in der
API-Antwort (und den „Link öffnen“-Button im Dashboard) gibt es weiterhin
ausschließlich in `dev`/`test`. Also:

1. `https://app.<domain>/signup` ausfüllen und absenden (das Dashboard meldet
   „Mail verschickt“).
2. Coolify → Ressource → `control` → *Logs* (oder auf dem Server
   `docker logs $(docker ps -q -f name=control) 2>&1 | grep -A8 'EMAIL (console'`).
   Dort steht:

   ```
   INFO:fencepost.email:EMAIL (console, not sent) to=du@example.com subject='Sign in to Fencepost'
   ...
   https://app.<domain>/login/verify?token=eyJ...
   ```

3. Den Link im Browser öffnen und mit „Weiter als …“ bestätigen (ein Link, den
   dieser Browser nicht selbst angefordert hat, fragt immer nach). Fertig —
   Session-Cookie gesetzt, Onboarding startet.
4. `FENCEPOST_CONSOLE_EMAILER_UNSAFE` wieder entfernen und neu deployen.

Sicherheitshinweis zu Weg B: Solange `FENCEPOST_CONSOLE_EMAILER_UNSAFE=1`
gesetzt ist, kann sich jeder mit Zugriff auf die Container-Logs als jede Adresse
anmelden. Für den allerersten Account ist das in Ordnung; bevor
Teammitglieder eingeladen oder Kunden zugelassen werden, Resend konfigurieren.
Rate-Limits greifen trotzdem (5 Links pro Adresse / 15 min, 30 Login-Schritte
pro IP / 10 min).

### Danach im Dashboard

Das Onboarding (`/onboarding`) führt durch Site (aus Schritt 2 vorausgefüllt)
→ Key → Install-Snippet → „erstes Event empfangen“ → Tarif. Unter *Settings*
außerdem: Profil und Firma bearbeiten, Zwei-Faktor-Authentifizierung
einrichten (QR-Code, Wiederherstellungscodes), Team einladen, ein
Management-Token für Skripte erzeugen.

## 8. Erste Site, erster Key, SDK anbinden

Über das Dashboard-Onboarding, oder skriptbar über die Management-API. Dafür
zuerst in *Settings → Tokens* ein Management-Token erzeugen (`fpm_…`, wird nur
einmal gezeigt) und dann:

```sh
export CONTROL=https://control.<domain>
export MGMT=fpm_...                      # Management-Token

# Organisation finden
curl -s -H "Authorization: Bearer $MGMT" $CONTROL/api/v1/orgs
# → [{"id":"org_…","name":"…","plan":"growth",…}]
export ORG=org_...

# Site anlegen (startet 7 Tage im Monitor-Modus; data_region: "eu" ist Default)
curl -s -H "Authorization: Bearer $MGMT" -H 'Content-Type: application/json' \
  -d '{"name":"Mein Blog","domains":["blog.example.com"]}' \
  $CONTROL/api/v1/orgs/$ORG/sites
# → {"id":"site_…", …}
export SITE=site_...

# Live-Key (Secret wird genau einmal gezeigt, danach nur noch der Prefix)
curl -s -H "Authorization: Bearer $MGMT" -H 'Content-Type: application/json' \
  -d '{"type":"live"}' $CONTROL/api/v1/sites/$SITE/keys
# → {"id":"key_…","prefix":"fp_live_xxxx","secret":"fp_live_…", …}
export KEY=fp_live_...

# Erste Policy kompilieren. Bis eine Site eine kompilierte Policy hat,
# antwortet /internal/v1/policies/{site} mit 404 und Decide nimmt seine
# eingebaute Default-Policy (monitor als Default, /blog/* enforce mit
# ai_training=block). Das Dashboard (Policies → Compile) oder:
curl -s -H "Authorization: Bearer $MGMT" -H 'Content-Type: application/json' \
  -d '{"default_mode":"monitor","default_actions":{"ai_training":"block","ai_search":"limit"},"routes":[]}' \
  $CONTROL/api/v1/sites/$SITE/policy/compile
# → {"id":"pol_…","version":1,…}; Decide übernimmt sie beim nächsten 60-s-Refresh
```

SDK anbinden — Beispiel Next.js (`middleware.ts`), Details in
`packages/sdk-node/README.md`:

```ts
import fencepost from "@fencepost/next";

export default fencepost({
  key: process.env.FENCEPOST_KEY,       // der fp_live_… Key
  mode: "monitor",
  routes: ["/blog/:path*"],
  onError: "allow",
});
export const config = { matcher: ["/((?!_next|static).*)"] };
```

Dazu in der Kunden-App `FENCEPOST_KEY=fp_live_…` und — falls `<domain>` nicht
`fencepost.dev` ist — `FENCEPOST_API_URL=https://api.<domain>` (Python-SDK:
`api_url="https://api.<domain>"`). Die SDKs holen sich über
`GET /v1/license` ein 24-h-JWT und die Bot-Tabellen, scoren im Fast-Path lokal
und fragen Decide nur für unklare Requests (25 ms Timeout, fail-open).

## 9. Verifizieren mit curl

```sh
export API=https://api.<domain>

# 1. Lizenz: Secret-Key → JWT (+ Version der Bot-Tabellen)
JWT=$(curl -s -H "Authorization: Bearer $KEY" $API/v1/license | python3 -c 'import sys,json;print(json.load(sys.stdin)["jwt"])')
echo "${JWT:0:20}..."

# 2. Entscheidung: ein GPTBot von einer OpenAI-IP → verified, Policy-Verdict
curl -s -H "Authorization: Bearer $JWT" -H 'Content-Type: application/json' $API/v1/decide -d '{
  "site":"'$SITE'","rid":"r1","ip":"20.171.206.9","method":"GET","path":"/blog/x",
  "ua":"GPTBot/1.2","hdr":[["accept","*/*"]],"ja4":"","tok":null}'
# mit der Policy aus Abschnitt 8 (alles monitor):
# → {"verdict":"block","score":90,"family":"openai:gptbot","verified":true,"ttl":60,
#    "reason":"policy:default:ai_training","status":200,"mode":"monitor"}
# ohne kompilierte Policy (Decide-Default, /blog/* enforce):
# → {"verdict":"block","score":90,"family":"openai:gptbot","verified":true,"ttl":60,
#    "reason":"policy:route:/blog/*:ai_training","status":403,"mode":"enforce"}

# 3. Events: ein Batch im SDK-Format (ts in Epoch-Millisekunden) → 202
curl -s -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $JWT" -H 'Content-Type: application/json' \
  $API/v1/events -d '{"events":[{"rid":"r1","ts":'$(date +%s000)',"path":"/blog/x","method":"GET",
  "ip":"20.171.206.9","ua":"GPTBot/1.2","family":"openai:gptbot","score":40,"verdict":"allow",
  "mode":"monitor","source":"decide","sample_rate":1}]}'
```

`/v1/events` antwortet 202, sobald der Batch angenommen ist — ein Format-
fehler in einer Zeile fällt erst beim ClickHouse-Insert auf (Scorer-Log bzw.
`system.asynchronous_insert_log`), nicht in der HTTP-Antwort.

Nach ein paar Sekunden (Redpanda → Scorer → ClickHouse) auf dem Server:

```sh
docker exec $(docker ps -q -f name=clickhouse) clickhouse-client \
  --user fencepost --password "$CLICKHOUSE_PASSWORD" \
  -q "SELECT verdict, family, count() FROM fencepost.events GROUP BY 1,2"
```

Derselbe Request über die Control-Plane, so wie das Dashboard ihn liest
(`"monitor": true`, Route, Familie; eine Antwort mit `"demo": true` hieße, für
die Region gibt es keinen Store):

```sh
curl -s -H "Authorization: Bearer $MGMT" "$CONTROL/api/v1/traffic?range=1h&site=$SITE"
# → {"rows":[{"id":"r1","ts":"…","family":"GPTBot","route":"/blog/x","action":"allow","monitor":true,…}],…}
```

Im Dashboard erscheint er unter *Traffic*. Die Status-Seite
`https://<domain>/status` pollt `/healthz` von Decide und Control aus dem
Browser.

## 10. Datenregion

Jede Site hat eine Datenregion (`eu` Default, `us` opt-in; Org-Default unter
*Settings*). Events, Crawl-Ledger und Reputation einer Site landen **nur** im
Store ihrer Region; eine Region ohne Store verwirft die Zeilen (Decide loggt
`events: no sink configured for data region, rows dropped`). Diese Installation
hat zunächst nur `eu`; `us`-Sites bekämen keine Analytics.

Zweite Region (nur sinnvoll, wenn der zweite Store wirklich in den USA steht —
auf demselben Hetzner-Server ist es nur eine logische Trennung): in der
Compose-Datei zwei Services nach dem Muster des Sim-Labs ergänzen
(`clickhouse-us` wie `clickhouse` mit eigenem Volume, `scorer-us` wie `scorer`
mit `REGION=us`, `CLICKHOUSE_URL=http://fp_ingest:${CLICKHOUSE_INGEST_PASSWORD:?}@clickhouse-us:8123`,
`REDIS_URL=redis://:${REDIS_PASSWORD:?}@redis:6379/1`; `clickhouse-us` bekommt
dieselben `CLICKHOUSE_*_PASSWORD`-Variablen) und die Variablen setzen:
`FENCEPOST_CLICKHOUSE_URL_US=http://fp:<CLICKHOUSE_FP_PASSWORD>@clickhouse-us:8123`,
`CLICKHOUSE_URL_US=http://fp_ingest:<CLICKHOUSE_INGEST_PASSWORD>@clickhouse-us:8123`,
`KAFKA_TOPIC_US=fencepost.events.us`,
`REPUTATION_REDIS_URL_US=redis://:<REDIS_PASSWORD>@redis:6379/1`. Details: `services/decide/README.md`
„Data residency“, `sim/README.md` „Data regions“.

## 10a. Mehrere Decide-PoPs: Tabellen-Publisher

Mit **einem** Decide neben der Control-Plane brauchst du das nicht: Decide liest
die ins Image gebackene `bots.json` und holt Policies pro Site alle 60 s bei der
Control-Plane. Sobald Decide an mehreren Orten läuft (weitere Coolify-Server,
Fly.io), verteilt die Control-Plane **versionierte, signierte Bundles** (Bot-
Tabellen + die Policies aller Sites) über S3-kompatiblen Object Storage
(Hetzner Object Storage, R2, AWS S3, MinIO) und meldet jedes neue Bundle per
Redis Pub/Sub. Jeder Decide prüft Ed25519-Signatur, SHA-256 jeder Datei und
dass die Sequenznummer nur steigt, tauscht dann Tabellen und Policies aus und
behält bei jedem Fehler das letzte gute Bundle. Verpasst er eine Meldung,
holt er das Bundle beim nächsten Poll (60 s).

1. **Bucket anlegen** (z. B. Hetzner Object Storage `fsn1`, Name
   `fencepost-tables`, privat) und zwei Zugangsschlüssel: einen mit Schreib-
   rechten für die Control-Plane, einen nur lesenden für die PoPs.
2. **Signierschlüssel erzeugen** (lokal oder im Control-Container):

   ```sh
   docker compose exec control fencepost-control tables keygen
   # FENCEPOST_TABLES_SIGNING_KEY=…   → nur Control (Secret, Passwort-Manager)
   # TABLES_PUBLIC_KEY=…              → jeder Decide (öffentlich)
   ```
3. **Variablen in Coolify** (die Compose-Datei reicht sie an beide Services):

   | Variable | Wert |
   | --- | --- |
   | `FENCEPOST_TABLES_S3_ENDPOINT` | `https://fsn1.your-objectstorage.com` |
   | `FENCEPOST_TABLES_S3_BUCKET` | `fencepost-tables` (leer = Publisher aus) |
   | `FENCEPOST_TABLES_S3_REGION` | Default `us-east-1`; bei Hetzner z. B. `fsn1` |
   | `FENCEPOST_TABLES_S3_ACCESS_KEY`, `FENCEPOST_TABLES_S3_SECRET_KEY` | Schlüssel **mit** Schreibrecht (nur Control) |
   | `FENCEPOST_TABLES_SIGNING_KEY` | aus Schritt 2 (nur Control) |
   | `TABLES_S3_ACCESS_KEY`, `TABLES_S3_SECRET_KEY` | **nur lesender** Schlüssel (Decide) |
   | `TABLES_PUBLIC_KEY` | aus Schritt 2 (Decide) |

   Ein Decide außerhalb dieser Compose-Datei bekommt dieselben `TABLES_*`-
   Variablen (ohne `FENCEPOST_`-Präfix: `TABLES_S3_ENDPOINT`, `TABLES_S3_BUCKET`,
   `TABLES_S3_REGION`, …) und für die Meldungen `TABLES_REDIS_URL` auf die
   Redis-Instanz der Control-Plane (über ein privates Netz/WireGuard, nie offen
   ins Internet); ohne erreichbares Redis pollt er nur. Alle Variablen und
   Defaults: `services/decide/README.md` → „Table publisher (multiple PoPs)“.
4. **Deployen und prüfen:**

   ```sh
   docker compose exec control fencepost-control tables publish   # erstes Bundle
   docker compose exec control fencepost-control tables status    # Manifest + Signatur
   docker compose logs decide | grep "published bundle applied"
   ```

Danach veröffentlicht die Control-Plane von selbst: wenige Sekunden nach jeder
kompilierten Policy, Plan-Änderung oder gelöschten Site und alle 5 Minuten
(`FENCEPOST_TABLES_PUBLISH_INTERVAL`, nimmt eine aktualisierte `bots.json` mit;
unveränderte Inhalte werden nicht neu geschrieben). Ein Decide mit gesetztem
`TABLES_S3_BUCKET`, aber ohne `TABLES_PUBLIC_KEY` **startet in `production`
nicht**. Ist der Bucket beim Start nicht erreichbar, nimmt Decide das zuletzt
geprüfte Bundle aus `TABLES_CACHE_DIR`, sonst die eingebackene `bots.json`.

## 11. Leichtere Variante ohne Redpanda und Scorer

Decide kann Events direkt in ClickHouse schreiben. Dafür `EVENTS_SINK=clickhouse`
setzen und in der Compose-Datei die Services `redpanda` und `scorer` sowie den
Eintrag `redpanda:` unter `depends_on` von `decide` löschen (das Volume
`rp-data` kann weg). Spart etwa 1,5 GB RAM.

Was wegfällt:

- **Shared Reputation (Scoring-Layer 5).** Der Scorer baut aus allen Events die
  `fp:rep:*`-Schlüssel (pro /24-/48-Präfix, ASN und JA4; 2 h Halbwertszeit).
  Ohne ihn fehlt Decide dieses Signal: ein Präfix, das auf Site A auffällt,
  erhöht den Score auf Site B nicht mehr.
- **Pufferung.** Redpanda entkoppelt Decide von ClickHouse: ist ClickHouse
  kurz weg, bleiben Events im Topic. Beim Direktpfad hält Decide nur einen
  begrenzten Speicherpuffer und verwirft bei längeren Ausfällen (gezählt).
- Die Scorer-Metriken (`fencepost_scorer_*`).

Die Verdicts selbst, Policies, Dashboard-Statistiken und Alerts funktionieren
unverändert. Der Wechsel ist jederzeit in beide Richtungen möglich
(`EVENTS_SINK=both` spiegelt während einer Migration).

## 12. Backups und Wiederherstellung

Stand heute gibt es kein Backup, das Fencepost selbst anlegt
(`docs/security/business-continuity.md`). Drei Ebenen, von grob nach fein:

**1. Hetzner Backups/Snapshots des ganzen Servers** (Cloud Console → Server →
Backups, täglich, 7 Stände, +20 % Serverpreis). Fängt alles, auch Coolify
selbst. Restore = Server aus Snapshot neu erstellen; Zeitpunkt beliebig
innerhalb der 7 Tage, Konsistenz der Datenbanken auf Crash-Niveau (Postgres
und ClickHouse verkraften das).

**2. Postgres-Dump täglich** (Nutzer, Orgs, Sites, Keys, Policies, Audit-Log —
das, was nicht reproduzierbar ist). Auf dem Server als root, z. B. in
`/etc/cron.daily/fencepost-pg`:

```sh
#!/bin/sh
set -e
PG=$(docker ps -q -f name=postgres -f label=com.docker.compose.project)   # der Fencepost-Postgres
OUT=/var/backups/fencepost; mkdir -p "$OUT"
docker exec "$PG" pg_dump -U fencepost -Fc fencepost > "$OUT/fencepost-$(date +%F).dump"
find "$OUT" -name 'fencepost-*.dump' -mtime +30 -delete
# zweiter Ort: Hetzner Storage Box (rclone/rsync über SSH) oder S3-kompatibles Bucket
rclone copy "$OUT" storagebox:fencepost/pg --max-age 2d
```

Restore (in einen leeren Postgres; Control vorher stoppen):

```sh
docker exec -i "$PG" pg_restore -U fencepost -d fencepost --clean --if-exists < fencepost-2026-10-19.dump
```

Danach Control neu starten; `alembic upgrade head` läuft beim Start und ist
auf dem gleichen Stand ein No-op.

**3. ClickHouse** (30 Tage gesampelte Events, Crawl-Ledger, Features). Das
Image bringt eine Backup-Disk mit (`infra/clickhouse/backups.xml`), also reicht
ein SQL-Befehl — wöchentlich genügt, Events sind Best-Effort-Daten:

```sh
CH=$(docker ps -q -f name=clickhouse)
docker exec "$CH" clickhouse-client --user fencepost --password "$CLICKHOUSE_PASSWORD" \
  -q "BACKUP DATABASE fencepost TO Disk('backups', 'fencepost-$(date +%F).zip')"
# Archiv liegt im Volume unter /var/lib/clickhouse/backups/; wegkopieren:
docker cp "$CH":/var/lib/clickhouse/backups/fencepost-$(date +%F).zip /var/backups/fencepost/
```

Restore (Datenbank vorher leeren oder in eine neue Instanz):

```sh
docker cp fencepost-2026-10-19.zip "$CH":/var/lib/clickhouse/backups/
docker exec "$CH" clickhouse-client --user fencepost --password "$CLICKHOUSE_PASSWORD" \
  -q "RESTORE DATABASE fencepost FROM Disk('backups', 'fencepost-2026-10-19.zip') SETTINGS allow_non_empty_tables=true"
```

**Volumes direkt** (Alternative zu 2+3, z. B. vor einem riskanten Update):
Stack stoppen, die Volumes `pg-data`, `ch-data` (Coolify stellt der Volume-
Name die Ressourcen-UUID voran, `docker volume ls`) mit
`docker run --rm -v <volume>:/v -v /var/backups:/b alpine tar czf /b/<volume>.tgz -C /v .`
sichern, Stack starten. Redpanda (`rp-data`) und Redis brauchen kein Backup.

**Restore-Test**: einmal pro Quartal den Postgres-Dump in einen Wegwerf-
Container (`docker run --rm -e POSTGRES_PASSWORD=x postgres:16-alpine`) spielen
und `SELECT count(*) FROM sites` prüfen; das Datum ins Business-Continuity-
Dokument.

## 13. Updates und Rollback

- **Deploy:** Push auf `main` → Coolify baut und startet neu (bei GitHub-App-
  Webhook automatisch, sonst *Deploy* klicken). `docker compose up -d` ersetzt
  nur Container, deren Image oder Konfiguration sich geändert hat. Der
  Wechsel dauert Sekunden; währenddessen antworten Control und Decide kurz
  nicht — die SDKs laufen mit gecachter Lizenz weiter und sind fail-open,
  Kundenseiten merken nichts.
- **Migrationen** laufen beim Start des neuen Control-Containers (Abschnitt 6).
  Bei einer Migration, die lange läuft, bleibt der alte Container bis zum
  Healthcheck-Erfolg des neuen nicht stehen (Compose, kein Blue/Green) — für
  große Tabellen also ein Wartungsfenster einplanen.
- **Rollback:** Coolify → Ressource → *Deployments* → älteres Deployment →
  *Redeploy* (baut den damaligen Commit), oder `git revert` + Push. Das
  Schema bleibt auf dem neueren Stand; nur wenn die alte Version damit nicht
  umgehen kann, von Hand zurück:
  `docker exec $(docker ps -q -f name=control) python -m alembic downgrade -1`
  (vorher den Postgres-Dump aus Abschnitt 12 ziehen; nicht jede Migration ist
  verlustfrei rückwärts).
- **Update auf den Stand mit getrennten Datenbank-Usern** (Oktober 2026):
  vor dem Redeploy `CLICKHOUSE_FP_PASSWORD`, `CLICKHOUSE_INGEST_PASSWORD` und
  `REDIS_PASSWORD` setzen (Abschnitt 5) und die Dashboard-Domains auf `:8080`
  umstellen (Abschnitt 4). Das Init-Skript setzt die Passwörter und Rechte von
  `fp` und `fp_ingest` bei jedem Start neu; der Admin `fencepost` bleibt, wie
  er ist.
- **Dashboard-Image** muss neu gebaut werden, wenn sich eine der drei
  öffentlichen URLs ändert (sie sind eingebacken) — ein Redeploy reicht.
- **Bot-Katalog** (`packages/bots/bots.json`, täglicher Updater): ein neuer
  Stand wird mit dem nächsten Deploy in die Images von Control und Decide
  gebacken; Decide lädt die Tabellen beim Start, Control ergänzt neue
  Familien beim Seed.

## 14. Monitoring

- **Healthchecks:** `https://control.<domain>/healthz`, `https://api.<domain>/healthz`,
  `https://app.<domain>/healthz`. Von außen mit einem Uptime-Dienst (z. B.
  UptimeRobot, Better Stack) alle 1–5 min abfragen; die Status-Seite
  `https://<domain>/status` zeigt dasselbe für Kunden.
- **Coolify-Benachrichtigungen:** *Settings → Notifications* (E-Mail,
  Telegram, Discord, Slack) für fehlgeschlagene Deployments und
  unhealthy Container einschalten.
- **Metriken:** `GET https://control.<domain>/metrics` (Prometheus-Format;
  mit `FENCEPOST_METRICS_TOKEN` als `Authorization: Bearer …`): Entscheidungen
  und Blocks pro Site, Sites, Events der letzten Stunde, Uptime. Der Scorer
  exponiert `:9100/metrics` nur intern — ein Prometheus im selben Stack kann
  `scorer:9100` und `control:8000` scrapen. Grafana Cloud/Prometheus sind
  nicht Teil dieses Stacks.
- **Logs:** Coolify zeigt sie pro Container; auf dem Host liegen sie als
  `json-file` mit Rotation (3 × 10 MB pro Container, `x-logging` in der
  Compose-Datei). Decide loggt JSON (`LOG_LEVEL=debug` für jeden Request).
- **Tracing (optional):** einen `jaeger`-Service wie im Sim-Lab ergänzen
  (`jaegertracing/all-in-one:1.60`, `COLLECTOR_OTLP_ENABLED=true`, UI-Port
  16686 **nicht** veröffentlichen, sondern per SSH-Tunnel ansehen) und
  `FENCEPOST_OTEL_ENDPOINT=http://jaeger:4318` sowie
  `OTEL_EXPORTER_OTLP_ENDPOINT=http://jaeger:4318` setzen. Das Control-Image
  enthält das `otel`-Extra; Decide sampelt standardmäßig 1 % der Requests
  (`OTEL_TRACES_SAMPLER_ARG`).
- **Speicher im Blick behalten:** `docker stats` auf dem Server; ClickHouse
  und Redpanda sind die beiden großen Posten.

## 15. Vorgebaute Images aus GHCR

Statt auf dem Server zu bauen, baut [`.github/workflows/images.yml`](../../.github/workflows/images.yml)
bei jedem Git-Tag `v*` fünf Images und pusht sie nach
`ghcr.io/<github-owner>/fencepost-{control,decide,scorer,clickhouse,dashboard}:<tag>`
(und `:latest`). Vorher in GitHub unter *Settings → Secrets and variables →
Actions → Variables* `PUBLIC_CONTROL_URL=https://control.<domain>` und
`PUBLIC_DECIDE_URL=https://api.<domain>` anlegen — das Dashboard-Image ist eine
statische SPA mit eingebackenen URLs und damit deployment-spezifisch.

Verwenden: in der Compose-Datei bei jedem Service den `build:`-Block durch die
`image:`-Zeile aus dem Kommentar darüber ersetzen und in Coolify die Variablen
`GHCR_OWNER` (GitHub-Owner, klein geschrieben) und `IMAGE_TAG` (z. B. `v1.0.0`)
setzen. Sind die Packages privat, in Coolify unter *Servers → Docker Registries*
die GHCR-Anmeldung (GitHub-PAT mit `read:packages`) hinterlegen. Vorteil: Deploys
dauern Sekunden statt Minuten und der Server braucht keinen Build-RAM; der
Build-Pfad aus dem Repo bleibt daneben jederzeit nutzbar.

## 16. Häufige Fehler

Die allgemeine Fehlertabelle (welcher Hop ist kaputt: Lizenz-Codes 401/402/503,
`"reason":"error:…"`, `"demo": true`, Uhren, Cookies über Subdomains) steht auf
`https://<domain>/docs/connectivity`. Hier nur, was an Coolify und dieser
Compose-Datei hängt:

| Symptom | Ursache / Lösung |
| --- | --- |
| Browser-Konsole: *CORS … No 'Access-Control-Allow-Origin'*; Dashboard zeigt die eingebauten Demo-Daten | `FENCEPOST_APP_URL` / `FENCEPOST_SITE_URL` passen nicht exakt zum Origin der Seite: `http` vs. `https`, anderer Host, oder das Dashboard-Image wurde mit einer falschen `PUBLIC_CONTROL_URL` gebaut (dann Redeploy). `curl -s https://control.<domain>/auth/config` muss von jedem Origin aus gehen; `curl -sI -H 'Origin: https://app.<domain>' https://control.<domain>/auth/config` muss `access-control-allow-origin` zurückgeben |
| Login „klappt“, aber jede Seite wirft zurück auf `/login`; kein Cookie im Browser | Die Cookies heißen `__Host-…` und sind `Secure`: Browser speichern sie nur über https. Die Domain in Coolify mit `https://` eingetragen? Zertifikat gültig (`curl -vI https://control.<domain>`)? App und Control auf **derselben** registrierbaren Domain (`SameSite=Lax`)? |
| Seite springt zwischen `<domain>` und `app.<domain>` hin und her oder bleibt auf dem falschen Host | `FENCEPOST_SITE_URL` / `FENCEPOST_APP_URL` stimmen nicht mit den Domains des `dashboard`-Service überein, oder das Image ist älter als die Variablen (Build-Args: Redeploy). `curl -s https://app.<domain>/_app/env.js` zeigt die eingebackenen Werte |
| `403 {"code":"csrf"}` bei POST/PUT/DELETE aus dem Dashboard | Der `Origin`-Header ist nicht in `FENCEPOST_CORS_ORIGINS` + `FENCEPOST_DASHBOARD_URL` + `FENCEPOST_SITE_URL` + `FENCEPOST_BASE_URL` — gleiche Ursache wie CORS. Oder die Uhr des Servers geht so falsch, dass die Session als abgelaufen gilt |
| Magic-Link „abgelaufen“ sofort nach dem Anfordern; `/v1/license` liefert ein JWT, das das SDK sofort als `invalid` meldet; Stripe-Webhooks `400 signature` | Clock Skew. `timedatectl` auf dem Server: `System clock synchronized: yes` muss da stehen; sonst `systemctl restart systemd-timesyncd` |
| `429 Too many requests` für alle Nutzer gleichzeitig | `FENCEPOST_TRUSTED_PROXY_HOPS` steht nicht auf `1` (dann zählen alle als die Proxy-IP) — in der Compose-Datei gesetzt; bei einem zweiten Proxy davor (Cloudflare) auf `2` |
| `control` startet nicht: `refusing to start in environment 'production' with the shipped dev value for: FENCEPOST_SECRET_KEY` (Decide: `refusing to start with the shipped dev secrets`) | Secret leer oder Dev-Default. Variable in Coolify füllen, Redeploy |
| `control` stoppt mit `alembic … DuplicateTable` oder `Can't locate revision` | Tabellen wurden außerhalb von Alembic angelegt (z. B. `FENCEPOST_AUTO_CREATE_DB=1` irgendwann aktiv) bzw. die Datenbank stammt von einem neueren Stand. Dump prüfen, `alembic stamp`/Restore gemäß Abschnitt 12 |
| `decide` loggt `license: upstream_error` / `/v1/license` → 502 | Control nicht erreichbar oder `FENCEPOST_INTERNAL_TOKEN` ≠ `INTERNAL_TOKEN` (beide zeigen in der Compose-Datei auf dieselbe Variable — bei Handänderungen prüfen) |
| Events kommen nicht in ClickHouse an, Dashboard-Traffic bleibt leer | `scorer`-Log: `consumed=0` → Redpanda-Topic leer → Decide-Log `events: no sink configured for data region` (Site in Region ohne Store, Abschnitt 10) oder `EVENTS_SINK` steht auf `clickhouse`, aber `CLICKHOUSE_URL` ist falsch. `clickhouse-init` muss `service user fp_ingest … INSERT` gezeigt haben; Decide und Scorer verbinden mit `CLICKHOUSE_INGEST_PASSWORD`, Control mit `CLICKHOUSE_FP_PASSWORD` |
| `decide`/`scorer`/`control` loggen `NOAUTH Authentication required` oder `WRONGPASS` | `REDIS_PASSWORD` fehlt in einer `REDIS_URL` (eigene Ergänzungen, zweite Region) oder wurde geändert, ohne alle Container neu zu starten: Redeploy |
| `clickhouse` startet nicht, Log: `clickhouse-init: FP password may only contain …` | Ein Datenbank-Passwort mit Sonderzeichen: neu mit `openssl rand -hex 32` erzeugen |
| Dashboard-Domains antworten mit 502 Bad Gateway | Die Domains des `dashboard`-Service stehen noch auf `:80`; das Image lauscht auf `:8080` (Abschnitt 4) |
| ClickHouse wird immer wieder neu gestartet, `docker inspect … OOMKilled: true`; `dmesg` zeigt `Out of memory: Killed process … clickhouse` | Zu wenig RAM für das Limit: `CLICKHOUSE_MEMORY_LIMIT` senken (nie unter `2g`) oder Server vergrößern. Die Lab-Notizen (`sim/docker-compose.yml`, `sim/clickhouse/memory.xml`) beschreiben denselben Effekt. ClickHouse 24.8 rechnet `max_server_memory_usage_to_ram_ratio` (0,75) gegen das Container-Limit |
| Healthcheck von `clickhouse` bleibt rot, Log: `Authentication failed` | `CLICKHOUSE_PASSWORD` nach dem ersten Start geändert: der Admin-User wird vom Image nur beim ersten Start angelegt. Entweder den alten Wert zurück oder Volume `ch-data` neu (Daten weg) — `fp` und `fp_ingest` folgen dagegen bei jedem Start |
| `Bind for 0.0.0.0:8000 failed: port is already allocated` o. ä. | Jemand hat `ports:` in die Compose-Datei geschrieben: Coolify selbst belegt 8000/80/443 auf dem Host. Fencepost braucht keine Host-Ports — Domains pro Service (Abschnitt 4) reichen |
| Container heißen anders als erwartet, `docker ps -f name=control` findet nichts | Coolify hängt die Ressourcen-UUID an (`control-abc123…`); `docker ps` ohne Filter |
| `not a directory: unknown` beim Start | Ein Bind-Mount auf eine Datei, die es im Build-Verzeichnis nicht gibt. Die ausgelieferte Compose-Datei hat keine Bind-Mounts; bei eigenen Ergänzungen *Preserve repository during deployment* einschalten |
| Nach dem Deploy sind alle Nutzer ausgeloggt | `FENCEPOST_SECRET_KEY` wurde geändert (signiert die Session-Cookies; TOTP-Secrets sind damit ebenfalls unbrauchbar) |
| Dashboard zeigt „Demo“/Mock-Daten, obwohl Events da sind | `FENCEPOST_CLICKHOUSE_URL` falsch oder ClickHouse down: die Stats-Endpunkte liefern dann deterministische Demo-Daten statt 500 (`"demo": true` in der Antwort) |
| `/v1/decide` liefert `"mode":"enforce"` und 403 auf `/blog/*`, obwohl die Site im Monitor-Modus angelegt wurde | Die Site hat noch keine kompilierte Policy; Decide nimmt seine eingebaute Default-Policy. Erste Policy kompilieren (Abschnitt 8) |

## 17. Checkliste

- [ ] Server: Firewall (22/80/443, Coolify-UI nur eigene IP), `timedatectl` synchron
- [ ] DNS: `app.`, `admin.`, `control.`, `api.`, `decide.` → Server-IP; Zertifikate ausgestellt
- [ ] `FENCEPOST_ADMIN_URL` + `FENCEPOST_ADMIN_EMAILS` gesetzt, TOTP für den Admin eingerichtet, `https://admin.<domain>/admin` lädt
- [ ] Ressource: Build Pack Docker Compose, Base Directory `/deploy/coolify`, Compose Location `/docker-compose.yml`, *Connect to predefined network* aus
- [ ] Domains pro Service mit `https://` und Container-Port; `SERVICE_URL_*` gefüllt
- [ ] Acht Secrets mit `openssl rand -hex 32` (`POSTGRES_PASSWORD`, `CLICKHOUSE_PASSWORD`, `CLICKHOUSE_FP_PASSWORD`, `CLICKHOUSE_INGEST_PASSWORD`, `REDIS_PASSWORD`, `FENCEPOST_SECRET_KEY`, `FENCEPOST_INTERNAL_TOKEN`, `FENCEPOST_JWT_SECRET`), im Passwort-Manager gesichert
- [ ] Dashboard-Domains mit `:8080`
- [ ] `FENCEPOST_METRICS_TOKEN` gesetzt (Pflicht)
- [ ] Stripe-Keys + Webhook-Secret **oder** `FENCEPOST_BILLING_OFFLINE=1`; das Start-Log der Control-Plane nennt `billing: …`
- [ ] `FENCEPOST_CONSOLE_EMAILER_UNSAFE` nicht (mehr) gesetzt
- [ ] Erstes Deploy grün: alle Container healthy, `clickhouse-init: done`, Alembic-Upgrade gelaufen, `Seeded … demo: {'skipped': True …}`
- [ ] `/healthz` ×3 und `/auth/config` (`"environment":"production","dev_links":false`) von außen
- [ ] Erster Account (Resend oder Link aus dem Log), TOTP aktiviert
- [ ] Resend-Key + verifizierte Absenderdomain, bevor Dritte eingeladen werden
- [ ] Site + Live-Key angelegt, SDK zeigt im Dashboard das erste Event
- [ ] `/v1/license` → JWT, `/v1/decide` → Verdict, Zeile in `fencepost.events`
- [ ] Stripe live (Produkte, Portal, Webhook, Keys) — oder bewusst noch offline (`FENCEPOST_BILLING_OFFLINE=1`)
- [ ] Impressum-Variablen gesetzt; Legal-Texte der Website veröffentlicht
- [ ] Backups: Hetzner-Backups an, Postgres-Dump-Cron mit zweitem Speicherort, ClickHouse-Backup wöchentlich, Restore-Test terminiert
- [ ] Uptime-Monitor auf die drei `/healthz`, Coolify-Notifications an
- [ ] `docs/security/business-continuity.md` und `gap-analysis.md` auf den neuen Stand bringen (Backups, TLS, Secrets)
