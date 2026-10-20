// Builds the dashboard once and serves the static SPA on one port per control
// plane. Each port answers /_app/env.js with its own PUBLIC_CONTROL_URL, so one
// build serves the session-mode, the open-lab-mode and the two-host setup.
// An entry may add the hosts as `|<PUBLIC_SITE_URL>|<PUBLIC_APP_URL>[|<PUBLIC_ADMIN_URL>]`.
//
//   E2E_DASHBOARDS="18601=http://127.0.0.1:18611,18602=http://127.0.0.1:18612"
//   E2E_SKIP_BUILD=1   reuse apps/dashboard/build as it is
import { spawnSync } from 'node:child_process';
import { createReadStream, existsSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { extname, join, normalize, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const repo = resolve(fileURLToPath(import.meta.url), '../../../..');
const dashboard = join(repo, 'apps/dashboard');
const root = join(dashboard, 'build');

if (process.env.E2E_SKIP_BUILD !== '1') {
	const built = spawnSync('pnpm', ['exec', 'vite', 'build'], {
		cwd: dashboard,
		stdio: 'inherit',
		env: {
			...process.env,
			PUBLIC_CONTROL_URL: '',
			PUBLIC_SITE_URL: '',
			PUBLIC_APP_URL: '',
			PUBLIC_ADMIN_URL: ''
		}
	});
	if (built.status !== 0) process.exit(built.status ?? 1);
}
if (!existsSync(join(root, 'index.html'))) {
	console.error(`no dashboard build in ${root}`);
	process.exit(1);
}

const TYPES = {
	'.html': 'text/html; charset=utf-8',
	'.js': 'text/javascript; charset=utf-8',
	'.css': 'text/css; charset=utf-8',
	'.json': 'application/json',
	'.svg': 'image/svg+xml',
	'.png': 'image/png',
	'.woff2': 'font/woff2',
	'.woff': 'font/woff',
	'.txt': 'text/plain; charset=utf-8',
	'.xml': 'application/xml; charset=utf-8'
};

function serve(port, controlUrl, siteUrl, appUrl, adminUrl) {
	const env = { PUBLIC_CONTROL_URL: controlUrl };
	if (siteUrl && appUrl) Object.assign(env, { PUBLIC_SITE_URL: siteUrl, PUBLIC_APP_URL: appUrl });
	if (adminUrl) env.PUBLIC_ADMIN_URL = adminUrl;
	const envJs = `export const env=${JSON.stringify(env)}`;
	createServer((req, res) => {
		const path = decodeURIComponent(new URL(req.url ?? '/', 'http://x').pathname);
		if (path === '/_app/env.js') {
			res.writeHead(200, { 'content-type': TYPES['.js'], 'cache-control': 'no-store' });
			res.end(envJs);
			return;
		}
		let file = normalize(join(root, path));
		// Prerendered pages are <path>.html, as nginx's `try_files $uri.html`.
		if (file.startsWith(root) && !existsSync(file) && existsSync(`${file}.html`)) {
			file = `${file}.html`;
		}
		if (!file.startsWith(root) || !existsSync(file) || statSync(file).isDirectory()) {
			// SPA fallback (adapter-static `fallback: 'index.html'`).
			file = join(root, 'index.html');
		}
		res.writeHead(200, { 'content-type': TYPES[extname(file)] ?? 'application/octet-stream' });
		createReadStream(file).pipe(res);
	}).listen(port, '127.0.0.1', () => {
		console.log(`dashboard on http://127.0.0.1:${port} -> ${controlUrl}`);
	});
}

for (const pair of (process.env.E2E_DASHBOARDS ?? '').split(',').filter(Boolean)) {
	const [port, rest] = pair.split('=');
	const [controlUrl, siteUrl, appUrl, adminUrl] = rest.split('|');
	serve(Number(port), controlUrl, siteUrl, appUrl, adminUrl);
}
