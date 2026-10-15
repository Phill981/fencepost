/**
 * Incident log for the public status page. Static and typed on purpose: an
 * incident is added here by hand (and shipped with a deploy), newest first.
 */

export type IncidentImpact = 'minor' | 'major' | 'outage';
export type IncidentComponent = 'decide' | 'control' | 'pipeline';

export interface IncidentUpdate {
	/** ISO 8601 timestamp. */
	at: string;
	text: string;
}

export interface Incident {
	id: string;
	title: string;
	impact: IncidentImpact;
	components: IncidentComponent[];
	/** ISO 8601. */
	startedAt: string;
	/** ISO 8601; absent while ongoing. */
	resolvedAt?: string;
	updates: IncidentUpdate[];
}

export const INCIDENTS: Incident[] = [];
