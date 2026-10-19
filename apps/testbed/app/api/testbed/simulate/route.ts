import { NextResponse } from "next/server";
import { config } from "@/lib/config";
import { runProfile } from "@/lib/runner";
import { findProfile } from "@/lib/visitors";

export const dynamic = "force-dynamic";

/** POST {"profile": "<id>"}: the server sends that visitor's requests to itself. */
export async function POST(request: Request) {
  let id = "";
  try {
    id = String(((await request.json()) as { profile?: unknown }).profile ?? "");
  } catch {
    /* fall through */
  }
  const profile = findProfile(id);
  if (!profile) return NextResponse.json({ error: `unknown profile "${id}"` }, { status: 400 });
  return NextResponse.json(await runProfile(config().selfUrl, profile));
}
