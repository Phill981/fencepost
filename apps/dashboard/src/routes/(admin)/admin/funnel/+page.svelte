<script lang="ts">
	import StatTile from '$lib/components/StatTile.svelte';
	import DataTable from '$lib/admin/DataTable.svelte';
	import { admin, type Funnel } from '$lib/admin/api';
	import { count, duration, pct, type Column } from '$lib/admin/format';
	import { load } from '$lib/admin/state.svelte';
	import { t, type MessageKey } from '$lib/i18n';

	const data = load(admin.funnel());

	const STEP: Record<string, MessageKey> = {
		signed_up: 'admin.stepSignedUp',
		company: 'admin.stepCompany',
		first_site: 'admin.stepFirstSite',
		first_key: 'admin.stepFirstKey',
		first_event: 'admin.stepFirstEvent',
		paid: 'admin.stepPaid'
	};

	type Cohort = Funnel['cohorts'][number];
	function cohortColumns(f: Funnel): Column<Cohort>[] {
		return [
			{ key: 'week', label: t('admin.cohortWeek'), value: (c) => c.week },
			...f.steps.map((s) => ({
				key: s,
				label: t(STEP[s]),
				numeric: true,
				value: (c: Cohort) => {
					const st = c.steps.find((x) => x.step === s);
					return st?.available ? st.count : null;
				}
			})),
			{
				key: 'paid_pct',
				label: t('admin.paidOfSignups'),
				numeric: true,
				value: (c) => c.steps.find((x) => x.step === 'paid')?.of_signups_pct ?? null
			}
		];
	}
</script>

<svelte:head><title>{t('admin.navFunnel')} — {t('admin.title')}</title></svelte:head>

<h1 class="page-title">{t('admin.navFunnel')}</h1>

{#await data}
	<p class="muted" role="status">{t('admin.loading')}</p>
{:then f}
	<section class="panel section">
		<h2>{t('admin.funnelAll')}</h2>
		<div class="panel-inset">
			<table class="data" aria-label={t('admin.funnelAll')}>
				<thead>
					<tr>
						<th scope="col">{t('admin.step')}</th>
						<th scope="col" class="num">{t('admin.users')}</th>
						<th scope="col" class="num">{t('admin.fromPrevious')}</th>
						<th scope="col" class="num">{t('admin.ofSignups')}</th>
						<th scope="col">{t('admin.funnelShare')}</th>
					</tr>
				</thead>
				<tbody>
					{#each f.total.steps as s (s.step)}
						<tr>
							<th scope="row">{t(STEP[s.step])}</th>
							{#if s.available}
								<td class="num mono">{count(s.count)}</td>
								<td class="num mono">{pct(s.conversion_pct)}</td>
								<td class="num mono">{pct(s.of_signups_pct)}</td>
								<td>
									<span class="track" aria-hidden="true"
										><span class="bar" style:width={`${s.of_signups_pct ?? 0}%`}></span></span
									>
								</td>
							{:else}
								<td colspan="4" class="muted">{t('admin.notCollected')}</td>
							{/if}
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
		<p class="note-line">{t('admin.funnelNote')}</p>
	</section>

	<div class="tiles">
		<StatTile
			label={t('admin.medianSignupSite')}
			value={duration(f.total.median_hours['signed_up__first_site'])}
		/>
		<StatTile
			label={t('admin.medianSiteKey')}
			value={duration(f.total.median_hours['first_site__first_key'])}
		/>
		<StatTile
			label={t('admin.medianSignupPaid')}
			value={duration(f.total.median_hours['signed_up__paid'])}
		/>
	</div>

	<section class="panel section">
		<h2>{t('admin.cohorts')}</h2>
		<DataTable
			columns={cohortColumns(f)}
			rows={f.cohorts}
			name="funnel-cohorts"
			label={t('admin.cohorts')}
			key={(c) => c.week}
			sort={{ key: 'week', dir: 'desc' }}
			pageSize={12}
		/>
	</section>
{:catch e}
	<p role="alert">{e.message}</p>
{/await}

<style>
	.track {
		display: block;
		height: 8px;
		width: 160px;
		background: var(--bg-panel);
		border-radius: 4px;
	}
	.bar {
		display: block;
		height: 8px;
		background: var(--cat-2);
		border-radius: 0 4px 4px 0;
	}
</style>
