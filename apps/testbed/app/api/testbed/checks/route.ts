import { NextResponse } from "next/server";
import { CHECKS } from "@/lib/checks";

export function GET() {
  return NextResponse.json({ checks: CHECKS.map(({ id, title, about, slow }) => ({ id, title, about, slow: slow === true })) });
}
