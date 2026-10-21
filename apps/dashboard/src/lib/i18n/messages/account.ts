import type { Translation } from '../types';

/** Settings → your account: section nav, email change, sessions, notifications,
 *  language and region, your data (export, delete), the email-change landing page. */
export const en = {
	'toast.dismiss': 'Dismiss',

	// Section navigation
	'acct.nav.label': 'Settings sections',
	'acct.nav.account': 'Your account',
	'acct.nav.org': 'Organization',
	'acct.nav.profile': 'Profile',
	'acct.nav.email': 'Email address',
	'acct.nav.security': 'Two-factor authentication',
	'acct.nav.sessions': 'Sessions',
	'acct.nav.notifications': 'Notifications',
	'acct.nav.language': 'Language and region',
	'acct.nav.data': 'Your data',
	'acct.nav.company': 'Company',
	'acct.nav.organization': 'Name and data',
	'acct.nav.members': 'Members',
	'acct.nav.sites': 'Sites',
	'acct.nav.tokens': 'API tokens',
	'acct.nav.audit': 'Audit log',
	'acct.nav.sharing': 'Reports and sharing',

	// Save states
	'acct.unsaved': 'Unsaved changes',
	'acct.discard': 'Discard',
	'acct.saved': 'Saved',
	'acct.readOnly': 'Read only',

	// Profile
	'acct.profile.avatarHint': 'Your avatar shows your initials.',
	'acct.profile.emailHint': 'Change it under Email address.',

	// Email change
	'acct.email.title': 'Email address',
	'acct.email.lede':
		'Sign-in links, alerts and billing emails go here. A new address only takes over once you confirm it from its inbox.',
	'acct.email.current': 'Current address',
	'acct.email.verified': 'Verified',
	'acct.email.new': 'New email address',
	'acct.email.newHint': 'We send a confirmation link there; it is valid for 15 minutes.',
	'acct.email.send': 'Send confirmation link',
	'acct.email.sent':
		'Link sent to {email}. Open it within 15 minutes to switch; until then your current address stays.',
	'acct.email.pending': 'Waiting for confirmation of {email}.',
	'acct.email.pendingUntil': 'The link works until {time}.',
	'acct.email.cancel': 'Cancel change',
	'acct.email.cancelled': 'Email change cancelled.',
	'acct.email.toastSent': 'Confirmation link sent.',
	'acct.email.errSame': 'That is already your email address.',
	'acct.email.code': 'Authenticator code',
	'acct.email.codeHint': 'Two-factor is on: confirm the change with a current code.',
	'acct.email.errCodeNeeded': 'Enter a code from your authenticator app.',
	'acct.email.reauth':
		'For your security, changing the address needs a recent sign-in. We email a sign-in link to {email}; open it, then change the address here.',
	'acct.email.reauthSend': 'Email me a sign-in link',
	'acct.email.reauthSent': 'Sign-in link sent to {email}. Open it in this browser.',

	// Sessions
	'acct.sessions.title': 'Active sessions',
	'acct.sessions.lede':
		'Every browser signed in to your account. Sign out any you do not recognise.',
	'acct.sessions.device': 'Device',
	'acct.sessions.network': 'Network',
	'acct.sessions.signedIn': 'Signed in',
	'acct.sessions.lastActive': 'Last active',
	'acct.sessions.current': 'This session',
	'acct.sessions.deviceOn': '{browser} on {os}',
	'acct.sessions.unknownBrowser': 'Unknown browser',
	'acct.sessions.unknownOs': 'an unknown system',
	'acct.sessions.revoke': 'Sign out',
	'acct.sessions.revokeAria': 'Sign out {device}, last active {when}',
	'acct.sessions.revokeOthers': 'Sign out all other sessions',
	'acct.sessions.revokeOthersSummary': 'Sign out every other browser? This one stays signed in.',
	'acct.sessions.revokedOne': 'Session signed out.',
	'acct.sessions.revokedOthers': {
		zero: 'There were no other sessions.',
		one: '{count} other session signed out.',
		other: '{count} other sessions signed out.'
	},
	'acct.sessions.onlyThis': 'Only this browser is signed in.',
	'acct.sessions.loadFailed': 'Sessions could not be loaded.',
	'acct.sessions.networkHint':
		'The network is the first part of the IP address (the last part is never stored).',

	// Notifications
	'acct.notif.title': 'Notifications',
	'acct.notif.lede':
		'Which emails Fencepost sends you. The unsubscribe link in an email turns all of them off at once.',
	'acct.notif.all': 'Notification emails',
	'acct.notif.allHint': 'Off works like the unsubscribe link: none of the emails below are sent.',
	'acct.notif.group.alerts': 'Alert rules',
	'acct.notif.group.scans': 'Automatic scans',
	'acct.notif.group.reports': 'Reports',
	'acct.notif.group.billing': 'Billing reminders',
	'acct.notif.kind.new_family': 'New bot family in the catalog',
	'acct.notif.kind.spike': 'Traffic spike',
	'acct.notif.kind.block_rate': 'Block-rate jump',
	'acct.notif.kind.low_confidence': 'Unsure bots on enforced routes',
	'acct.notif.kind.anomaly': 'Traffic anomalies',
	'acct.notif.kind.content_theft': 'Fresh pages scraped fast',
	'acct.notif.kind.weekly_digest': 'Weekly digest “Your week in bots”',
	'acct.notif.kind.trial_ending': 'Your trial ends in 3 days',
	'acct.notif.hint.alerts':
		'Rules you set up on the Alerts screen; this only covers emails to your address.',
	'acct.notif.hint.scans': 'Hourly checks of your sites, at most one email per site and hour.',
	'acct.notif.hint.reports': 'Every Monday, per site.',
	'acct.notif.hint.billing': 'Once per trial.',
	'acct.notif.mandatory': 'Always sent',
	'acct.notif.mandatoryList':
		'Sign-in links, security notices such as an email change, invitations, failed payments and paid invoices.',
	'acct.notif.newsletter': 'Newsletter',
	'acct.notif.saved': 'Notification settings saved.',
	'acct.notif.loadFailed': 'Notification settings could not be loaded.',

	// Language and region
	'acct.lang.title': 'Language and region',
	'acct.lang.lede': 'How the dashboard talks to you and which clock it shows dates in.',
	'acct.lang.language': 'Language (emails and app)',
	'acct.lang.languageHint': 'Changes the dashboard at once and, where available, emails to you.',
	'acct.lang.timezone': 'Time zone',
	'acct.lang.timezoneHint':
		'Dates and times in the dashboard use this zone. Charts keep their UTC hours.',
	'acct.lang.browser': 'this browser',
	'acct.lang.other': 'Other',
	'acct.lang.savedLanguage': 'Language saved.',
	'acct.lang.savedLocal': 'Language saved in this browser.',
	'acct.lang.savedZone': 'Time zone saved.',

	// Your data
	'acct.data.title': 'Your data',
	'acct.data.lede': 'Take a copy of what Fencepost stores about you, or delete your account.',
	'acct.data.export': 'Download my data (JSON)',
	'acct.data.exportHint':
		'Profile, consents, memberships, sessions, notification settings and your audit log entries. Organization data is exported by its owner.',
	'acct.data.exported': 'Your data was downloaded.',
	'acct.data.exportFailed': 'The export failed.',
	'acct.delete.title': 'Delete my account',
	'acct.delete.lede':
		'Deletes your account, its sessions and settings at once. This cannot be undone.',
	'acct.delete.start': 'Delete my account…',
	'acct.delete.blocked':
		'You are the only owner of these organizations, and other people belong to them. Make one of them an owner first:',
	'acct.delete.members': { one: '{count} member', other: '{count} members' },
	'acct.delete.sites': { one: '{count} site', other: '{count} sites' },
	'acct.delete.newOwner': 'New owner of {org}',
	'acct.delete.chooseMember': 'Choose a member',
	'acct.delete.makeOwner': 'Make owner',
	'acct.delete.ownerMade': '{email} is now an owner of {org}.',
	'acct.delete.goes':
		'Only you belong to these organizations. They are deleted with your account, with all their sites, keys, policies and analytics:',
	'acct.delete.ack': 'Delete these organizations too',
	'acct.delete.kept': 'You leave these organizations; they stay with their other owners:',
	'acct.delete.typeEmail': 'Type your email address to confirm',
	'acct.delete.code': 'Two-factor code',
	'acct.delete.codeHint': 'From your authenticator app, or a recovery code.',
	'acct.delete.confirm': 'Delete my account permanently',
	'acct.delete.failed': 'The account could not be deleted.',
	'acct.delete.done': 'Your account was deleted.',
	'acct.delete.doneBody':
		'Your sessions ended and your data is gone. Thank you for trying Fencepost.',

	// Email-change landing page (/email-change?token=…)
	'acct.confirm.pageTitle': 'Confirm email address · Fencepost',
	'acct.confirm.working': 'Confirming your new address…',
	'acct.confirm.done': 'Your email address is now {email}',
	'acct.confirm.doneBody':
		'Sign-in links and emails go there from now on. We told your old address about the change.',
	'acct.confirm.toSettings': 'Go to Settings',
	'acct.confirm.toLogin': 'Sign in',
	'acct.confirm.expired': 'This confirmation link has expired',
	'acct.confirm.used': 'This confirmation link has already been used',
	'acct.confirm.invalid': 'This confirmation link is not valid',
	'acct.confirm.taken': 'This address already belongs to another account',
	'acct.confirm.retry': 'Request a new link in Settings → Email address.',

	'unsub.manage': 'Manage notification settings'
};

