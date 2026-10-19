/**
 * The first-login tour, one card per screen. A step names the page it lives
 * on and a selector; every element matching it is spotlighted together (the
 * four stat tiles), a missing target skips the step, and `target: null` is
 * the closing card in the middle of the screen. Pages mark their anchors
 * with `data-tour="<id>"`.
 */
import type { MessageKey } from '$lib/i18n';
import type { Placement } from './geometry';

export interface TourStep {
	id: string;
	route: string;
	target: string | null;
	placement: Placement;
	title: MessageKey;
	body: MessageKey;
}

const step = (
	id: string,
	route: string,
	target: string | null,
	placement: Placement,
	key: string
): TourStep => ({
	id,
	route,
	target,
	placement,
	title: `tour.${key}.title` as MessageKey,
	body: `tour.${key}.body` as MessageKey
});

export const TOUR_STEPS: readonly TourStep[] = [
	step('site', '/overview', '[data-tour="site-switcher"]', 'right', 'site'),
	step('tiles', '/overview', '[data-tour="overview-tiles"]', 'bottom', 'tiles'),
	step('chart', '/overview', '[data-tour="overview-chart"]', 'top', 'chart'),
	step('traffic', '/traffic', '[data-tour="traffic-table"]', 'top', 'traffic'),
	step('policies', '/policies', '[data-tour="policy-mode"]', 'bottom', 'policies'),
	step('bots', '/bots', '[data-tour="bots"]', 'top', 'bots'),
	step('alerts', '/alerts', '[data-tour="alert-rules"]', 'top', 'alerts'),
	step('billing', '/billing', '[data-tour="billing-plan"]', 'right', 'billing'),
	step('settings', '/settings', '[data-tour="settings-members"]', 'top', 'settings'),
	step('done', '/settings', null, 'bottom', 'done')
];
