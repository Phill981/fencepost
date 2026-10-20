<!-- A quiet full-width divider reusing the verdict-color language:
     a thin stacked bar, decorative only. -->
<div class="strip" aria-hidden="true">
	<span style="flex: 46; background: var(--accent); opacity: 0.55;"></span>
	<span style="flex: 9; background: var(--warn); opacity: 0.55;"></span>
	<span style="flex: 27; background: var(--block); opacity: 0.5;"></span>
	<span style="flex: 8; background: var(--rule);"></span>
	<span style="flex: 14; background: var(--accent); opacity: 0.35;"></span>
	<span style="flex: 6; background: var(--block); opacity: 0.35;"></span>
</div>

<style>
	.strip {
		display: flex;
		height: 2px;
		width: 100%;
		opacity: 0.7;
	}
	.strip span {
		display: block;
	}
</style>
