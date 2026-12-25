import { headers } from "next/headers";
import { AskBox } from "@/components/AskBox";
import { apiUrl } from "@/lib/api";
import { askerId, clientIp, type AskStatus } from "@/lib/ask";
import { currentUserId } from "@/lib/auth";

export const dynamic = "force-dynamic";
export const metadata = { title: "Ask TransitIQ" };

async function status(): Promise<AskStatus | null> {
  const uid = await currentUserId().catch(() => null);
  const h: Record<string, string> = {
    accept: "application/json",
    "x-ask-client": askerId(uid ?? `ip:${clientIp(await headers())}`),
  };
  if (process.env.TRANSITIQ_API_KEY) h["x-api-key"] = process.env.TRANSITIQ_API_KEY;
  try {
    const res = await fetch(apiUrl("v1/ask/status"), { headers: h, cache: "no-store" });
    return res.ok ? ((await res.json()) as AskStatus) : null;
  } catch {
    return null;
  }
}

export default async function AskPage() {
  const s = await status();
  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Ask TransitIQ</h1>
        <p className="mt-1 text-slate-600">
          Ask about how the T really runs: on-time rates, waits, bunching, by line, station and time of day.
          Every answer comes with the numbers and the query behind it.
        </p>
      </div>
      {s?.enabled ? (
        <AskBox status={s} />
      ) : (
        <div className="card border-amber-300 bg-amber-50 text-sm text-amber-900">
          Ask TransitIQ is switched off on this server
          {s?.reason ? ` (${s.reason})` : " (the TransitIQ API is not reachable)"}.
        </div>
      )}
      <p className="text-xs leading-relaxed text-slate-500">
        Only the words of your question are sent to Google&apos;s Gemini model, together with a description of
        TransitIQ&apos;s public tables; never your saved trips, account or location. Answers come only from
        measured MBTA data, so live arrivals, fares and future predictions are out of scope.
      </p>
    </div>
  );
}
