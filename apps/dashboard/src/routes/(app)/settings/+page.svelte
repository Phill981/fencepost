<script lang="ts">
	import ConfirmLine from '$lib/components/ConfirmLine.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import PublicReportPanel from '$lib/components/report/PublicReportPanel.svelte';
	import BenchmarkConsentPanel from '$lib/components/benchmarks/BenchmarkConsentPanel.svelte';
	import WhiteLabelPanel from '$lib/components/whitelabel/WhiteLabelPanel.svelte';
	import ProfileSection from '$lib/components/settings/ProfileSection.svelte';
	import CompanySection from '$lib/components/settings/CompanySection.svelte';
	import MfaSection from '$lib/components/settings/MfaSection.svelte';
	import OrgMfaSection from '$lib/components/settings/OrgMfaSection.svelte';
	import IpPrefixPanel from '$lib/components/IpPrefixPanel.svelte';
	import { ownerDsrApi } from '$lib/api/dsr';
	import EmailSection from '$lib/components/settings/EmailSection.svelte';
	import SessionsSection from '$lib/components/settings/SessionsSection.svelte';
	import NotificationsSection from '$lib/components/settings/NotificationsSection.svelte';
	import LanguageSection from '$lib/components/settings/LanguageSection.svelte';
	import DataSection from '$lib/components/settings/DataSection.svelte';
	import SettingsNav from '$lib/components/settings/SettingsNav.svelte';
	import Toaster from '$lib/components/Toaster.svelte';
	import type { ApiToken, Member, OrgSettings, Role, Site } from '$lib/types';
	import {
		changeSummary,
		explanation,
		fetchSiteRegion,
		regionName,
		saveSiteRegion,
		type SiteRegion
	} from '$lib/api/region';
	import { errorText, hasControlPlane } from '$lib/api/request';
	import {
		EXPIRY_OPTIONS,
		ROLES,
		ROLE_HINT,
		ROLE_LABEL,
		atLeast,
		cleanName,
		confirmMatches,
		emailError,
		expiryDate,
		inviteRoles,
		needs,
		pageLabel,
		removeBlock,
		roleChangeBlock,
		summarizeDiff,
		teamApi,
		tokenLabelError,
		type AuditPage,
		type Invite,
		type Me,
		type OrgSite
	} from '$lib/api/team';
	import { fmtDate, timeAgo } from '$lib/utils/format';
	import { t } from '$lib/i18n';

	const AUDIT_PAGE = 25;

	let me = $state<Me | null>(null);
	let loadError = $state('');
	let members: Member[] = $state([]);
	let invites: Invite[] = $state([]);
	let tokens: ApiToken[] = $state([]);
	let org: OrgSettings | null = $state(null);
	let sites: OrgSite[] = $state([]);
	let audit: AuditPage | null = $state(null);

	const role: Role = $derived(me?.role ?? 'member');
	const isAdmin = $derived(atLeast(role, 'admin'));
	const isOwner = $derived(role === 'owner');
	// PublicReportPanel takes the switcher's shape.
	const siteList: Site[] = $derived(
		sites.map((s) => ({ id: s.id, name: s.name, domain: s.domain }))
	);

	async function load() {
		loadError = '';
		try {
			me = await teamApi.me();
		} catch (e) {
			loadError = errorText(e, t('settings.loadFailed'));
			return;
		}
		const admin = atLeast(me.role, 'admin');
		const results = await Promise.allSettled([
			teamApi.members().then((m) => (members = m)),
			teamApi.org().then((o) => (org = o)),
			teamApi.sites().then((s) => (sites = s)),
			admin ? teamApi.invites().then((i) => (invites = i)) : Promise.resolve(),
			admin ? teamApi.tokens().then((x) => (tokens = x)) : Promise.resolve(),
			admin ? loadAudit(0) : Promise.resolve()
		]);
		const failed = results.find((r) => r.status === 'rejected') as
			PromiseRejectedResult | undefined;
		if (failed) loadError = errorText(failed.reason, t('settings.partFailed'));
	}

	async function loadAudit(offset: number) {
		audit = await teamApi.audit(AUDIT_PAGE, offset);
	}

	async function refreshAudit() {
		if (isAdmin) await loadAudit(audit?.offset ?? 0).catch(() => {});
	}

	$effect(() => {
		load();
		fetchSiteRegion().then((r) => {
			region = r;
			regionChoice = r?.region ?? '';
			regionLoaded = true;
		});
	});

	/* --- Organization name ------------------------------------------------ */

	let orgName = $state('');
	let orgEditing = $state(false);
	let orgBusy = $state(false);
	let orgError = $state('');

	async function saveOrgName() {
		orgBusy = true;
		orgError = '';
		try {
			org = await teamApi.renameOrg(orgName);
			orgEditing = false;
			refreshAudit();
		} catch (e) {
			orgError = errorText(e, t('settings.renameFailed'));
		} finally {
			orgBusy = false;
		}
	}

	/* --- Members ------------------------------------------------------------ */

	let memberError = $state('');
	let removing: Member | null = $state(null);

	async function setRole(m: Member, next: Role) {
		memberError = '';
		try {
			const updated = await teamApi.changeRole(m.id, next);
			members = members.map((x) => (x.id === m.id ? { ...x, role: updated.role } : x));
			if (m.you) me = me ? { ...me, role: updated.role } : me;
			refreshAudit();
		} catch (e) {
			memberError = errorText(e, t('settings.roleFailed'));
			// Re-read so the select shows the stored role again.
			members = await teamApi.members().catch(() => members.map((x) => ({ ...x })));
		}
	}

	async function removeMember() {
		const m = removing;
		removing = null;
		if (!m) return;
		memberError = '';
		try {
			await teamApi.removeMember(m.id);
			members = members.filter((x) => x.id !== m.id);
			refreshAudit();
		} catch (e) {
			memberError = errorText(e, t('settings.removeFailed'));
		}
	}

	/* --- Invites ------------------------------------------------------------ */

	let inviteEmail = $state('');
	let inviteRole: Role = $state('member');
	let inviteBusy = $state(false);
	let inviteError = $state('');
	let inviteNote = $state('');
	let revokingInvite: Invite | null = $state(null);

	async function sendInvite() {
		inviteNote = '';
		inviteError = emailError(inviteEmail) ?? '';
		if (inviteError) return;
		inviteBusy = true;
		try {
			const invite = await teamApi.invite(inviteEmail, inviteRole);
			invites = [invite, ...invites];
			inviteNote = t('settings.inviteCreated', { email: invite.email, note: emailNote() });
			inviteEmail = '';
			inviteRole = 'member';
			refreshAudit();
		} catch (e) {
			inviteError = errorText(e, t('settings.inviteFailed'));
		} finally {
			inviteBusy = false;
		}
	}

	async function resend(invite: Invite) {
		inviteError = '';
		inviteNote = '';
		try {
			const fresh = await teamApi.resendInvite(invite.id);
			invites = invites.map((i) => (i.id === invite.id ? fresh : i));
			inviteNote = t('settings.newLink', { email: invite.email, note: emailNote() });
			refreshAudit();
		} catch (e) {
			inviteError = errorText(e, t('settings.resendFailed'));
		}
	}

	async function revokeInvite() {
		const invite = revokingInvite;
		revokingInvite = null;
		if (!invite) return;
		try {
			await teamApi.revokeInvite(invite.id);
			invites = invites.filter((i) => i.id !== invite.id);
			refreshAudit();
		} catch (e) {
			inviteError = errorText(e, t('settings.revokeInviteFailed'));
		}
	}

	const emailNote = () => (hasControlPlane() ? t('settings.emailOff') : t('settings.emailDemo'));

	/* --- Management tokens --------------------------------------------------- */

	let tokenLabel = $state('');
	let tokenExpiry: number | null = $state(90);
	let tokenBusy = $state(false);
	let tokenError = $state('');
	let minted: { label: string; secret: string } | null = $state(null);
	let copied = $state(false);
	let revokingToken: ApiToken | null = $state(null);

	async function createToken() {
		tokenError = tokenLabelError(tokenLabel, tokens) ?? '';
		if (tokenError) return;
		tokenBusy = true;
		copied = false;
		try {
			const result = await teamApi.createToken(tokenLabel, tokenExpiry);
			tokens = [...tokens, result.token];
			minted = { label: result.token.label, secret: result.secret };
			tokenLabel = '';
			refreshAudit();
		} catch (e) {
			tokenError = errorText(e, t('settings.tokenFailed'));
		} finally {
			tokenBusy = false;
		}
	}

	async function copySecret() {
		if (!minted) return;
		try {
			await navigator.clipboard.writeText(minted.secret);
			copied = true;
		} catch {
			copied = false;
		}
	}

	async function revokeToken() {
		const tok = revokingToken;
		revokingToken = null;
		if (!tok) return;
		tokenError = '';
		try {
			await teamApi.revokeToken(tok.id);
			tokens = tokens.filter((x) => x.id !== tok.id);
			refreshAudit();
		} catch (e) {
			tokenError = errorText(e, t('settings.revokeTokenFailed'));
		}
	}

	/* --- Sites --------------------------------------------------------------- */

	let renamingSite: string | null = $state(null);
	let siteName = $state('');
	let siteError = $state('');
	let deletingSite: OrgSite | null = $state(null);
	let deleteTyped = $state('');
	let deleteBusy = $state(false);

	async function saveSiteName(s: OrgSite) {
		siteError = '';
		try {
			const updated = await teamApi.renameSite(s.id, siteName);
			sites = sites.map((x) => (x.id === s.id ? updated : x));
			renamingSite = null;
			refreshAudit();
		} catch (e) {
			siteError = errorText(e, t('settings.siteRenameFailed'));
		}
	}

	async function deleteSite() {
		const s = deletingSite;
		if (!s) return;
		deleteBusy = true;
		siteError = '';
		try {
			await teamApi.deleteSite(s.id, deleteTyped);
			sites = sites.filter((x) => x.id !== s.id);
			deletingSite = null;
			deleteTyped = '';
			refreshAudit();
		} catch (e) {
			siteError = errorText(e, t('settings.siteDeleteFailed'));
		} finally {
			deleteBusy = false;
		}
	}

	/* --- Data region (selected site) ------------------------------------------- */

	let region: SiteRegion | null = $state(null);
	let regionLoaded = $state(false);
	let regionChoice = $state('');
	let regionConfirming = $state(false);
	let regionBusy = $state(false);
	let regionError = $state('');

	async function saveRegion() {
		regionBusy = true;
		regionError = '';
		regionConfirming = false;
		try {
			region = await saveSiteRegion(regionChoice);
			regionChoice = region.region;
		} catch (e) {
			regionError = e instanceof Error ? e.message : t('settings.regionFailed');
			regionChoice = region?.region ?? regionChoice;
		} finally {
			regionBusy = false;
		}
	}

	function expires(iso: string): string {
		const ms = Date.parse(iso) - Date.now();
		if (ms <= 0) return t('settings.expired');
		return t('settings.inDays', { count: Math.ceil(ms / 86_400_000) });
	}
