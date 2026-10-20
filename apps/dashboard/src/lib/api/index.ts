/**
 * Typed API client for the Fencepost control plane.
 *
 * Every call targets `PUBLIC_CONTROL_URL` + `/api/v1/...`. When the env var is
 * unset, or the control plane is unreachable or returns an error, the call
 * falls back to the deterministic mock module so the dashboard always works.
 */
import { env } from '$env/dynamic/public';
import type {
	AlertDestination,
	AlertEvent,
	AlertRule,
	ApiToken,
	BillingInfo,
	ClassificationSeries,
	Family,
	FamilyGroup,
	HttpMix,
	Member,
	ObservedRoute,
	OrgSettings,
	OverviewStats,
	PolicyDoc,
	RouteBreakdown,
	ScoreBucket,
	SdkHealth,
	SdkStatus,
	Site,
	TimeRange,
	TrafficEntry,
	UsagePoint
} from '../types';
import { csrfHeaders } from './csrf';
import { call as strictCall } from './request';
import * as mock from './mock';
import { withSite } from './site';

const TIMEOUT_MS = 2500;

function baseUrl(): string {
	return (env.PUBLIC_CONTROL_URL ?? '').replace(/\/$/, '');
}

async function get<T>(path: string, fallback: () => T): Promise<T> {
	const base = baseUrl();
	if (!base) return fallback();
	try {
		const res = await fetch(`${base}/api/v1${withSite(path)}`, {
			signal: AbortSignal.timeout(TIMEOUT_MS),
			credentials: 'include',
			headers: { accept: 'application/json' }
		});
		if (!res.ok) throw new Error(`control plane responded ${res.status}`);
		return (await res.json()) as T;
	} catch {
		return fallback();
	}
}

async function send<T>(method: string, path: string, body: unknown, fallback: () => T): Promise<T> {
	const base = baseUrl();
	if (!base) return fallback();
	try {
		const res = await fetch(`${base}/api/v1${withSite(path)}`, {
			method,
			signal: AbortSignal.timeout(TIMEOUT_MS),
			credentials: 'include',
			headers: {
				'content-type': 'application/json',
				accept: 'application/json',
				...csrfHeaders(method)
			},
			body: JSON.stringify(body)
		});
		if (!res.ok) throw new Error(`control plane responded ${res.status}`);
		return (await res.json()) as T;
	} catch {
		return fallback();
	}
}

export const api = {
	sites: (): Promise<Site[]> => get('/sites', mock.getSites),

	overviewStats: (range: TimeRange): Promise<OverviewStats> =>
		get(`/stats/overview?range=${range}`, () => mock.getOverviewStats(range)),

	verdictSeries: (range: TimeRange): Promise<UsagePoint[]> =>
		get(`/stats/verdicts?range=${range}`, () => mock.getVerdictSeries(range)),

	classificationSeries: (range: TimeRange): Promise<ClassificationSeries> =>
		get(`/stats/classification?range=${range}`, () => mock.getClassificationSeries(range)),

	httpMix: (range: TimeRange): Promise<HttpMix> =>
		get(`/stats/http?range=${range}`, () => mock.getHttpMix(range)),

	routeBreakdowns: (range: TimeRange): Promise<RouteBreakdown[]> =>
		get(`/stats/routes?range=${range}`, () => mock.getRouteBreakdowns(range)),

	scoreDistribution: (range: TimeRange): Promise<ScoreBucket[]> =>
		get(`/stats/scores?range=${range}`, () => mock.getScoreDistribution(range)),

	sdkHealth: (): Promise<SdkHealth> => get('/sdk/health', mock.getSdkHealth),

	families: (): Promise<Family[]> => get('/families', mock.getFamilies),

	recentFamilies: (): Promise<Family[]> => get('/families/recent', mock.getRecentFamilies),

	/** First page of the latest requests (the Traffic screen pages via ./traffic). */
	traffic: (range: TimeRange): Promise<TrafficEntry[]> =>
		get<TrafficEntry[] | { rows?: TrafficEntry[] }>(`/traffic?range=${range}`, () =>
			mock.getTraffic(range)
		).then((body) => (Array.isArray(body) ? body : (body.rows ?? []))),

	policy: (): Promise<PolicyDoc> => get('/policy', mock.getPolicy),

	observedRoutes: (): Promise<ObservedRoute[]> => get('/routes/observed', mock.getObservedRoutes),

	/** Strict on a real deployment: a refused publish (422 invalid, 402 plan gate) throws
	 *  `ApiError` with the server's reason instead of pretending it was saved. */
	savePolicy: (next: PolicyDoc): Promise<PolicyDoc> =>
		baseUrl()
			? strictCall<PolicyDoc>('PUT', '/policy', next)
			: Promise.resolve({ ...next, version: next.version + 1 }),

	groupVolumes: (): Promise<Record<FamilyGroup, number>> =>
		get('/stats/group-volumes', mock.getGroupVolumes),

	sdkStatus: (): Promise<SdkStatus> => get('/sdk/status', mock.getSdkStatus),

	rotateSiteKey: (): Promise<{ siteKey: string }> =>
		send('POST', '/sdk/rotate-key', {}, () => ({
			siteKey: 'fp_live_rotated_' + Math.random().toString(36).slice(2, 14)
		})),

	alertRules: (): Promise<AlertRule[]> => get('/alerts/rules', mock.getAlertRules),
	alertDestinations: (): Promise<AlertDestination[]> =>
		get('/alerts/destinations', mock.getAlertDestinations),
	alertEvents: (): Promise<AlertEvent[]> => get('/alerts/events', mock.getAlertEvents),

	billing: (): Promise<BillingInfo> => get('/billing', mock.getBilling),

	members: (): Promise<Member[]> => get('/org/members', mock.getMembers),
	apiTokens: (): Promise<ApiToken[]> => get('/org/tokens', mock.getApiTokens),
	orgSettings: (): Promise<OrgSettings> => get('/org/settings', mock.getOrgSettings)
};
