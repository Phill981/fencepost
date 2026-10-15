import { rmSync } from 'node:fs';
import { RUN_DIR } from './env';

/** Drop the SQLite files and the email outbox unless E2E_KEEP=1 (debugging). */
export default function teardown() {
	if (process.env.E2E_KEEP === '1') {
		console.log(`e2e run directory kept: ${RUN_DIR}`);
		return;
	}
	rmSync(RUN_DIR, { recursive: true, force: true });
}
