<script lang="ts">
	import { i18n, t } from '$lib/i18n';
	import { countryName, countryOptions, flag, searchCountries } from '$lib/signup/countries';

	/* A searchable country picker (ARIA 1.2 combobox + listbox): type to
	   filter, arrows to move, Enter to pick, Escape to close. No dependency;
	   names come from the browser's Intl data in the UI language. */
	let {
		id,
		value = $bindable(''),
		invalid = false,
		describedby,
		onchange
	}: {
		id: string;
		value?: string;
		invalid?: boolean;
		describedby?: string;
		onchange?: (code: string) => void;
	} = $props();

	const listId = $derived(`${id}-list`);
	const options = $derived(countryOptions(i18n.locale));
	let query = $state('');
	let open = $state(false);
	let active = $state(0);
	let input: HTMLInputElement | undefined = $state();
	let list: HTMLUListElement | undefined = $state();

	const matches = $derived(searchCountries(options, query));
	const display = $derived(value ? countryName(value, i18n.locale) : '');

	function show() {
		open = true;
		query = '';
		const i = matches.findIndex((o) => o.code === value);
		active = i >= 0 ? i : 0;
		queueMicrotask(scrollActive);
	}

	function pick(code: string) {
		value = code;
		open = false;
		query = '';
		onchange?.(code);
	}

	function scrollActive() {
		list?.querySelector<HTMLElement>(`[data-index="${active}"]`)?.scrollIntoView({
			block: 'nearest'
		});
	}

	function onkeydown(e: KeyboardEvent) {
		if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
			e.preventDefault();
			if (!open) return show();
			const n = matches.length;
			if (n === 0) return;
			active = (active + (e.key === 'ArrowDown' ? 1 : -1) + n) % n;
			scrollActive();
		} else if (e.key === 'Home' && open) {
			e.preventDefault();
			active = 0;
			scrollActive();
		} else if (e.key === 'End' && open) {
			e.preventDefault();
			active = Math.max(0, matches.length - 1);
			scrollActive();
		} else if (e.key === 'Enter') {
			if (open && matches[active]) {
				e.preventDefault();
				pick(matches[active].code);
			}
		} else if (e.key === 'Escape') {
			if (open) {
				e.preventDefault();
				e.stopPropagation();
				open = false;
				query = '';
			}
		} else if (e.key === 'Tab') {
			open = false;
			query = '';
		}
	}

	function oninput(e: Event) {
		query = (e.currentTarget as HTMLInputElement).value;
		open = true;
		active = 0;
	}
</script>

<div class="country" class:open>
	<span class="flag" aria-hidden="true">{value ? flag(value) : ''}</span>
	<input
		bind:this={input}
		{id}
		class="input"
		type="text"
		role="combobox"
		autocomplete="off"
		spellcheck="false"
		aria-autocomplete="list"
		aria-expanded={open}
		aria-controls={listId}
		aria-activedescendant={open && matches[active]
			? `${id}-opt-${matches[active].code}`
			: undefined}
		aria-invalid={invalid}
		aria-describedby={describedby}
		placeholder={t('reg.countryChoose')}
		value={open ? query : display}
		onfocus={show}
		onclick={() => (open ? null : show())}
		onblur={() =>
			setTimeout(() => {
				// A blur that focus came straight back from (or a click into the
				// list) must not close it under the cursor.
				if (document.activeElement !== input) open = false;
			}, 120)}
		{oninput}
		{onkeydown}
	/>
	<svg class="chev" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"
		><path
			d="M4 6l4 4 4-4"
			fill="none"
			stroke="currentColor"
			stroke-width="1.6"
			stroke-linecap="round"
		/></svg
	>
	<!-- Pressing on the list (its scrollbar included) keeps focus in the input. -->
	<ul
		bind:this={list}
		id={listId}
		role="listbox"
		aria-label={t('reg.country')}
		hidden={!open}
		onmousedown={(e) => e.preventDefault()}
	>
		{#each matches as o, i (o.code)}
			<li
				id="{id}-opt-{o.code}"
				role="option"
				aria-selected={o.code === value}
				class:active={i === active}
				data-index={i}
				onmousedown={(e) => {
					e.preventDefault();
					pick(o.code);
				}}
				onmousemove={() => (active = i)}
			>
				<span class="flag" aria-hidden="true">{flag(o.code)}</span>
				<span class="name">{o.name}</span>
				{#if o.eu}<span class="eu" aria-label={t('reg.eu')}>{t('reg.eu')}</span>{/if}
			</li>
		{:else}
			<li class="none" role="option" aria-selected="false" aria-disabled="true">
				{t('reg.countryNone', { query })}
			</li>
		{/each}
	</ul>
</div>

<style>
	.country {
		position: relative;
	}
	.country > .input {
		padding-left: 38px;
		padding-right: 32px;
	}
	.country > .flag {
		position: absolute;
		left: 12px;
		top: 50%;
		transform: translateY(-50%);
		font-size: 16px;
		line-height: 1;
		pointer-events: none;
	}
	.chev {
		position: absolute;
		right: 12px;
		top: 50%;
		transform: translateY(-50%);
		color: var(--ink-2);
		pointer-events: none;
		transition: transform var(--dur-fast) var(--ease);
	}
	.open .chev {
		transform: translateY(-50%) rotate(180deg);
	}
	ul {
		position: absolute;
		z-index: 20;
		left: 0;
		right: 0;
		top: calc(100% + 4px);
		max-height: 260px;
		overflow-y: auto;
		margin: 0;
		padding: 4px;
		list-style: none;
		background: var(--surface);
		border: 1px solid var(--border);
		border-radius: var(--radius);
		box-shadow: var(--shadow-md);
	}
	li {
		display: flex;
		align-items: center;
		gap: 10px;
		height: 34px;
		padding: 0 10px;
		border-radius: var(--radius-sm);
		font-size: var(--text-sm);
		cursor: pointer;
	}
	li.active {
		background: var(--accent-tint);
	}
	li[aria-selected='true'] {
		font-weight: 600;
	}
	li.none {
		color: var(--ink-2);
		cursor: default;
	}
	.name {
		flex: 1;
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.eu {
		font-size: 11px;
		font-weight: 600;
		padding: 1px 6px;
		border-radius: var(--radius-pill);
		color: var(--accent-text);
		background: var(--accent-soft);
	}
</style>