export const de: Translation<typeof en> = {
	'toast.dismiss': 'Schließen',

	'acct.nav.label': 'Bereiche der Einstellungen',
	'acct.nav.account': 'Ihr Konto',
	'acct.nav.org': 'Organisation',
	'acct.nav.profile': 'Profil',
	'acct.nav.email': 'E-Mail-Adresse',
	'acct.nav.security': 'Zwei-Faktor-Authentifizierung',
	'acct.nav.sessions': 'Sitzungen',
	'acct.nav.notifications': 'Benachrichtigungen',
	'acct.nav.language': 'Sprache und Region',
	'acct.nav.data': 'Ihre Daten',
	'acct.nav.company': 'Firma',
	'acct.nav.organization': 'Name und Daten',
	'acct.nav.members': 'Mitglieder',
	'acct.nav.sites': 'Websites',
	'acct.nav.tokens': 'API-Tokens',
	'acct.nav.audit': 'Audit-Log',
	'acct.nav.sharing': 'Berichte und Freigaben',

	'acct.unsaved': 'Ungespeicherte Änderungen',
	'acct.discard': 'Verwerfen',
	'acct.saved': 'Gespeichert',
	'acct.readOnly': 'Nur lesen',

	'acct.profile.avatarHint': 'Ihr Avatar zeigt Ihre Initialen.',
	'acct.profile.emailHint': 'Ändern Sie sie unter E-Mail-Adresse.',

	'acct.email.title': 'E-Mail-Adresse',
	'acct.email.lede':
		'Anmeldelinks, Alarme und Abrechnungs-E-Mails gehen an diese Adresse. Eine neue Adresse gilt erst, wenn Sie sie aus deren Postfach bestätigen.',
	'acct.email.current': 'Aktuelle Adresse',
	'acct.email.verified': 'Bestätigt',
	'acct.email.new': 'Neue E-Mail-Adresse',
	'acct.email.newHint': 'Wir schicken einen Bestätigungslink dorthin; er gilt 15 Minuten.',
	'acct.email.send': 'Bestätigungslink senden',
	'acct.email.sent':
		'Link an {email} gesendet. Öffnen Sie ihn innerhalb von 15 Minuten; bis dahin bleibt Ihre aktuelle Adresse.',
	'acct.email.pending': 'Wartet auf die Bestätigung von {email}.',
	'acct.email.pendingUntil': 'Der Link gilt bis {time}.',
	'acct.email.cancel': 'Änderung abbrechen',
	'acct.email.cancelled': 'Änderung der E-Mail-Adresse abgebrochen.',
	'acct.email.toastSent': 'Bestätigungslink gesendet.',
	'acct.email.errSame': 'Das ist bereits Ihre E-Mail-Adresse.',
	'acct.email.code': 'Code aus der Authenticator-App',
	'acct.email.codeHint':
		'Die Zwei-Faktor-Anmeldung ist aktiv: Bestätigen Sie die Änderung mit einem aktuellen Code.',
	'acct.email.errCodeNeeded': 'Geben Sie einen Code aus Ihrer Authenticator-App ein.',
	'acct.email.reauth':
		'Zu Ihrer Sicherheit verlangt die Änderung der Adresse eine frische Anmeldung. Wir senden einen Anmeldelink an {email}; öffnen Sie ihn und ändern Sie die Adresse dann hier.',
	'acct.email.reauthSend': 'Anmeldelink senden',
	'acct.email.reauthSent': 'Anmeldelink an {email} gesendet. Öffnen Sie ihn in diesem Browser.',

	'acct.sessions.title': 'Aktive Sitzungen',
	'acct.sessions.lede':
		'Alle Browser, in denen Ihr Konto angemeldet ist. Melden Sie ab, was Sie nicht kennen.',
	'acct.sessions.device': 'Gerät',
	'acct.sessions.network': 'Netz',
	'acct.sessions.signedIn': 'Angemeldet',
	'acct.sessions.lastActive': 'Zuletzt aktiv',
	'acct.sessions.current': 'Diese Sitzung',
	'acct.sessions.deviceOn': '{browser} unter {os}',
	'acct.sessions.unknownBrowser': 'Unbekannter Browser',
	'acct.sessions.unknownOs': 'einem unbekannten System',
	'acct.sessions.revoke': 'Abmelden',
	'acct.sessions.revokeAria': '{device} abmelden, zuletzt aktiv {when}',
	'acct.sessions.revokeOthers': 'Alle anderen Sitzungen abmelden',
	'acct.sessions.revokeOthersSummary': 'Alle anderen Browser abmelden? Dieser bleibt angemeldet.',
	'acct.sessions.revokedOne': 'Sitzung abgemeldet.',
	'acct.sessions.revokedOthers': {
		zero: 'Es gab keine anderen Sitzungen.',
		one: '{count} andere Sitzung abgemeldet.',
		other: '{count} andere Sitzungen abgemeldet.'
	},
	'acct.sessions.onlyThis': 'Nur dieser Browser ist angemeldet.',
	'acct.sessions.loadFailed': 'Die Sitzungen konnten nicht geladen werden.',
	'acct.sessions.networkHint':
		'Das Netz ist der erste Teil der IP-Adresse (der letzte Teil wird nie gespeichert).',

	'acct.notif.title': 'Benachrichtigungen',
	'acct.notif.lede':
		'Welche E-Mails Fencepost Ihnen schickt. Der Abmeldelink in einer E-Mail schaltet alle auf einmal ab.',
	'acct.notif.all': 'Benachrichtigungs-E-Mails',
	'acct.notif.allHint': 'Aus wirkt wie der Abmeldelink: Keine der E-Mails unten wird verschickt.',
	'acct.notif.group.alerts': 'Alarmregeln',
	'acct.notif.group.scans': 'Automatische Prüfungen',
	'acct.notif.group.reports': 'Berichte',
	'acct.notif.group.billing': 'Erinnerungen zur Abrechnung',
	'acct.notif.kind.new_family': 'Neue Bot-Familie im Katalog',
	'acct.notif.kind.spike': 'Traffic-Spitze',
	'acct.notif.kind.block_rate': 'Sprung der Blockierrate',
	'acct.notif.kind.low_confidence': 'Unsichere Bots auf durchgesetzten Routen',
	'acct.notif.kind.anomaly': 'Traffic-Anomalien',
	'acct.notif.kind.content_theft': 'Neue Seiten schnell abgegriffen',
	'acct.notif.kind.weekly_digest': 'Wochenbericht „Ihre Woche mit Bots“',
	'acct.notif.kind.trial_ending': 'Ihre Testphase endet in 3 Tagen',
	'acct.notif.hint.alerts':
		'Regeln aus der Alarm-Seite; hier geht es nur um E-Mails an Ihre Adresse.',
	'acct.notif.hint.scans':
		'Stündliche Prüfungen Ihrer Websites, höchstens eine E-Mail pro Website und Stunde.',
	'acct.notif.hint.reports': 'Jeden Montag, pro Website.',
	'acct.notif.hint.billing': 'Einmal pro Testphase.',
	'acct.notif.mandatory': 'Immer verschickt',
	'acct.notif.mandatoryList':
		'Anmeldelinks, Sicherheitshinweise wie eine geänderte E-Mail-Adresse, Einladungen, fehlgeschlagene Zahlungen und bezahlte Rechnungen.',
	'acct.notif.newsletter': 'Newsletter',
	'acct.notif.saved': 'Benachrichtigungen gespeichert.',
	'acct.notif.loadFailed': 'Die Benachrichtigungen konnten nicht geladen werden.',

	'acct.lang.title': 'Sprache und Region',
	'acct.lang.lede': 'Wie das Dashboard mit Ihnen spricht und in welcher Zeitzone es Daten zeigt.',
	'acct.lang.language': 'Sprache (E-Mails und App)',
	'acct.lang.languageHint': 'Ändert das Dashboard sofort und, wo verfügbar, die E-Mails an Sie.',
	'acct.lang.timezone': 'Zeitzone',
	'acct.lang.timezoneHint':
		'Datum und Uhrzeit im Dashboard folgen dieser Zone. Diagramme bleiben bei UTC-Stunden.',
	'acct.lang.browser': 'dieser Browser',
	'acct.lang.other': 'Sonstige',
	'acct.lang.savedLanguage': 'Sprache gespeichert.',
	'acct.lang.savedLocal': 'Sprache in diesem Browser gespeichert.',
	'acct.lang.savedZone': 'Zeitzone gespeichert.',

	'acct.data.title': 'Ihre Daten',
	'acct.data.lede':
		'Laden Sie eine Kopie dessen herunter, was Fencepost über Sie speichert, oder löschen Sie Ihr Konto.',
	'acct.data.export': 'Meine Daten herunterladen (JSON)',
	'acct.data.exportHint':
		'Profil, Einwilligungen, Mitgliedschaften, Sitzungen, Benachrichtigungen und Ihre Einträge im Audit-Log. Daten einer Organisation exportiert ihr Inhaber.',
	'acct.data.exported': 'Ihre Daten wurden heruntergeladen.',
	'acct.data.exportFailed': 'Der Export ist fehlgeschlagen.',
	'acct.delete.title': 'Mein Konto löschen',
	'acct.delete.lede':
		'Löscht Ihr Konto mit seinen Sitzungen und Einstellungen sofort. Das lässt sich nicht rückgängig machen.',
	'acct.delete.start': 'Mein Konto löschen …',
	'acct.delete.blocked':
		'Sie sind der einzige Inhaber dieser Organisationen, und andere Personen gehören dazu. Machen Sie zuerst jemanden davon zum Inhaber:',
	'acct.delete.members': { one: '{count} Mitglied', other: '{count} Mitglieder' },
	'acct.delete.sites': { one: '{count} Website', other: '{count} Websites' },
	'acct.delete.newOwner': 'Neuer Inhaber von {org}',
	'acct.delete.chooseMember': 'Mitglied wählen',
	'acct.delete.makeOwner': 'Zum Inhaber machen',
	'acct.delete.ownerMade': '{email} ist jetzt Inhaber von {org}.',
	'acct.delete.goes':
		'Zu diesen Organisationen gehören nur Sie. Sie werden mit Ihrem Konto gelöscht, mit allen Websites, Schlüsseln, Richtlinien und Auswertungen:',
	'acct.delete.ack': 'Diese Organisationen ebenfalls löschen',
	'acct.delete.kept': 'Diese Organisationen verlassen Sie; sie bleiben bei ihren anderen Inhabern:',
	'acct.delete.typeEmail': 'Geben Sie zur Bestätigung Ihre E-Mail-Adresse ein',
	'acct.delete.code': 'Bestätigungscode (Zwei-Faktor)',
	'acct.delete.codeHint': 'Aus Ihrer Authenticator-App, oder ein Wiederherstellungscode.',
	'acct.delete.confirm': 'Mein Konto endgültig löschen',
	'acct.delete.failed': 'Das Konto konnte nicht gelöscht werden.',
	'acct.delete.done': 'Ihr Konto wurde gelöscht.',
	'acct.delete.doneBody':
		'Ihre Sitzungen sind beendet und Ihre Daten gelöscht. Danke, dass Sie Fencepost ausprobiert haben.',

	'acct.confirm.pageTitle': 'E-Mail-Adresse bestätigen · Fencepost',
	'acct.confirm.working': 'Ihre neue Adresse wird bestätigt …',
	'acct.confirm.done': 'Ihre E-Mail-Adresse ist jetzt {email}',
	'acct.confirm.doneBody':
		'Anmeldelinks und E-Mails gehen ab jetzt dorthin. Ihre alte Adresse haben wir über die Änderung informiert.',
	'acct.confirm.toSettings': 'Zu den Einstellungen',
	'acct.confirm.toLogin': 'Anmelden',
	'acct.confirm.expired': 'Dieser Bestätigungslink ist abgelaufen',
	'acct.confirm.used': 'Dieser Bestätigungslink wurde bereits verwendet',
	'acct.confirm.invalid': 'Dieser Bestätigungslink ist ungültig',
	'acct.confirm.taken': 'Diese Adresse gehört bereits zu einem anderen Konto',
	'acct.confirm.retry': 'Fordern Sie unter Einstellungen → E-Mail-Adresse einen neuen Link an.',

	'unsub.manage': 'Benachrichtigungen verwalten'
};
