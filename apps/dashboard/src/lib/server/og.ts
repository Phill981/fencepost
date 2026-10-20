/**
 * Renders an OG image card (1200×630 PNG) at build time: satori lays the
 * card out as SVG, resvg (WASM, no system libraries) rasterizes it. Colours
 * are the light theme tokens (src/lib/styles/tokens.css), the logo is the
 * brand lockup ($lib/brand), the font is Inter as on the site.
 */
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { initWasm, Resvg } from '@resvg/resvg-wasm';
import satori from 'satori';
import lockup from '$lib/brand/lockup.svg?raw';
import type { OgCard } from '$lib/marketing/og';

export const OG_WIDTH = 1200;
export const OG_HEIGHT = 630;

// Light theme tokens.
const BG = '#f6f4ef';
const SURFACE = '#ffffff';
const INK = '#2b2b2b';
const INK_2 = '#5a5a57';
const ACCENT_TEXT = '#4a5a49';
const ACCENT_SOFT = '#eff1ee';
const BORDER = 'rgba(43, 43, 43, 0.09)';

type Node = { type: string; props: Record<string, unknown> };
const el = (
	type: string,
	style: Record<string, unknown>,
	...children: (Node | string)[]
): Node => ({
	type,
	props: { style, children: children.length === 1 ? children[0] : children }
});

const require = createRequire(import.meta.url);

let ready: Promise<
	{ name: string; data: Buffer; weight: 400 | 500 | 600; style: 'normal' }[]
> | null = null;

function setup() {
	ready ??= (async () => {
		await initWasm(readFileSync(require.resolve('@resvg/resvg-wasm/index_bg.wasm')));
		return ([400, 500, 600] as const).map((weight) => ({
			name: 'Inter',
			data: readFileSync(
				require.resolve(`@fontsource/inter/files/inter-latin-${weight}-normal.woff`)
			),
			weight,
			style: 'normal' as const
		}));
	})();
	return ready;
}

/** Cut at a word boundary so the text fits the card. */
export function clip(text: string, max: number): string {
	if (text.length <= max) return text;
	const cut = text.slice(0, max - 1);
	const space = cut.lastIndexOf(' ');
	return `${(space > max * 0.6 ? cut.slice(0, space) : cut).replace(/[\s,.;:–—-]+$/, '')}…`;
}

function titleSize(title: string): number {
	if (title.length <= 28) return 76;
	if (title.length <= 48) return 64;
	return 54;
}

export function cardTree(card: OgCard): Node {
	const logo: Node = {
		type: 'img',
		props: {
			src: `data:image/svg+xml;base64,${Buffer.from(lockup).toString('base64')}`,
			width: 206,
			height: 40
		}
	};
	const title = clip(card.title, 90);
	return el(
		'div',
		{
			width: OG_WIDTH,
			height: OG_HEIGHT,
			display: 'flex',
			flexDirection: 'column',
			padding: 56,
			background: BG,
			backgroundImage:
				'radial-gradient(circle at 12% 0%, rgba(92, 109, 91, 0.24), rgba(246, 244, 239, 0) 55%), radial-gradient(circle at 92% 8%, rgba(166, 106, 44, 0.14), rgba(246, 244, 239, 0) 45%)',
			fontFamily: 'Inter',
			color: INK
		},
		el('div', { display: 'flex', paddingLeft: 8, marginBottom: 36 }, logo),
		el(
			'div',
			{
				display: 'flex',
				flexDirection: 'column',
				justifyContent: 'space-between',
				flex: 1,
				padding: '48px 56px 40px',
				background: SURFACE,
				border: `1px solid ${BORDER}`,
				borderRadius: 20,
				boxShadow: '0 1px 2px rgba(43, 43, 43, 0.06), 0 8px 24px rgba(43, 43, 43, 0.06)'
			},
			el(
				'div',
				{ display: 'flex', flexDirection: 'column' },
				el(
					'div',
					{ display: 'flex', fontSize: 26, fontWeight: 500, color: ACCENT_TEXT, marginBottom: 18 },
					clip(card.eyebrow, 70)
				),
				el(
					'div',
					{
						display: 'flex',
						fontSize: titleSize(title),
						fontWeight: 600,
						letterSpacing: '-0.03em',
						lineHeight: 1.08
					},
					title
				),
				el(
					'div',
					{ display: 'flex', fontSize: 28, color: INK_2, marginTop: 22, lineHeight: 1.4 },
					clip(card.description, title.length > 28 ? 110 : 165)
				)
			),
			el(
				'div',
				{
					display: 'flex',
					justifyContent: 'space-between',
					alignItems: 'center',
					marginTop: 16,
					fontSize: 22,
					color: INK_2
				},
				el('div', { display: 'flex' }, card.url),
				...(card.pill
					? [
							el(
								'div',
								{
									display: 'flex',
									padding: '8px 20px',
									borderRadius: 999,
									background: ACCENT_SOFT,
									color: ACCENT_TEXT,
									fontWeight: 600
								},
								card.pill
							)
						]
					: [])
			)
		)
	);
}

export async function renderOgPng(card: OgCard): Promise<Uint8Array> {
	const fonts = await setup();
	const svg = await satori(cardTree(card) as Parameters<typeof satori>[0], {
		width: OG_WIDTH,
		height: OG_HEIGHT,
		fonts
	});
	return new Resvg(svg, { fitTo: { mode: 'width', value: OG_WIDTH } }).render().asPng();
}
