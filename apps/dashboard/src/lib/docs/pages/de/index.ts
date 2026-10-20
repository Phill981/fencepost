/** German words of every docs page but getting-started (which ../../de.ts holds in full). */
import { alertWebhooksDe } from './alert-webhooks';
import { cliDe } from './cli';
import { cloudflareWorkerDe } from './cloudflare-worker';
import { connectivityDe } from './connectivity';
import { detectionDe } from './detection';
import { fastapiDe } from './fastapi';
import { goDe } from './go';
import { managementApiDe } from './management-api';
import { mcpDe } from './mcp';
import { nextjsDe } from './nextjs';
import { phpDe } from './php';
import { policiesDe } from './policies';
import { privacyDe } from './privacy';
import { rubyDe } from './ruby';
import type { PageText } from './text';
import { trustDe } from './trust';

export const DE_TEXT: Record<string, PageText> = {
	nextjs: nextjsDe,
	fastapi: fastapiDe,
	go: goDe,
	ruby: rubyDe,
	php: phpDe,
	'cloudflare-worker': cloudflareWorkerDe,
	detection: detectionDe,
	policies: policiesDe,
	privacy: privacyDe,
	trust: trustDe,
	connectivity: connectivityDe,
	'management-api': managementApiDe,
	'alert-webhooks': alertWebhooksDe,
	mcp: mcpDe,
	cli: cliDe
};
