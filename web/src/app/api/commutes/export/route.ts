import { NextResponse } from "next/server";
import { currentUserId } from "@/lib/auth";
import { listCommutes } from "@/lib/commutes";
import { guardExport } from "@/lib/guard";

// Your saved commutes and Commute Guard settings, devices and notifications as JSON (spec J).
export async function GET() {
  const uid = await currentUserId();
  if (!uid) return NextResponse.json({ detail: "sign in first" }, { status: 401 });
  const [commutes, commute_guard] = await Promise.all([listCommutes(uid), guardExport(uid)]);
  return new NextResponse(JSON.stringify({ exported_at: new Date().toISOString(), commutes, commute_guard }, null, 2), {
    headers: {
      "content-type": "application/json",
      "content-disposition": 'attachment; filename="transitiq-commutes.json"',
      "cache-control": "no-store",
    },
  });
}
