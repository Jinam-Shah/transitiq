/** This device's push subscription for the signed-in rider: POST to add, DELETE to remove (D-039). */
import { NextResponse } from "next/server";
import { currentUserId } from "@/lib/auth";
import { addDevice, removeDevice, subscriptionSchema } from "@/lib/guard";

export async function POST(request: Request) {
  const uid = await currentUserId();
  if (!uid) return NextResponse.json({ detail: "sign in first" }, { status: 401 });
  const parsed = subscriptionSchema.safeParse(await request.json().catch(() => null));
  if (!parsed.success) return NextResponse.json({ detail: "not a push subscription" }, { status: 400 });
  await addDevice(uid, parsed.data, request.headers.get("user-agent"));
  return NextResponse.json({ ok: true });
}

export async function DELETE(request: Request) {
  const uid = await currentUserId();
  if (!uid) return NextResponse.json({ detail: "sign in first" }, { status: 401 });
  const body = await request.json().catch(() => null);
  if (!body || typeof body.endpoint !== "string") return NextResponse.json({ detail: "endpoint required" }, { status: 400 });
  await removeDevice(uid, body.endpoint);
  return NextResponse.json({ ok: true });
}
