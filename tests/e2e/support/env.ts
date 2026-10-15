/**
 * Ports, URLs and the per-run temp directory, shared by the config (which
 * starts the servers) and the specs. The run directory is created once by the
 * runner process; workers inherit it through E2E_RUN_DIR.
 */
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

export const REPO = resolve(fileURLToPath(import.meta.url), '../../../..');
export const CONTROL_DIR = join(REPO, 'apps/control');

process.env.E2E_RUN_DIR ??= mkdtempSync(join(tmpdir(), 'fencepost-e2e-'));
export const RUN_DIR = process.env.E2E_RUN_DIR;

const base = Number(process.env.E2E_PORT_BASE ?? 18600);
const host = (port: number) => `http://127.0.0.1:${port}`;

/** Regular deployment: sign-in required. */
export const CONTROL = host(base + 11);
export const DASHBOARD = host(base + 1);
/** Open lab mode (FENCEPOST_OPEN_DASHBOARD=1): no sign-in. */
export const LAB_CONTROL = host(base + 12);
export const LAB_DASHBOARD = host(base + 2);

export const PORTS = {
	control: base + 11,
	labControl: base + 12,
	dashboard: base + 1,
	labDashboard: base + 2
};

/** Dev default; the internal entitlements call is what decide makes per SDK license fetch. */
export const INTERNAL_TOKEN = 'e2e-internal-token';
export const SECRET_KEY = 'e2e-secret-key';

export const OUTBOX = join(RUN_DIR, 'outbox');
