/**
 * The message catalogue: one module per screen group, each exporting `en`
 * (the source) and `de` (typed against it, so a missing or extra key is a
 * type error; i18n.test.ts checks the same at runtime, plus placeholders).
 * Terminology: GLOSSARY.md next to this file.
 */
import * as common from './messages/common';
import * as shell from './messages/shell';
import * as site from './messages/site';

export const NAMESPACES = { common, shell, site } as const;

export const catalogue = {
	en: {
		...common.en,
		...shell.en,
		...site.en
	},
	de: {
		...common.de,
		...shell.de,
		...site.de
	}
};

export type MessageKey = keyof typeof catalogue.en;
