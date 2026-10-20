<script lang="ts">
	import { localHref } from '$lib/marketing/lang';
	import { t } from '$lib/i18n';

	const TOOLS = [
		{ id: 'radar', href: '/radar' },
		{ id: 'directory', href: '/crawlers' },
		{ id: 'gdpr', href: '/gdpr' },
		{ id: 'resources', href: '/resources' }
	] as const;
</script>

<ul class="tools">
	{#each TOOLS as tool (tool.id)}
		<li>
			<a class="panel tool" href={localHref(tool.href)}>
				<h3>{t(`pos.tool.${tool.id}.title`)}</h3>
				<p>{t(`pos.tool.${tool.id}.body`)}</p>
				<span class="go" aria-hidden="true">{t('pos.open')} &rarr;</span>
			</a>
		</li>
	{/each}
</ul>

<style>
	.tools {
		list-style: none;
		margin: 0;
		padding: 0;
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
		gap: 16px;
	}
	.tools li {
		display: flex;
	}
	.tool {
		display: flex;
		flex-direction: column;
		gap: 8px;
		width: 100%;
		padding: 22px;
		color: inherit;
		text-decoration: none;
		transition:
			box-shadow var(--dur) var(--ease),
			transform var(--dur) var(--ease),
			border-color var(--dur) var(--ease);
	}
	.tool:hover {
		transform: translateY(-3px);
		box-shadow: var(--shadow-md);
		border-color: var(--border-strong);
	}
	h3 {
		font-size: var(--text-md);
		font-weight: 600;
		margin: 0;
	}
	p {
		margin: 0;
		flex: 1;
		font-size: var(--text-sm);
		line-height: 1.55;
		color: var(--ink-2);
	}
	.go {
		font-size: var(--text-sm);
		font-weight: 600;
		color: var(--accent);
	}
	@media (prefers-reduced-motion: reduce) {
		.tool,
		.tool:hover {
			transform: none;
			transition: none;
		}
	}
</style>
