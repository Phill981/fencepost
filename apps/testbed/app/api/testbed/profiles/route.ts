import { NextResponse } from "next/server";
import { PROFILES } from "@/lib/visitors";

export function GET() {
  return NextResponse.json({
    profiles: PROFILES.map((p) => ({
      id: p.id,
      label: p.label,
      blurb: p.blurb,
      expect: p.expect,
      ip: p.ip,
      group: p.group,
      requests: p.requests.length,
      userAgent: p.requests[0]?.headers["user-agent"] ?? null,
    })),
  });
}
