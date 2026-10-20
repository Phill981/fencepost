/**
 * The message catalogue: one module per screen group, each exporting `en`
 * (the source) and `de` (typed against it, so a missing or extra key is a
 * type error; i18n.test.ts checks the same at runtime, plus placeholders).
 * Terminology: GLOSSARY.md next to this file.
 */
import * as common from './messages/common';
import * as apierrors from './messages/apierrors';
import * as account from './messages/account';
import * as admin from './messages/admin';
import * as legallive from './messages/legallive';
import * as agencies from './messages/agencies';
import * as directory from './messages/directory';
import * as gdpr from './messages/gdpr';
import * as positioning from './messages/positioning';
import * as radar from './messages/radar';
import * as registration from './messages/registration';
import * as alerts from './messages/alerts';
import * as analytics from './messages/analytics';
import * as auth from './messages/auth';
import * as bench from './messages/bench';
import * as billing from './messages/billing';
import * as blocked from './messages/blocked';
import * as bots from './messages/bots';
import * as charts from './messages/charts';
import * as crawlers from './messages/crawlers';
import * as docs from './messages/docs';
import * as fakestripe from './messages/fakestripe';
import * as flags from './messages/flags';
import * as install from './messages/install';
import * as landing from './messages/landing';
import * as marketing from './messages/marketing';
import * as metadata from './messages/metadata';
import * as monetize from './messages/monetize';
import * as onboarding from './messages/onboarding';
import * as overview from './messages/overview';
import * as plans from './messages/plans';
import * as policies from './messages/policies';
import * as report from './messages/report';
import * as security from './messages/security';
import * as settings from './messages/settings';
import * as shell from './messages/shell';
import * as site from './messages/site';
import * as status from './messages/status';
import * as tour from './messages/tour';
import * as traffic from './messages/traffic';
import * as visibility from './messages/visibility';
import * as whitelabel from './messages/whitelabel';
import * as wizard from './messages/wizard';

export const NAMESPACES = {
	common,
	apierrors,
	account,
	admin,
	legallive,
	agencies,
	directory,
	gdpr,
	positioning,
	radar,
	registration,
	alerts,
	analytics,
	auth,
	bench,
	billing,
	blocked,
	bots,
	charts,
	crawlers,
	docs,
	fakestripe,
	flags,
	install,
	landing,
	marketing,
	metadata,
	monetize,
	onboarding,
	overview,
	plans,
	policies,
	report,
	security,
	settings,
	shell,
	site,
	status,
	tour,
	traffic,
	visibility,
	whitelabel,
	wizard
} as const;

export const catalogue = {
	en: {
		...common.en,
		...apierrors.en,
		...account.en,
		...admin.en,
		...legallive.en,
		...agencies.en,
		...directory.en,
		...gdpr.en,
		...positioning.en,
		...radar.en,
		...registration.en,
		...alerts.en,
		...analytics.en,
		...auth.en,
		...bench.en,
		...billing.en,
		...blocked.en,
		...bots.en,
		...charts.en,
		...crawlers.en,
		...docs.en,
		...fakestripe.en,
		...flags.en,
		...install.en,
		...landing.en,
		...marketing.en,
		...metadata.en,
		...monetize.en,
		...onboarding.en,
		...overview.en,
		...plans.en,
		...policies.en,
		...report.en,
		...security.en,
		...settings.en,
		...shell.en,
		...site.en,
		...status.en,
		...tour.en,
		...traffic.en,
		...visibility.en,
		...whitelabel.en,
		...wizard.en
	},
	de: {
		...common.de,
		...apierrors.de,
		...account.de,
		...admin.de,
		...legallive.de,
		...agencies.de,
		...directory.de,
		...gdpr.de,
		...positioning.de,
		...radar.de,
		...registration.de,
		...alerts.de,
		...analytics.de,
		...auth.de,
		...bench.de,
		...billing.de,
		...blocked.de,
		...bots.de,
		...charts.de,
		...crawlers.de,
		...docs.de,
		...fakestripe.de,
		...flags.de,
		...install.de,
		...landing.de,
		...marketing.de,
		...metadata.de,
		...monetize.de,
		...onboarding.de,
		...overview.de,
		...plans.de,
		...policies.de,
		...report.de,
		...security.de,
		...settings.de,
		...shell.de,
		...site.de,
		...status.de,
		...tour.de,
		...traffic.de,
		...visibility.de,
		...whitelabel.de,
		...wizard.de
	}
};

export type MessageKey = keyof typeof catalogue.en;
