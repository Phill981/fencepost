/** The fixed choices of sign-up step 2 (the control plane validates the same lists). */
import { labelMap } from '$lib/i18n/translate';

export const JOB_ROLES = ['developer', 'cto', 'marketing', 'agency', 'founder', 'other'] as const;
export type JobRole = (typeof JOB_ROLES)[number];

export const COMPANY_SIZES = ['1', '2-10', '11-50', '51-200', '200+'] as const;
export type CompanySize = (typeof COMPANY_SIZES)[number];

export const GOALS = [
	'stop_ai_training',
	'cut_server_costs',
	'clean_analytics',
	'monetize',
	'exploring'
] as const;
export type Goal = (typeof GOALS)[number];

export const ROLE_LABEL = labelMap<JobRole>({
	developer: 'reg.role.developer',
	cto: 'reg.role.cto',
	marketing: 'reg.role.marketing',
	agency: 'reg.role.agency',
	founder: 'reg.role.founder',
	other: 'reg.role.other'
});

export const SIZE_LABEL = labelMap<CompanySize>({
	'1': 'reg.size.1',
	'2-10': 'reg.size.2-10',
	'11-50': 'reg.size.11-50',
	'51-200': 'reg.size.51-200',
	'200+': 'reg.size.200+'
});

export const GOAL_LABEL = labelMap<Goal>({
	stop_ai_training: 'reg.goal.stop_ai_training',
	cut_server_costs: 'reg.goal.cut_server_costs',
	clean_analytics: 'reg.goal.clean_analytics',
	monetize: 'reg.goal.monetize',
	exploring: 'reg.goal.exploring'
});

export function toggle<T>(list: readonly T[], value: T): T[] {
	return list.includes(value) ? list.filter((v) => v !== value) : [...list, value];
}
