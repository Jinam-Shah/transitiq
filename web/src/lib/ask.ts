/**
 * Ask TransitIQ (Phase 11, D-040): browser -> /api/ask on this server -> TransitIQ API.
 * The API key stays here. Each person gets their own daily allowance through an opaque id:
 * an HMAC of their user id (signed in) or IP address, so the API never sees either.
 */
import { createHmac } from "node:crypto";

export type AskAnswer = {
  question: string;
  status: "answered" | "out_of_scope" | "failed";
  answer: string;
  sql: string | null;
  columns: string[];
  rows: (string | number | boolean | null)[][];
  truncated: boolean;
  reason: string | null;
  model: string;
  ms: number;
  cached: boolean;
  remaining_today: number;
};

export type AskStatus = {
  enabled: boolean;
  reason: string | null;
  model: string | null;
  per_day: number;
  remaining_today: number;
  examples: string[];
};

export const MAX_QUESTION = 300;

/** Trimmed single-line question, or null when it is empty or too long. */
export function cleanQuestion(raw: unknown): string | null {
  if (typeof raw !== "string") return null;
  const q = raw.replace(/[\u0000-\u001f\u007f]+/g, " ").replace(/\s+/g, " ").trim();
  return q.length >= 3 && q.length <= MAX_QUESTION ? q : null;
}

/** The caller's IP as the proxy in front of us saw it (first X-Forwarded-For hop). */
export function clientIp(headers: Headers): string {
  const fwd = headers.get("x-forwarded-for")?.split(",")[0]?.trim();
  return fwd || headers.get("x-real-ip") || "local";
}

/** 22 url-safe characters that identify the asker to the API without revealing who it is. */
export function askerId(who: string, secret = process.env.NEXTAUTH_SECRET ?? "transitiq-dev"): string {
  return createHmac("sha256", secret).update(`ask:${who}`).digest("base64url").slice(0, 22);
}

/** "1,234" for big numbers, 3 significant digits for fractions; text as is. */
export function formatCell(v: string | number | boolean | null): string {
  if (v === null) return "–";
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (typeof v === "number") {
    if (Number.isInteger(v)) return v.toLocaleString("en-US");
    const abs = Math.abs(v);
    return abs >= 100 ? v.toLocaleString("en-US", { maximumFractionDigits: 1 }) : String(Number(v.toPrecision(3)));
  }
  return v;
}

/** snake_case column names as words: "on_time_pct" -> "On time %". */
export function columnLabel(name: string): string {
  const words = name
    .replace(/_pct$|_percent(age)?$/, " %")
    .replace(/_/g, " ")
    .trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}
