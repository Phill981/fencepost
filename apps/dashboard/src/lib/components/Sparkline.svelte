<script lang="ts">
	import { t } from '$lib/i18n';
	import { fmtNum } from '$lib/utils/format';

	let {
		data,
		width = 96,
		height = 20,
		stroke = 'var(--ink-2)'
	}: { data: number[]; width?: number; height?: number; stroke?: string } = $props();

	const points = $derived.by(() => {
		if (data.length === 0) return '';
		const max = Math.max(...data, 1);
		const min = Math.min(...data, 0);
		const span = max - min || 1;
		const stepX = width / Math.max(data.length - 1, 1);
		return data
			.map(
				(v, i) =>
					`${(i * stepX).toFixed(1)},${(height - 2 - ((v - min) / span) * (height - 4)).toFixed(1)}`
			)
			.join(' ');
	});
</script>

<svg
	{width}
	{height}
	viewBox="0 0 {width} {height}"
	role="img"
	aria-label={data.length > 1
		? t('common.trendSummary', {
				n: data.length,
				from: fmtNum(data[0]),
				to: fmtNum(data[data.length - 1]),
				max: fmtNum(Math.max(...data))
			})
		: t('common.trendSparkline')}
>
	<polyline {points} fill="none" {stroke} stroke-width="1.25" stroke-linejoin="round" />
</svg>