</script>

<PageHeader title={t('settings.title')} showRange={false} />

<div class="content p-6 settings-shell">
	<SettingsNav />
	<div class="settings-main grid grid-cols-12 gap-4">
		{#if loadError}
			<p class="col-span-12 error panel banner" role="alert">{loadError}</p>
		{/if}

		{#if me}
			<p class="col-span-12 muted whoami">
				{t('settings.signedInAs')}
				<span class="mono">{me.email ?? t('settings.mgmtToken')}</span> ·
				<span class="mono">{ROLE_LABEL[me.role]}</span>
				{t('settings.roleOf', { org: me.orgName })}
			</p>
		{/if}

		<h2 class="col-span-12 group-title">{t('acct.nav.account')}</h2>
		<ProfileSection />
		<EmailSection />
		<MfaSection />
		<SessionsSection />
		<NotificationsSection />
		<LanguageSection />
		<DataSection />

		<h2 class="col-span-12 group-title">{t('acct.nav.org')}</h2>
		<CompanySection orgId={me?.orgId ?? null} />

		<!-- Organization -->
		<section class="col-span-5 panel section anchor" id="organization">
			<h2>{t('settings.org')}</h2>
			{#if org}
				{#if orgEditing}
					<form
						class="row"
						onsubmit={(e) => {
							e.preventDefault();
							saveOrgName();
						}}
					>
						<input
							class="input grow"
							aria-label={t('settings.orgName')}
							bind:value={orgName}
							maxlength="200"
						/>
						<button class="btn btn-primary" disabled={orgBusy || !cleanName(orgName)}
							>{t('common.save')}</button
						>
						<button type="button" class="btn" onclick={() => (orgEditing = false)}
							>{t('common.cancel')}</button
						>
					</form>
				{:else}
					<div class="row">
						<span class="org-name">{org.orgName}</span>
						<button
							class="btn"
							disabled={!isAdmin}
							title={isAdmin ? undefined : needs('admin', 'renameOrg')}
							onclick={() => {
								orgName = org?.orgName ?? '';
								orgEditing = true;
								orgError = '';
							}}>{t('settings.rename')}</button
						>
					</div>
					{#if !isAdmin}<p class="muted small">{needs('admin', 'renameOrg')}</p>{/if}
				{/if}
				{#if orgError}<p class="error small" role="alert">{orgError}</p>{/if}
			{:else}
				<p class="muted" role="status">{t('common.loading')}</p>
			{/if}
		</section>

		<!-- Data -->
		<section class="col-span-7 panel section">
			<h2>{t('settings.data')}</h2>
			<div class="field region" id="data-region">
				<small>
					{t('settings.regionOfSite')}{#if region?.demo}<span class="demo mono"
							>{t('settings.demo')}</span
						>{/if}
				</small>
				{#if !regionLoaded}
					<p class="muted" role="status">{t('common.loading')}</p>
				{:else if region === null}
					<p class="muted">{t('region.unavailable')}</p>
				{:else}
					<select
						class="input"
						aria-label={t('settings.dataRegion')}
						bind:value={regionChoice}
						disabled={!region.editable || regionBusy}
					>
						{#each region.regions as r (r.id)}
							<option value={r.id} disabled={!r.available && r.id !== region.region}>
								{r.label} ({r.location}){r.available ? '' : t('settings.notAvailableHere')}
							</option>
						{/each}
					</select>
					<p class="muted small">{explanation(region)}</p>
					{#if !region.editable && region.lockedReason}
						<p class="muted small">{region.lockedReason}</p>
					{/if}
					{#if region.editable && regionChoice !== region.region}
						{#if regionConfirming}
							<ConfirmLine
								summary={changeSummary(region, regionChoice)}
								confirmLabel={t('settings.changeRegion')}
								onconfirm={saveRegion}
								oncancel={() => {
									regionConfirming = false;
									regionChoice = region?.region ?? regionChoice;
								}}
							/>
						{:else}
							<button class="btn" disabled={regionBusy} onclick={() => (regionConfirming = true)}
								>{t('settings.useRegion', { region: regionName(region, regionChoice) })}</button
							>
						{/if}
					{/if}
					{#if regionError}<p class="error small" role="alert">{regionError}</p>{/if}
					<p class="muted small">
						{t('settings.newSitesStart', { region: regionName(region, region.orgDefault) })}
					</p>
				{/if}
			</div>
			{#if org}
				<p class="muted small">
					{t('settings.retention1')} <span class="mono">{org.retentionDays}</span>
					{t('settings.retention2')}
				</p>
			{/if}
		</section>

		<OrgMfaSection
			{org}
			{members}
			{isOwner}
			onchange={(o) => {
				org = o;
				refreshAudit();
			}}
		/>

		<!-- Members -->
		<section
			class="col-span-12 panel section anchor"
			id="members"
			aria-labelledby="settings-members"
			data-tour="settings-members"
		>
			<div class="head">
				<h2 id="settings-members">{t('settings.members')}</h2>
				<span class="muted" role="note" aria-label={t('settings.roles')}>
					{#each ROLES as r (r)}<span class="role-hint"
							><span class="mono">{ROLE_LABEL[r]}</span>: {ROLE_HINT[r]}</span
						>{/each}
				</span>
			</div>
			<div class="panel-inset">
				<table class="data">
					<thead
						><tr
							><th>{t('settings.name')}</th><th>{t('settings.email')}</th><th
								>{t('settings.role')}</th
							><th>{t('orgmfa.column')}</th><th
								><span class="sr-only">{t('settings.actions')}</span></th
							></tr
						></thead
					>
					<tbody>
						{#each members as m (m.id)}
							{@const roleBlocks = Object.fromEntries(
								ROLES.map((r) => [r, roleChangeBlock(role, m, r, members)])
							)}
							{@const removeWhy = removeBlock(role, m, members)}
							<tr>
								<td
									>{m.name}{#if m.you}<span class="you mono">{t('settings.you')}</span>{/if}</td
								>
								<td class="mono">{m.email}</td>
								<td>
									<select
										class="input"
										aria-label={t('settings.roleOfMember', { email: m.email })}
										value={m.role}
										disabled={ROLES.every((r) => r === m.role || roleBlocks[r])}
										title={ROLES.filter((r) => r !== m.role)
											.map((r) => roleBlocks[r])
											.find(Boolean) ?? undefined}
										onchange={(e) => setRole(m, e.currentTarget.value as Role)}
									>
										{#each ROLES as r (r)}
											<option value={r} disabled={r !== m.role && !!roleBlocks[r]}
												>{ROLE_LABEL[r]}</option
											>
										{/each}
									</select>
								</td>
								<td class="mono" data-testid="member-mfa">
									{#if m.mfaEnabled === undefined}—{:else if m.mfaEnabled}<span class="mfa-on"
											>{t('orgmfa.memberOn')}</span
										>{:else}<span class="mfa-off">{t('orgmfa.memberOff')}</span>{/if}
								</td>
								<td class="actions-cell">
									<button
										class="btn btn-danger"
										disabled={!!removeWhy}
										title={removeWhy ?? undefined}
										aria-label={m.you
											? undefined
											: t('settings.removeMemberAria', { email: m.email })}
										onclick={() => (removing = m)}
										>{m.you ? t('settings.leave') : t('settings.remove')}</button
									>
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
			{#if removing}
				<div class="gap">
					<ConfirmLine
						summary={removing.you
							? t('settings.leaveSummary', { org: org?.orgName ?? t('settings.thisOrg') })
							: t('settings.removeSummary', {
									email: removing.email,
									org: org?.orgName ?? t('settings.thisOrg')
								})}
						confirmLabel={removing.you ? t('settings.leave') : t('settings.removeMember')}
						danger
						onconfirm={removeMember}
						oncancel={() => (removing = null)}
					/>
				</div>
			{/if}
			{#if memberError}<p class="error small" role="alert">{memberError}</p>{/if}
			{#if !isAdmin && me}
				<p class="muted small gap">{needs('admin', 'manageMembers')}</p>
			{/if}

			<h3>{t('settings.invite')}</h3>
			<form
				class="row"
				onsubmit={(e) => {
					e.preventDefault();
					sendInvite();
				}}
			>
				<input
					class="input invite-email"
					type="email"
					placeholder="teammate@company.com"
					aria-label={t('settings.inviteEmail')}
					bind:value={inviteEmail}
					disabled={!isAdmin}
				/>
				<select
					class="input"
					aria-label={t('settings.inviteRole')}
					bind:value={inviteRole}
					disabled={!isAdmin}
				>
					{#each inviteRoles(role) as r (r)}<option value={r}>{ROLE_LABEL[r]}</option>{/each}
					{#if !isAdmin}<option value="member">{ROLE_LABEL.member}</option>{/if}
				</select>
				<button
					class="btn btn-primary"
					disabled={!isAdmin || inviteBusy}
					title={isAdmin ? undefined : needs('admin', 'inviteMembers')}
					>{t('settings.sendInvite')}</button
				>
			</form>
			{#if inviteError}<p class="error small" role="alert">{inviteError}</p>{/if}
			<p class="muted small" role="status">{inviteNote}</p>

			{#if isAdmin}
				{#if invites.length > 0}
					<div class="panel-inset gap">
						<table class="data">
							<thead
								><tr
									><th>{t('settings.pendingInvite')}</th><th>{t('settings.role')}</th><th
										>{t('settings.invitedBy')}</th
									><th>{t('settings.sent')}</th><th>{t('settings.expires')}</th><th
										><span class="sr-only">{t('settings.actions')}</span></th
									></tr
								></thead
							>
							<tbody>
								{#each invites as i (i.id)}
									<tr>
										<td class="mono">{i.email}</td>
										<td class="mono">{ROLE_LABEL[i.role]}</td>
										<td class="mono">{i.invitedBy}</td>
										<td class="mono">{timeAgo(i.sentAt)}</td>
										<td class="mono" class:expired={i.status === 'expired'}
											>{i.status === 'expired' ? t('settings.expired') : expires(i.expiresAt)}</td
										>
										<td class="actions-cell">
											<button
												class="btn"
												disabled={i.role === 'owner' && !isOwner}
												title={i.role === 'owner' && !isOwner
													? needs('owner', 'resendOwner')
													: undefined}
												aria-label={t('settings.resendFor', { email: i.email })}
												onclick={() => resend(i)}>{t('settings.resend')}</button
											>
											<button
												class="btn btn-danger"
												aria-label={t('settings.revokeFor', { email: i.email })}
												onclick={() => (revokingInvite = i)}>{t('settings.revoke')}</button
											>
										</td>
									</tr>
								{/each}
							</tbody>
						</table>
					</div>
				{:else}
					<p class="muted small gap">{t('settings.noInvites')}</p>
				{/if}
				{#if revokingInvite}
					<div class="gap">
						<ConfirmLine
							summary={t('settings.revokeInviteSummary', { email: revokingInvite.email })}
							confirmLabel={t('settings.revokeInvite')}
							danger
							onconfirm={revokeInvite}
							oncancel={() => (revokingInvite = null)}
						/>
					</div>
				{/if}
			{/if}
		</section>

		<!-- Sites -->
		<section class="col-span-12 panel section anchor" id="sites" aria-labelledby="settings-sites">
			<h2 id="settings-sites">{t('settings.sites')}</h2>
			<div class="panel-inset">
				<table class="data">
					<thead
						><tr
							><th>{t('settings.site')}</th><th>{t('settings.domain')}</th><th
								>{t('settings.region')}</th
							><th>{t('settings.status')}</th><th>{t('settings.id')}</th><th
								><span class="sr-only">{t('settings.actions')}</span></th
							></tr
						></thead
					>
					<tbody>
						{#each sites as s (s.id)}
							<tr>
								<td>
									{#if renamingSite === s.id}
										<form
											class="row tight"
											onsubmit={(e) => {
												e.preventDefault();
												saveSiteName(s);
											}}
										>
											<input
												class="input"
												aria-label={t('settings.siteName')}
												bind:value={siteName}
												maxlength="200"
											/>
											<button class="btn btn-primary" disabled={!cleanName(siteName)}
												>{t('common.save')}</button
											>
											<button type="button" class="btn" onclick={() => (renamingSite = null)}
												>{t('common.cancel')}</button
											>
										</form>
									{:else}
										<span class="mono">{s.name}</span>
									{/if}
								</td>
								<td class="mono">{s.domain || '—'}</td>
								<td class="mono">{s.dataRegion}</td>
								<td class="mono"
									>{s.status === 'active' || s.status === 'suspended'
										? t(`settings.site.${s.status}`)
										: s.status}</td
								>
								<td class="mono muted-cell">{s.id}</td>
								<td class="actions-cell">
									<button
										class="btn"
										disabled={!isAdmin}
										title={isAdmin ? undefined : needs('admin', 'renameSites')}
										onclick={() => {
											renamingSite = s.id;
											siteName = s.name;
											siteError = '';
										}}>{t('settings.rename')}</button
									>
									<button
										class="btn btn-danger"
										disabled={!isOwner}
										title={isOwner ? undefined : needs('owner', 'deleteSites')}
										onclick={() => {
											deletingSite = s;
											deleteTyped = '';
											siteError = '';
										}}>{t('settings.deleteEllipsis')}</button
									>
								</td>
							</tr>
						{:else}
							<tr><td colspan="6" class="muted">{t('settings.noSites')}</td></tr>
						{/each}
					</tbody>
				</table>
			</div>
			{#if deletingSite}
				<div class="panel-inset confirm-delete gap">
					<p>
						{t('settings.deleting1')} <span class="mono">{deletingSite.name}</span>
						{t('settings.deleting2', { days: org?.retentionDays ?? 30 })}
					</p>
					<div class="row">
						<input
							class="input mono"
							placeholder={deletingSite.name}
							aria-label={t('settings.typeToConfirm')}
							bind:value={deleteTyped}
						/>
						<button
							class="btn btn-danger"
							disabled={!confirmMatches(deleteTyped, deletingSite.name) || deleteBusy}
							onclick={deleteSite}>{t('settings.deleteSite')}</button
						>
						<button class="btn" onclick={() => (deletingSite = null)}>{t('common.cancel')}</button>
					</div>
				</div>
			{/if}
			{#if siteError}<p class="error small" role="alert">{siteError}</p>{/if}
			{#if me && !isOwner}
				<p class="muted small gap">
					{isAdmin ? needs('owner', 'deleteSites') : needs('admin', 'renameSites')}
				</p>
			{/if}
		</section>

		<!-- Data-subject requests by IP prefix -->
		<section
			class="col-span-12 panel section anchor"
			id="data-requests"
			aria-labelledby="settings-data-requests"
		>
			<h2 id="settings-data-requests">{t('dsr.title')}</h2>
			{#if isOwner && me?.orgId}
				<IpPrefixPanel api={ownerDsrApi(me.orgId)} sites={siteList} />
			{:else if me}
				<p class="muted small">{t('dsr.ownersOnly')}</p>
			{/if}
		</section>

		<!-- Management tokens -->
		<section class="col-span-12 panel section anchor" id="tokens" aria-labelledby="settings-tokens">
			<h2 id="settings-tokens">{t('settings.tokens')}</h2>
			{#if !isAdmin}
				<p class="muted">{needs('admin', 'tokens')}</p>
			{:else}
				<div class="panel-inset">
					<table class="data">
						<thead
							><tr
								><th>{t('settings.name')}</th><th>{t('settings.token')}</th><th
									>{t('settings.created')}</th
								><th>{t('settings.lastUsed')}</th><th>{t('settings.expires')}</th><th
									><span class="sr-only">{t('settings.actions')}</span></th
								></tr
							></thead
						>
						<tbody>
							{#each tokens as tok (tok.id)}
								<tr>
									<td>{tok.label}</td>
									<td class="mono">{tok.prefix}</td>
									<td class="mono">{tok.createdAt}</td>
									<td class="mono">{tok.lastUsed ?? t('settings.never')}</td>
									<td class="mono">{tok.expiresAt ?? t('settings.never')}</td>
									<td class="actions-cell">
										<button
											class="btn btn-danger"
											aria-label={t('settings.revokeTokenAria', { label: tok.label })}
											onclick={() => (revokingToken = tok)}>{t('settings.revoke')}</button
										>
									</td>
								</tr>
							{:else}
								<tr><td colspan="6" class="muted">{t('settings.noTokens')}</td></tr>
							{/each}
						</tbody>
					</table>
				</div>
				{#if revokingToken}
					<div class="gap">
						<ConfirmLine
							summary={t('settings.revokeTokenSummary', { label: revokingToken.label })}
							confirmLabel={t('settings.revoke')}
							danger
							onconfirm={revokeToken}
							oncancel={() => (revokingToken = null)}
						/>
					</div>
				{/if}
				<form
					class="row gap"
					onsubmit={(e) => {
						e.preventDefault();
						createToken();
					}}
				>
					<input
						class="input grow"
						placeholder={t('settings.tokenPlaceholder')}
						aria-label={t('settings.tokenName')}
						maxlength="200"
						bind:value={tokenLabel}
					/>
					<select class="input" aria-label={t('settings.tokenExpiry')} bind:value={tokenExpiry}>
						{#each EXPIRY_OPTIONS as o (o.label)}
							<option value={o.days}
								>{o.days === null
									? t('settings.neverExpires')
									: t('settings.expiresIn', { label: o.label })}</option
							>
						{/each}
					</select>
					<button class="btn btn-primary" disabled={tokenBusy}>{t('settings.createToken')}</button>
				</form>
				<p class="muted small">
					{tokenExpiry === null
						? t('settings.tokenRightsNever')
						: t('settings.tokenRights', { date: fmtDate(expiryDate(tokenExpiry) ?? '') })}
				</p>
				{#if tokenError}<p class="error small" role="alert">{tokenError}</p>{/if}
				{#if minted}
					<div class="panel-inset secret gap" role="status">
						<p>
							<strong>{minted.label}</strong>
							{t('settings.copyNow')}
						</p>
						<div class="row">
							<code class="mono grow secret-value">{minted.secret}</code>
							<button class="btn" aria-label={t('settings.copyToken')} onclick={copySecret}
								>{copied ? t('common.copied') : t('common.copy')}</button
							>
							<button class="btn" onclick={() => (minted = null)}>{t('common.done')}</button>
						</div>
					</div>
				{/if}
			{/if}
		</section>

		<!-- Audit log -->
		<section class="col-span-12 panel section anchor" id="audit">
			<div class="head">
				<h2 id="settings-audit">{t('settings.audit')}</h2>
				{#if audit && isAdmin}
					<div class="row tight" role="group" aria-label={t('settings.auditPages')}>
						<span class="muted mono">{pageLabel(audit)}</span>
						<button
							class="btn"
							disabled={audit.offset === 0}
							onclick={() => loadAudit(Math.max(0, (audit?.offset ?? 0) - AUDIT_PAGE))}
							>{t('settings.newer')}</button
						>
						<button
							class="btn"
							disabled={audit.offset + audit.rows.length >= audit.total}
							onclick={() => loadAudit((audit?.offset ?? 0) + AUDIT_PAGE)}
							>{t('settings.older')}</button
						>
					</div>
				{/if}
			</div>
			{#if !isAdmin}
				<p class="muted">{needs('admin', 'readAudit')}</p>
			{:else if audit && audit.rows.length > 0}
				<div class="panel-inset">
					<table class="data">
						<thead
							><tr
								><th>{t('settings.when')}</th><th>{t('settings.actor')}</th><th
									>{t('settings.action')}</th
								><th>{t('settings.target')}</th><th>{t('settings.details')}</th></tr
							></thead
						>
						<tbody>
							{#each audit.rows as r (r.id)}
								<tr>
									<td class="mono" title={r.at}>{timeAgo(r.at)}</td>
									<td class="mono">{r.actor}</td>
									<td class="mono">{r.action}</td>
									<td class="mono">{r.target}</td>
									<td class="details">{summarizeDiff(r.diff)}</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			{:else}
				<p class="muted">{t('settings.nothingRecorded')}</p>
			{/if}
		</section>

		<div class="col-span-12 anchor" id="sharing"><PublicReportPanel sites={siteList} /></div>

		<div class="col-span-12"><BenchmarkConsentPanel /></div>

		<div class="col-span-12"><WhiteLabelPanel /></div>

		<section class="col-span-12 panel section danger-zone">
			<h2>{t('settings.deleteOrg')}</h2>
			<p class="muted">{t('settings.deleteOrgBody')}</p>
		</section>
	</div>
</div>
<Toaster />

<style>
	.settings-shell {
		display: flex;
		align-items: flex-start;
		gap: 28px;
	}
	.settings-main {
		flex: 1;
		min-width: 0;
		align-content: start;
	}
	.group-title {
		margin: 12px 0 -6px;
		font-size: var(--text-xl);
		letter-spacing: -0.015em;
	}
	.group-title:first-of-type {
		margin-top: 0;
	}
	.anchor {
		scroll-margin-top: 76px;
	}
	.section h2 {
		margin-bottom: 12px;
	}
	h3 {
		font-size: var(--text-sm);
		font-weight: 600;
		margin: 16px 0 8px;
	}
	.head {
		display: flex;
		align-items: baseline;
		justify-content: space-between;
		gap: var(--gutter);
	}
	.row {
		display: flex;
		gap: 8px;
		align-items: center;
	}
	.row.tight {
		gap: 6px;
	}
	.grow {
		flex: 1;
		min-width: 0;
	}
	.gap {
		margin-top: 8px;
	}
	.field {
		display: flex;
		flex-direction: column;
		gap: 2px;
		margin-bottom: 12px;
	}
	.field.region {
		gap: 6px;
	}
	.field.region select {
		max-width: 280px;
	}
	.org-name {
		font-weight: 600;
	}
	.whoami {
		margin-bottom: -4px;
	}
	.banner {
		padding: 8px 12px;
	}
	.role-hint + .role-hint::before {
		content: ' · ';
	}
	.mfa-on {
		color: var(--accent-text);
	}
	.mfa-off {
		color: var(--warn-text);
	}
	.you {
		display: inline-flex;
		align-items: center;
		height: 18px;
		margin-left: 6px;
		padding: 0 7px;
		font-size: 11px;
		font-weight: 600;
		color: var(--accent-text);
		background: var(--accent-tint);
		border-radius: var(--radius-pill);
	}
	.actions-cell {
		text-align: right;
		width: 1%;
	}
	.actions-cell .btn + .btn {
		margin-left: 6px;
	}
	.muted-cell {
		color: var(--ink-2);
	}
	.invite-email {
		width: 280px;
	}
	.expired {
		color: var(--warn);
	}
	.details {
		white-space: normal;
		color: var(--ink-2);
		font-size: var(--text-xs);
	}
	.secret,
	.confirm-delete {
		padding: 10px 12px;
		display: flex;
		flex-direction: column;
		gap: 8px;
		font-size: var(--text-sm);
	}
	.secret {
		border-color: var(--accent);
	}
	.confirm-delete {
		border-color: var(--block);
	}
	.secret-value {
		padding: 8px 12px;
		background: var(--bg-panel);
		border-radius: var(--radius);
		overflow-x: auto;
		white-space: nowrap;
		user-select: all;
	}
	.small {
		font-size: var(--text-xs);
	}
	.error {
		color: var(--block);
	}
	.demo {
		display: inline-flex;
		align-items: center;
		height: 18px;
		padding: 0 7px;
		font-size: 11px;
		font-weight: 600;
		font-family: var(--font-ui);
		color: var(--ink-2);
		background: var(--ink-soft);
		border-radius: var(--radius-pill);
		vertical-align: middle;
	}
	.danger-zone {
		border-color: color-mix(in srgb, var(--block) 40%, transparent);
	}
	.danger-zone h2 {
		color: var(--block);
	}
</style>
