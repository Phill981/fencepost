import { NextResponse } from "next/server";
import { registry } from "@/lib/registry";
import { profileForIp } from "@/lib/visitors";

export const dynamic = "force-dynamic";

/** The last 50 decisions, newest first; `?since=<seq>` returns only newer ones. */
export function GET(request: Request) {
  const since = Number(new URL(request.url).searchParams.get("since") ?? "0") || 0;
  const reg = registry();
  const rows = (since > 0 ? reg.ring.since(since) : reg.ring.toArray()).map((d) => ({
    ...d,
    simulated: profileForIp(d.ip)?.label ?? null,
  }));
  return NextResponse.json({ latestSeq: reg.ring.latestSeq, rows });
}
