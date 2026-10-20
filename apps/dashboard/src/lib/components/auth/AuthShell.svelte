<script lang="ts">
	import type { Snippet } from 'svelte';
	import AuthPanel from './AuthPanel.svelte';

	/* Two columns: the form on the left, a calm product panel on the right
	   (DESIGN.md "Auth and onboarding"). `wide` gives the form more room
	   (onboarding's snippets). */
	let {
		variant = 'signin',
		wide = false,
		children
	}: {
		variant?: 'signin' | 'signup' | 'company' | 'setup';
		wide?: boolean;
		children: Snippet;
	} = $props();
</script>

<div class="auth-shell" class:wide>
	<div class="auth-form">
		{@render children()}
	</div>
	<AuthPanel {variant} />
</div>

<style>
	.auth-shell {
		display: grid;
		grid-template-columns: minmax(0, 1fr) minmax(0, 420px);
		gap: 48px;
		align-items: start;
		max-width: 1040px;
		margin: 0 auto;
		animation: fade-up 0.4s var(--ease) both;
	}
	.auth-shell.wide {
		max-width: 1120px;
		grid-template-columns: minmax(0, 1fr) minmax(0, 340px);
	}
	.auth-form {
		min-width: 0;
	}
</style>
