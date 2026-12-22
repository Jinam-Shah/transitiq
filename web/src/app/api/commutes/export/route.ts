import { NextResponse } from "next/server";
import { currentUserId } from "@/lib/auth";
import { listCommutes } from "@/lib/commutes";

// Your saved commutes as JSON (spec J: export and deletion).
export async function GET() {
  const uid = await currentUserId();
  if (!uid) return NextResponse.json({ detail: "sign in first" }, { status: 401 });
  const commutes = await listCommutes(uid);
  return new NextResponse(JSON.stringify({ exported_at: new Date().toISOString(), commutes }, null, 2), {
    headers: {
      "content-type": "application/json",
      "content-disposition": 'attachment; filename="transitiq-commutes.json"',
      "cache-control": "no-store",
    },
  });
}
