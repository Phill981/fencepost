<script lang="ts">
	/** Stand-in for the bank's 3-D Secure challenge Stripe shows for 4000 0025 0000 3155. */
	let {
		amount,
		busy = false,
		ondecide
	}: { amount: string; busy?: boolean; ondecide: (approve: boolean) => void } = $props();
</script>

<div class="scrim">
	<div class="dialog panel" role="dialog" aria-modal="true" aria-labelledby="tds-title">
		<p class="tag mono">TEST MODE – 3-D Secure</p>
		<h2 id="tds-title">Confirm this payment</h2>
		<p class="muted">
			Your bank asks you to confirm {amount}. In test mode no bank is involved: choose the outcome.
		</p>
		<div class="actions">
			<button class="btn" disabled={busy} onclick={() => ondecide(false)}
				>Fail authentication</button
			>
			<button class="btn btn-primary" disabled={busy} onclick={() => ondecide(true)}
				>Complete authentication</button
			>
		</div>
	</div>
</div>

<style>
	.scrim {
		position: fixed;
		inset: 0;
		background: var(--scrim);
		display: flex;
		align-items: center;
		justify-content: center;
		z-index: 50;
	}
	.dialog {
		width: 400px;
		padding: 20px;
		display: flex;
		flex-direction: column;
		gap: 10px;
	}
	.tag {
		color: var(--warn);
		font-size: var(--text-xs);
	}
	.actions {
		display: flex;
		justify-content: flex-end;
		gap: 8px;
		margin-top: 8px;
	}
</style>
