import { NextResponse } from "next/server";
import { config, publicConfig } from "@/lib/config";
import { evaluateLights, overall } from "@/lib/lights";
import { cached, probeControl, probePolicy } from "@/lib/probes";
import { registry } from "@/lib/registry";

export const dynamic = "force-dynamic";

const controlProbe = cached(10_000, () => probeControl(config()));
const policyProbe = cached(15_000, () => probePolicy(config()));

export async function GET() {
  const c = config();
  const reg = registry();
  const status = reg.sdk?.status() ?? null;
  const [control, policy] = await Promise.all([controlProbe(), c.mgmtToken ? policyProbe() : Promise.resolve(null)]);
  const lights = evaluateLights({ status, control, policy, controlUrl: c.controlUrl, hasMgmtToken: Boolean(c.mgmtToken) });
  return NextResponse.json({
    at: Date.now(),
    startedAt: reg.startedAt,
    config: publicConfig(c),
    status,
    control,
    policy,
    lights,
    overall: overall(lights),
    latestSeq: reg.ring.latestSeq,
  });
}
