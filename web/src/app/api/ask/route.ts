/**
 * POST {question} -> the TransitIQ API's /v1/ask; GET -> /v1/ask/status (D-040).
 * Only the question goes on; the asker is an opaque HMAC (see lib/ask.ts).
 */
import { NextResponse } from "next/server";
import { apiUrl } from "@/lib/api";
import { askerId, cleanQuestion, clientIp } from "@/lib/ask";
import { currentUserId } from "@/lib/auth";

export const dynamic = "force-dynamic";

async function headers(request: Request): Promise<Record<string, string>> {
  const uid = await currentUserId().catch(() => null);
  const h: Record<string, string> = {
    accept: "application/json",
    "x-ask-client": askerId(uid ?? `ip:${clientIp(request.headers)}`),
  };
  if (process.env.TRANSITIQ_API_KEY) h["x-api-key"] = process.env.TRANSITIQ_API_KEY;
  return h;
}

async function relay(res: Response) {
  let body: unknown;
  try {
    body = await res.json();
  } catch {
    body = { detail: res.statusText || "The TransitIQ API could not answer." };
  }
  const out = NextResponse.json(body, { status: res.status });
  const retry = res.headers.get("retry-after");
  if (retry) out.headers.set("retry-after", retry);
  return out;
}

export async function GET(request: Request) {
  try {
    return relay(await fetch(apiUrl("v1/ask/status"), { headers: await headers(request), cache: "no-store" }));
  } catch {
    return NextResponse.json({ detail: "The TransitIQ API is not reachable." }, { status: 502 });
  }
}

export async function POST(request: Request) {
  let raw: unknown;
  try {
    raw = ((await request.json()) as { question?: unknown }).question;
  } catch {
    raw = null;
  }
  const question = cleanQuestion(raw);
  if (!question) return NextResponse.json({ detail: "Type a question of 3 to 300 characters." }, { status: 422 });
  try {
    const res = await fetch(apiUrl("v1/ask"), {
      method: "POST",
      headers: { ...(await headers(request)), "content-type": "application/json" },
      body: JSON.stringify({ question }),
      cache: "no-store",
    });
    return relay(res);
  } catch {
    return NextResponse.json({ detail: "The TransitIQ API is not reachable." }, { status: 502 });
  }
}
