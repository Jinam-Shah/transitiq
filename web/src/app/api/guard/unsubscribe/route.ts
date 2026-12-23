/** One-click stop for Commute Guard email, from the link in every email (D-039). */
import { NextResponse } from "next/server";
import { unsubscribe } from "@/lib/guard";

export async function GET(request: Request) {
  const token = new URL(request.url).searchParams.get("token") ?? "";
  const ok = await unsubscribe(token).catch(() => false);
  const message = ok ? "You won't get Commute Guard emails any more." : "That link is not valid any more.";
  const html = `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>TransitIQ</title>
<body style="font-family:system-ui,sans-serif;display:grid;place-items:center;min-height:90vh;background:#f4f6fb;color:#0f172a">
<div style="background:#fff;border:1px solid #e2e8f0;border-radius:16px;padding:28px;max-width:360px;text-align:center">
<p style="font-size:18px;font-weight:600;margin:0 0 8px">${message}</p>
<p style="color:#475569;margin:0 0 16px">Push notifications on your devices are not affected.</p>
<a href="/commutes" style="color:#4f46e5">Manage Commute Guard</a></div></body>`;
  return new NextResponse(html, { status: ok ? 200 : 404, headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" } });
}
