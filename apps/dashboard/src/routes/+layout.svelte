<script lang="ts">
	import '../app.css';
	import { beforeNavigate } from '$app/navigation';
	import { hostRedirect } from '$lib/hosts';

	let { children } = $props();

	// A client-side navigation to a page of the other host (a relative link, a
	// goto) becomes a full page load there, keeping the history entry.
	beforeNavigate((nav) => {
		if (!nav.to || nav.type === 'leave' || nav.type === 'popstate') return;
		const target = hostRedirect(nav.to.url);
		if (target) {
			nav.cancel();
			location.assign(target);
		}
	});
</script>

{@render children()}
