<script lang="ts">
	import ConfirmLine from '$lib/components/ConfirmLine.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import PublicReportPanel from '$lib/components/report/PublicReportPanel.svelte';
	import BenchmarkConsentPanel from '$lib/components/benchmarks/BenchmarkConsentPanel.svelte';
	import WhiteLabelPanel from '$lib/components/whitelabel/WhiteLabelPanel.svelte';
	import type { ApiToken, Member, OrgSettings, Role, Site } from '$lib/types';
	import {
		UNAVAILABLE as REGION_UNAVAILABLE,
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
	import { timeAgo } from '$lib/utils/format';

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
			loadError = errorText(e, 'Settings could not be loaded.');
			return;
		}
		const admin = atLeast(me.role, 'admin');
		const results = await Promise.allSettled([
			teamApi.members().then((m) => (members = m)),
			teamApi.org().then((o) => (org = o)),
			teamApi.sites().then((s) => (sites = s)),
			admin ? teamApi.invites().then((i) => (invites = i)) : Promise.resolve(),
			admin ? teamApi.tokens().then((t) => (tokens = t)) : Promise.resolve(),
			admin ? loadAudit(0) : Promise.resolve()
		]);
		const failed = results.find((r) => r.status === 'rejected') as
			PromiseRejectedResult | undefined;
		if (failed) loadError = errorText(failed.reason, 'Part of Settings could not be loaded.');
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
			orgError = errorText(e, 'Could not rename the organization.');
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
			memberError = errorText(e, 'Could not change the role.');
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
			memberError = errorText(e, 'Could not remove the member.');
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
			inviteNote = `Invite for ${invite.email} created. ${emailNote}`;
			inviteEmail = '';
			inviteRole = 'member';
			refreshAudit();
		} catch (e) {
			inviteError = errorText(e, 'Could not send the invite.');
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
			inviteNote = `New link for ${invite.email}; the previous link no longer works. ${emailNote}`;
			refreshAudit();
		} catch (e) {
			inviteError = errorText(e, 'Could not resend the invite.');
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
			inviteError = errorText(e, 'Could not revoke the invite.');
		}
	}

	const emailNote = hasControlPlane()
		? 'Email sending is off on this deployment: the message with the link is in the control-plane log.'
		: 'Demo mode: no email is sent.';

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
			tokenError = errorText(e, 'Could not create the token.');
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
		const t = revokingToken;
		revokingToken = null;
		if (!t) return;
		tokenError = '';
		try {
			await teamApi.revokeToken(t.id);
			tokens = tokens.filter((x) => x.id !== t.id);
			refreshAudit();
		} catch (e) {
			tokenError = errorText(e, 'Could not revoke the token.');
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
			siteError = errorText(e, 'Could not rename the site.');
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
			siteError = errorText(e, 'Could not delete the site.');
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
			regionError = e instanceof Error ? e.message : 'Could not change the data region.';
			regionChoice = region?.region ?? regionChoice;
		} finally {
			regionBusy = false;
		}
	}

	function expires(iso: string): string {
		const ms = Date.parse(iso) - Date.now();
		if (ms <= 0) return 'expired';
		const days = Math.ceil(ms / 86_400_000);
		return days === 1 ? 'in 1 day' : `in ${days} days`;
	}
</script>

<PageHeader title="Settings" showRange={false} />

