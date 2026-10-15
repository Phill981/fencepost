/**
 * The message catalogue: one module per screen group, each exporting `en`
 * (the source) and `de` (typed against it, so a missing or extra key is a
 * type error; i18n.test.ts checks the same at runtime, plus placeholders).
 * Terminology: GLOSSARY.md next to this file.
 */
import * as common from './messages/common';
import * as charts from './messages/charts';
import * as overview from './messages/overview';
import * as shell from './messages/shell';
import * as site from './messages/site';
import * as traffic from './messages/traffic';

export const NAMESPACES = { common, charts, overview, shell, site, traffic } as const;

export const catalogue = {
	en: {
		...common.en,
		...charts.en,
		...overview.en,
		...shell.en,
		...site.en,
		...traffic.en
	},
	de: {
		...common.de,
		...charts.de,
		...overview.de,
		...shell.de,
		...site.de,
		...traffic.de
	}
};

export type MessageKey = keyof typeof catalogue.en;
