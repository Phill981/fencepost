<script lang="ts">
	import { ApiError, auth } from '$lib/api/auth';
	import { accountApi } from '$lib/api/account';
	import { session } from '$lib/auth/session.svelte';
	import { allZones, browserZone, groupZones, zoneLabel, zoneOffset } from '$lib/account/timezones';
	import FormField, { describedBy } from '$lib/components/auth/FormField.svelte';
	import { toast } from '$lib/toast.svelte';
	import { setDisplayTimeZone } from '$lib/utils/format';
	import { i18n, isLocale, LOCALE_NAME, LOCALES, setLocale, t } from '$lib/i18n';

	/* Settings → Language and region. The language applies at once and is
	   stored on the account where the control plane supports it (PATCH
	   /auth/me {locale}); the time zone is stored on the account and used by
	   the dashboard's date formatting ($lib/utils/format). */
	const me = $derived(session.me);
	const here = browserZone();
	const groups = groupZones(allZones()).map((g) => ({
		area: g.area,
		zones: g.zones.map((z) => ({ id: z, text: `${zoneLabel(z)} · ${zoneOffset(z) || z}` }))
	}));
	const known = new Set(groups.flatMap((g) => g.zones.map((z) => z.id)));
	const zone = $derived(me?.timezone || here);

	let busy = $state(false);
	let error = $state('');

	async function chooseLanguage(value: string) {
		if (!isLocale(value)) return;
		setLocale(value);
		error = '';
		try {
			const stored = await accountApi.saveLocale(value);
			if (stored) session.me = stored;
			toast(stored ? t('acct.lang.savedLanguage') : t('acct.lang.savedLocal'));
		} catch (e) {
			error = e instanceof ApiError ? e.message : t('auth.genericError');
		}
	}

	async function chooseZone(value: string) {
		busy = true;
		error = '';
		try {
			session.me = await auth.updateProfile({ timezone: value });
			setDisplayTimeZone(session.me.timezone);
			toast(t('acct.lang.savedZone'));
		} catch (e) {
			error = e instanceof ApiError ? e.message : t('auth.genericError');
		} finally {
			busy = false;
		}
	}
</script>

{#if me}
	<section class="col-span-12 panel section acct" id="language" aria-labelledby="settings-language">
		<header class="acct-head">
			<div class="grow">
				<h2 id="settings-language">{t('acct.lang.title')}</h2>
				<p class="muted lede">{t('acct.lang.lede')}</p>
			</div>
		</header>
		<div class="cols">
			<FormField id="lr-lang" label={t('acct.lang.language')} hint={t('acct.lang.languageHint')}>
				<select
					id="lr-lang"
					class="input"
					value={i18n.locale}
					onchange={(e) => chooseLanguage(e.currentTarget.value)}
					aria-describedby={describedBy('lr-lang', 'hint', null)}
				>
					{#each LOCALES as l (l)}
						<option value={l} lang={l}>{LOCALE_NAME[l]}</option>
					{/each}
				</select>
			</FormField>
			<FormField id="lr-zone" label={t('acct.lang.timezone')} hint={t('acct.lang.timezoneHint')}>
				<select
					id="lr-zone"
					class="input"
					value={zone}
					disabled={busy}
					onchange={(e) => chooseZone(e.currentTarget.value)}
					aria-describedby={describedBy('lr-zone', 'hint', null)}
				>
					{#if !known.has(zone)}<option value={zone}>{zone}</option>{/if}
					{#each groups as g (g.area)}
						<optgroup label={g.area || t('acct.lang.other')}>
							{#each g.zones as z (z.id)}
								<option value={z.id}
									>{z.text}{z.id === here ? ` (${t('acct.lang.browser')})` : ''}</option
								>
							{/each}
						</optgroup>
					{/each}
				</select>
			</FormField>
		</div>
		{#if error}<p class="error small" role="alert">{error}</p>{/if}
	</section>
{/if}

<style>
	.cols {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 360px));
		gap: 0 24px;
	}
</style>
