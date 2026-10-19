import { NextResponse } from "next/server";
import { findCheck, runCheck } from "@/lib/checks";
import { config } from "@/lib/config";

export const dynamic = "force-dynamic";
export const maxDuration = 120;

export async function POST(_request: Request, ctx: { params: Promise<{ id: string }> }) {
  const { id } = await ctx.params;
  const def = findCheck(id);
  if (!def) return NextResponse.json({ error: `unknown check "${id}"` }, { status: 404 });
  return NextResponse.json(await runCheck(def, config()));
}