<div class="content p-6 grid grid-cols-12 gap-4" style="align-content: start;">
	{#if loadError}
		<p class="col-span-12 error panel banner" role="alert">{loadError}</p>
	{/if}

	{#if me}
		<p class="col-span-12 muted whoami">
			{#if me.open}
				Open lab mode: no sign-in, you act as <span class="mono">owner</span>.
			{:else}
				Signed in as <span class="mono">{me.email ?? 'management token'}</span> ·
				<span class="mono">{me.role}</span> of {me.orgName}
			{/if}
		</p>
	{/if}

	<!-- Organization -->
	<section class="col-span-5 panel section">
		<h2>Organization</h2>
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
						aria-label="Organization name"
						bind:value={orgName}
						maxlength="200"
					/>
					<button class="btn btn-primary" disabled={orgBusy || !cleanName(orgName)}>Save</button>
					<button type="button" class="btn" onclick={() => (orgEditing = false)}>Cancel</button>
				</form>
			{:else}
				<div class="row">
					<span class="org-name">{org.orgName}</span>
					<button
						class="btn"
						disabled={!isAdmin}
						title={isAdmin ? undefined : needs('admin', 'rename the organization')}
						onclick={() => {
							orgName = org?.orgName ?? '';
							orgEditing = true;
							orgError = '';
						}}>Rename</button
					>
				</div>
				{#if !isAdmin}<p class="muted small">{needs('admin', 'rename the organization')}</p>{/if}
			{/if}
			{#if orgError}<p class="error small">{orgError}</p>{/if}
		{:else}
			<p class="muted">Loading…</p>
		{/if}
	</section>

	<!-- Data -->
	<section class="col-span-7 panel section">
		<h2>Data</h2>
		<div class="field region" id="data-region">
			<small>
				Data region of the selected site{#if region?.demo}<span class="demo mono">demo</span>{/if}
			</small>
			{#if !regionLoaded}
				<p class="muted">Loading…</p>
			{:else if region === null}
				<p class="muted">{REGION_UNAVAILABLE}</p>
			{:else}
				<select
					class="input"
					aria-label="Data region"
					bind:value={regionChoice}
					disabled={!region.editable || regionBusy}
				>
					{#each region.regions as r (r.id)}
						<option value={r.id} disabled={!r.available && r.id !== region.region}>
							{r.label} ({r.location}){r.available ? '' : ' — not available here'}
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
							confirmLabel="Change region"
							onconfirm={saveRegion}
							oncancel={() => {
								regionConfirming = false;
								regionChoice = region?.region ?? regionChoice;
							}}
						/>
					{:else}
						<button class="btn" disabled={regionBusy} onclick={() => (regionConfirming = true)}
							>Use {regionName(region, regionChoice)}…</button
						>
					{/if}
				{/if}
				{#if regionError}<p class="error small">{regionError}</p>{/if}
				<p class="muted small">
					New sites in this organization start in {regionName(region, region.orgDefault)}.
				</p>
			{/if}
		</div>
		{#if org}
			<p class="muted small">
				Raw traffic samples are kept for <span class="mono">{org.retentionDays}</span> days; aggregated
				counts for 2 years.
			</p>
		{/if}
	</section>

	<!-- Members -->
	<section class="col-span-12 panel section" aria-labelledby="settings-members">
		<div class="head">
			<h2 id="settings-members">Members</h2>
			<span class="muted">
				{#each ROLES as r (r)}<span class="role-hint"
						><span class="mono">{r}</span>: {ROLE_HINT[r]}</span
					>{/each}
			</span>
		</div>
		<div class="panel-inset">
			<table class="data">
				<thead><tr><th>Name</th><th>Email</th><th>Role</th><th></th></tr></thead>
				<tbody>
					{#each members as m (m.id)}
						{@const roleBlocks = Object.fromEntries(
							ROLES.map((r) => [r, roleChangeBlock(role, m, r, members)])
						)}
						{@const removeWhy = removeBlock(role, m, members)}
						<tr>
							<td
								>{m.name}{#if m.you}<span class="you mono">you</span>{/if}</td
							>
							<td class="mono">{m.email}</td>
							<td>
								<select
									class="input"
									aria-label={`Role of ${m.email}`}
									value={m.role}
									disabled={ROLES.every((r) => r === m.role || roleBlocks[r])}
									title={ROLES.filter((r) => r !== m.role)
										.map((r) => roleBlocks[r])
										.find(Boolean) ?? undefined}
									onchange={(e) => setRole(m, e.currentTarget.value as Role)}
								>
									{#each ROLES as r (r)}
										<option value={r} disabled={r !== m.role && !!roleBlocks[r]}>{r}</option>
									{/each}
								</select>
							</td>
							<td class="actions-cell">
								<button
									class="btn btn-danger"
									disabled={!!removeWhy}
									title={removeWhy ?? undefined}
									onclick={() => (removing = m)}>{m.you ? 'Leave' : 'Remove'}</button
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
						? `Leave ${org?.orgName ?? 'this organization'} — you lose access immediately.`
						: `Remove ${removing.email} — they lose access to every site of ${org?.orgName ?? 'this organization'} immediately.`}
					confirmLabel={removing.you ? 'Leave' : 'Remove member'}
					danger
					onconfirm={removeMember}
					oncancel={() => (removing = null)}
				/>
			</div>
		{/if}
		{#if memberError}<p class="error small" role="alert">{memberError}</p>{/if}
		{#if !isAdmin && me}
			<p class="muted small gap">{needs('admin', 'invite, change roles or remove members')}</p>
		{/if}

		<h3>Invite</h3>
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
				aria-label="Email to invite"
				bind:value={inviteEmail}
				disabled={!isAdmin}
			/>
			<select
				class="input"
				aria-label="Role for the invite"
				bind:value={inviteRole}
				disabled={!isAdmin}
			>
				{#each inviteRoles(role) as r (r)}<option value={r}>{r}</option>{/each}
				{#if !isAdmin}<option value="member">member</option>{/if}
			</select>
			<button
				class="btn btn-primary"
				disabled={!isAdmin || inviteBusy}
				title={isAdmin ? undefined : needs('admin', 'invite members')}>Send invite</button
			>
		</form>
		{#if inviteError}<p class="error small" role="alert">{inviteError}</p>{/if}
		{#if inviteNote}<p class="muted small">{inviteNote}</p>{/if}

		{#if isAdmin}
			{#if invites.length > 0}
				<div class="panel-inset gap">
					<table class="data">
						<thead
							><tr
								><th>Pending invite</th><th>Role</th><th>Invited by</th><th>Sent</th><th>Expires</th
								><th></th></tr
							></thead
						>
						<tbody>
							{#each invites as i (i.id)}
								<tr>
									<td class="mono">{i.email}</td>
									<td class="mono">{i.role}</td>
									<td class="mono">{i.invitedBy}</td>
									<td class="mono">{timeAgo(i.sentAt)}</td>
									<td class="mono" class:expired={i.status === 'expired'}
										>{i.status === 'expired' ? 'expired' : expires(i.expiresAt)}</td
									>
									<td class="actions-cell">
										<button
											class="btn"
											disabled={i.role === 'owner' && !isOwner}
											title={i.role === 'owner' && !isOwner
												? needs('owner', 'resend an owner invite')
												: undefined}
											onclick={() => resend(i)}>Resend</button
										>
										<button class="btn btn-danger" onclick={() => (revokingInvite = i)}
											>Revoke</button
										>
									</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			{:else}
				<p class="muted small gap">No pending invites.</p>
			{/if}
			{#if revokingInvite}
				<div class="gap">
					<ConfirmLine
						summary={`Revoke the invite for ${revokingInvite.email} — the link in their email stops working.`}
						confirmLabel="Revoke invite"
						danger
						onconfirm={revokeInvite}
						oncancel={() => (revokingInvite = null)}
					/>
				</div>
			{/if}
		{/if}
	</section>

	<!-- Sites -->
	<section class="col-span-12 panel section" aria-labelledby="settings-sites">
		<h2 id="settings-sites">Sites</h2>
		<div class="panel-inset">
			<table class="data">
				<thead
					><tr><th>Site</th><th>Domain</th><th>Region</th><th>Status</th><th>Id</th><th></th></tr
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
											aria-label="Site name"
											bind:value={siteName}
											maxlength="200"
										/>
										<button class="btn btn-primary" disabled={!cleanName(siteName)}>Save</button>
										<button type="button" class="btn" onclick={() => (renamingSite = null)}
											>Cancel</button
										>
									</form>
								{:else}
									<span class="mono">{s.name}</span>
								{/if}
							</td>
							<td class="mono">{s.domain || '—'}</td>
							<td class="mono">{s.dataRegion}</td>
							<td class="mono">{s.status}</td>
							<td class="mono muted-cell">{s.id}</td>
							<td class="actions-cell">
								<button
									class="btn"
									disabled={!isAdmin}
									title={isAdmin ? undefined : needs('admin', 'rename sites')}
									onclick={() => {
										renamingSite = s.id;
										siteName = s.name;
										siteError = '';
									}}>Rename</button
								>
								<button
									class="btn btn-danger"
									disabled={!isOwner}
									title={isOwner ? undefined : needs('owner', 'delete sites')}
									onclick={() => {
										deletingSite = s;
										deleteTyped = '';
										siteError = '';
									}}>Delete…</button
								>
							</td>
						</tr>
					{:else}
						<tr><td colspan="6" class="muted">No sites yet.</td></tr>
					{/each}
				</tbody>
			</table>
		</div>
		{#if deletingSite}
			<div class="panel-inset confirm-delete gap">
				<p>
					Deleting <span class="mono">{deletingSite.name}</span> removes its site keys (the SDK
					stops getting decisions), policies, allowlist, alert rules and destinations, alert history
					and saved views. Raw traffic samples age out within {org?.retentionDays ?? 30} days. This cannot
					be undone. Type the site name to confirm.
				</p>
				<div class="row">
					<input
						class="input mono"
						placeholder={deletingSite.name}
						aria-label="Type the site name to confirm"
						bind:value={deleteTyped}
					/>
					<button
						class="btn btn-danger"
						disabled={!confirmMatches(deleteTyped, deletingSite.name) || deleteBusy}
						onclick={deleteSite}>Delete site</button
					>
					<button class="btn" onclick={() => (deletingSite = null)}>Cancel</button>
				</div>
			</div>
		{/if}
		{#if siteError}<p class="error small" role="alert">{siteError}</p>{/if}
		{#if me && !isOwner}
			<p class="muted small gap">
				{isAdmin ? needs('owner', 'delete sites') : needs('admin', 'rename sites')}
			</p>
		{/if}
	</section>

	<!-- Management tokens -->
	<section class="col-span-12 panel section" aria-labelledby="settings-tokens">
		<h2 id="settings-tokens">Management API tokens</h2>
		{#if !isAdmin}
			<p class="muted">{needs('admin', 'see and create management tokens')}</p>
		{:else}
			<div class="panel-inset">
				<table class="data">
					<thead
						><tr
							><th>Name</th><th>Token</th><th>Created</th><th>Last used</th><th>Expires</th><th
							></th></tr
						></thead
					>
					<tbody>
						{#each tokens as t (t.id)}
							<tr>
								<td>{t.label}</td>
								<td class="mono">{t.prefix}</td>
								<td class="mono">{t.createdAt}</td>
								<td class="mono">{t.lastUsed ?? 'never'}</td>
								<td class="mono">{t.expiresAt ?? 'never'}</td>
								<td class="actions-cell">
									<button class="btn btn-danger" onclick={() => (revokingToken = t)}>Revoke</button>
								</td>
							</tr>
						{:else}
							<tr><td colspan="6" class="muted">No tokens yet.</td></tr>
						{/each}
					</tbody>
				</table>
			</div>
			{#if revokingToken}
				<div class="gap">
					<ConfirmLine
						summary={`Revoke the "${revokingToken.label}" token — anything still using it loses management-API access immediately.`}
						confirmLabel="Revoke"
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
					placeholder="token name (e.g. terraform)"
					aria-label="Token name"
					maxlength="200"
					bind:value={tokenLabel}
				/>
				<select class="input" aria-label="Token expiry" bind:value={tokenExpiry}>
					{#each EXPIRY_OPTIONS as o (o.label)}
						<option value={o.days}
							>{o.days === null ? 'Never expires' : `Expires in ${o.label}`}</option
						>
					{/each}
				</select>
				<button class="btn btn-primary" disabled={tokenBusy}>Create token</button>
			</form>
			<p class="muted small">
				Tokens act with admin rights in this organization{tokenExpiry === null
					? ' and never expire.'
					: `; this one would expire on ${expiryDate(tokenExpiry)}.`}
			</p>
			{#if tokenError}<p class="error small" role="alert">{tokenError}</p>{/if}
			{#if minted}
				<div class="panel-inset secret gap" role="status">
					<p>
						<strong>{minted.label}</strong> — copy the token now. It is shown once and cannot be recovered.
					</p>
					<div class="row">
						<code class="mono grow secret-value">{minted.secret}</code>
						<button class="btn" onclick={copySecret}>{copied ? 'Copied' : 'Copy'}</button>
						<button class="btn" onclick={() => (minted = null)}>Done</button>
					</div>
				</div>
			{/if}
		{/if}
	</section>

	<!-- Audit log -->
	<section class="col-span-12 panel section">
		<div class="head">
			<h2>Audit log</h2>
			{#if audit && isAdmin}
				<div class="row tight">
					<span class="muted mono">{pageLabel(audit)}</span>
					<button
						class="btn"
						disabled={audit.offset === 0}
						onclick={() => loadAudit(Math.max(0, (audit?.offset ?? 0) - AUDIT_PAGE))}>Newer</button
					>
					<button
						class="btn"
						disabled={audit.offset + audit.rows.length >= audit.total}
						onclick={() => loadAudit((audit?.offset ?? 0) + AUDIT_PAGE)}>Older</button
					>
				</div>
			{/if}
		</div>
		{#if !isAdmin}
			<p class="muted">{needs('admin', 'read the audit log')}</p>
		{:else if audit && audit.rows.length > 0}
			<div class="panel-inset">
				<table class="data">
					<thead
						><tr><th>When</th><th>Actor</th><th>Action</th><th>Target</th><th>Details</th></tr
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
			<p class="muted">Nothing recorded yet.</p>
		{/if}
	</section>

	<div class="col-span-12"><PublicReportPanel sites={siteList} /></div>

	<div class="col-span-12"><BenchmarkConsentPanel /></div>

	<div class="col-span-12"><WhiteLabelPanel /></div>

	<section class="col-span-12 panel section danger-zone">
		<h2>Delete organization</h2>
		<p class="muted">
			Deleting a whole organization is not self-serve yet: it needs the data purge and export
			tooling first. Delete individual sites above, or contact support to close the organization.
		</p>
	</section>
</div>

<style>
	.section {
		padding: var(--gutter);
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
	.you {
		margin-left: 6px;
		font-size: var(--text-xs);
		padding: 0 5px;
		border: 1px solid var(--rule);
		border-radius: var(--radius);
		color: var(--ink-2);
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
		padding: 4px 8px;
		background: var(--bg-panel);
		border: 1px solid var(--rule);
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
		margin-left: 6px;
		font-size: var(--text-xs);
		padding: 1px 6px;
		border: 1px dashed var(--rule);
		border-radius: var(--radius);
		color: var(--ink-2);
	}
	.danger-zone {
		border-color: var(--block);
	}
	.danger-zone h2 {
		color: var(--block);
	}
</style>
