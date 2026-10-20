import type { PageText } from './text';

export const trustDe: PageText = [
	{
		heading: 'So lesen Sie diese Seite',
		blocks: [
			'Die Sicherheitsdokumente folgen dem Aufbau der SOC-2-Kriterien (Sicherheit, Verfügbarkeit, Vertraulichkeit, Datenschutz), ohne eine Zertifizierung zu behaupten. Jede Aussage darin nennt entweder die Datei, die sie umsetzt, oder ist als Richtlinie (ein Prozess, nicht durch Code erzwungen) oder als Plan (noch nicht umgesetzt) gekennzeichnet.',
			'Die vollständigen Dokumente liegen im Fencepost-Repository unter `docs/security/` und `docs/legal/`. Das Repository ist privat: Sie sind **auf Anfrage erhältlich**.'
		]
	},
	{
		heading: 'Datensparsamkeit',
		blocks: [
			[
				'Nur Metadaten: Ihr Traffic läuft nie über Fencepost. Das SDK sendet IP, User-Agent, einige Header, den Pfad ohne Query und die Methode – keine Bodys, keine Cookies außer dem Fencepost-Token, keine Auth-Header.',
				'Bei der Annahme kürzt die Decision-API die IP auf ihr /24- bzw. /48-Präfix und ersetzt den User-Agent durch einen 64-Bit-Hash, bevor die Zeile in die Warteschlange kommt. Die Rohwerte erreichen den Analysespeicher nie.',
				'Jedes Event ist an die Website der Lizenz gebunden, die es gesendet hat, damit der Schlüssel einer Website nicht in die Auswertung einer anderen schreiben kann.',
				'Rohe Events verfallen nach 30 Tagen. Details unter [Datenschutz & Daten](/docs/privacy#retention).'
			]
		]
	},
	{
		heading: 'Zugriffskontrolle',
		blocks: [
			[
				'Rollen je Organisation: `owner`, `admin`, `member`, bei jeder Anfrage geprüft. Schlüssel, Mitglieder und Management-Tokens brauchen `admin`; das Löschen einer Website braucht `owner`.',
				'SDK-Schlüssel, Management-Tokens und Freigabe-Tokens für öffentliche Berichte werden nur als SHA-256-Hash gespeichert und einmal angezeigt.',
				'Beim Erneuern eines Schlüssels bleibt der alte für eine Übergangszeit gültig (standardmäßig 24 h), damit Deployments ohne Ausfall laufen; ein Widerruf wirkt sofort.',
				'Management-Tokens gelten für eine Organisation. Ein Audit-Log hält Änderungen an Schlüsseln, Tokens, Mitgliedern und Websites mit Urheber und Unterschied fest.',
				'Anmeldung per einmaligem E-Mail-Link (15 Minuten) oder GitHub-OAuth, mit optionalem TOTP als zweitem Faktor. Sitzungen werden auf dem Server gespeichert und enden beim Abmelden (auch für ein kopiertes Cookie); Cookies sind `HttpOnly`, `SameSite=Lax` und in Produktion `Secure`. Ändernde Anfragen brauchen ein CSRF-Token; Anmeldung und API sind ratenbegrenzt. Management-Tokens laufen ab (standardmäßig nach 90 Tagen). Noch kein SSO.',
				'Das Löschen einer Website entfernt ihre Datensätze und ihre Analysezeilen in ihrer eigenen Datenregion; Inhaber können ihre ganze Organisation löschen oder exportieren, und Benutzer können ihr Konto löschen.'
			]
		]
	},
	{
		heading: 'Verschlüsselung',
		blocks: [
			'Jedes SDK spricht standardmäßig mit `https://api.fencepost.dev`. TLS-Terminierung, Verschlüsselung des internen Traffics und Verschlüsselung ruhender Daten sind Produktionskonfiguration, die noch nicht im Repository liegt – und die Sicherheitsübersicht sagt das, statt es vorauszusetzen.'
		]
	},
	{
		heading: 'Fail-open-Verfügbarkeit',
		blocks: [
			'Ein Ausfall von Fencepost legt nie Ihre Website lahm. Jede Entscheidung hat eine Frist von 25 ms; bei Timeout, Fehler oder Lizenzproblem lässt das SDK die Anfrage zu. Das Melden läuft nebenher. Mit gecachten Tabellen filtert das SDK bekannte Bots bis zu 24 h weiter und wird dann zum Durchreicher. `FENCEPOST_MODE=off` nimmt es ganz aus dem Pfad.',
			'Live-Status: die [Statusseite](/status). Backups und Produktionsüberwachung stehen unten als offene Punkte.'
		]
	},
	{
		heading: 'Vorfälle und Schwachstellen',
		blocks: [
			[
				'Ein Prozess für Vorfälle mit Schweregraden, Rollen und einer Nachbetrachtung. Bei einer Verletzung des Schutzes personenbezogener Daten benachrichtigt Fencepost betroffene Kunden unverzüglich, damit jeder seine 72-Stunden-Frist nach DSGVO einhalten kann.',
				'Jede Änderung durchläuft in der CI Lint und Tests für jede Komponente, auch mit den angegebenen Mindestversionen von Ruby und PHP für deren SDKs.',
				'Verantwortungsvolle Offenlegung: Melden Sie Schwachstellen vertraulich an den Sicherheitskontakt (wird noch veröffentlicht); bitte eröffnen Sie kein öffentliches Issue.'
			]
		]
	},
	{
		heading: 'Noch nicht umgesetzt',
		blocks: [
			'Die Lückenanalyse führt auf, was eine echte SOC-2-Prüfung bräuchte und heute nicht existiert, unter anderem:',
			[
				'Freigegebene Sicherheitsrichtlinien, Vertraulichkeitsvereinbarungen und Hintergrundprüfungen.',
				'Produktions-Backups mit getesteter Wiederherstellung, Überwachung, Alarmierung und Bereitschaft.',
				'Ein externer Penetrationstest, automatische Aktualisierung von Abhängigkeiten und Scans von Container-Images (der Scan der Abhängigkeiten läuft in der CI).',
				'Erzwungene Datenresidenz: Die Region mit EU als Standard ist geplant, nicht gebaut (siehe [Wo die Daten liegen](/docs/privacy#region)).',
				'SSO für das Dashboard, organisationsweit erzwungene MFA sowie das Suchen oder Löschen einzelner Event-Zeilen für Anfragen betroffener Personen.'
			]
		]
	},
	{
		heading: 'Auftragsverarbeitungsvertrag',
		blocks: [
			'Im Sinne der DSGVO sind Sie der Verantwortliche und Fencepost Ihr Auftragsverarbeiter. Eine Vorlage für einen AVV nach Art. 28 DSGVO liegt im Repository unter `docs/legal/dpa-template.md` und ist **auf Anfrage erhältlich**. Ihr Anhang II führt die technischen und organisatorischen Maßnahmen mit der jeweils umsetzenden Datei auf, Anhang III die vorgesehenen Unterauftragsverarbeiter (Hetzner, Fly.io, Stripe, ein E-Mail-Anbieter).',
			{
				note: 'Der AVV ist eine Vorlage, keine Rechtsberatung, und muss vor der Unterschrift von einem Anwalt geprüft werden. Punkte, die vom Produktionsaufbau abhängen, etwa Datenresidenz, Verschlüsselung ruhender Daten und Backups, sind als „vor Unterschrift zu bestätigen“ gekennzeichnet.'
			}
		]
	}
];
