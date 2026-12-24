/**
 * Commute Guard settings and devices for the signed-in rider (D-039). Private like their trips
 * (spec J): read and written only for their owner, exported with them, deleted with them.
 */
import "server-only";
import { z } from "zod";
import { query } from "@/lib/db";

export const settingsSchema = z.object({
  email: z
    .string()
    .trim()
    .max(200)
    .transform((v) => v || null)
    .pipe(z.email().nullable()),
  email_weekly: z.boolean(),
  email_alerts: z.boolean(),
  push_alerts: z.boolean(),
  quiet_start: z.coerce.number().int().min(0).max(23),
  quiet_end: z.coerce.number().int().min(0).max(23),
});
export type GuardSettings = z.infer<typeof settingsSchema>;

export const DEFAULTS: GuardSettings = {
  email: null,
  email_weekly: false,
  email_alerts: false,
  push_alerts: true,
  quiet_start: 22,
  quiet_end: 6,
};

export const subscriptionSchema = z.object({
  endpoint: z.url().max(1000).refine((u) => u.startsWith("https://"), "push endpoints are https"),
  keys: z.object({ p256dh: z.string().min(20).max(200), auth: z.string().min(8).max(100) }),
});

export async function getSettings(userId: string): Promise<GuardSettings> {
  const rows = await query<GuardSettings>(
    "SELECT email, email_weekly, email_alerts, push_alerts, quiet_start, quiet_end FROM app.guard_settings WHERE user_id = $1",
    [userId],
  );
  return rows[0] ?? DEFAULTS;
}

export async function saveSettings(userId: string, s: GuardSettings): Promise<void> {
  await query(
    `INSERT INTO app.guard_settings (user_id, email, email_weekly, email_alerts, push_alerts, quiet_start, quiet_end)
     VALUES ($1, $2, $3, $4, $5, $6, $7)
     ON CONFLICT (user_id) DO UPDATE SET email = $2, email_weekly = $3, email_alerts = $4,
       push_alerts = $5, quiet_start = $6, quiet_end = $7, updated_at = now()`,
    [userId, s.email, s.email_weekly, s.email_alerts, s.push_alerts, s.quiet_start, s.quiet_end],
  );
}

export async function addDevice(userId: string, sub: z.infer<typeof subscriptionSchema>, userAgent: string | null) {
  await query(
    `INSERT INTO app.push_subscriptions (user_id, endpoint, p256dh, auth, user_agent)
     VALUES ($1, $2, $3, $4, $5)
     ON CONFLICT (endpoint) DO UPDATE SET user_id = $1, p256dh = $3, auth = $4, user_agent = $5`,
    [userId, sub.endpoint, sub.keys.p256dh, sub.keys.auth, userAgent?.slice(0, 300) ?? null],
  );
}

export async function removeDevice(userId: string, endpoint: string) {
  await query("DELETE FROM app.push_subscriptions WHERE user_id = $1 AND endpoint = $2", [userId, endpoint]);
}

export async function deviceCount(userId: string): Promise<number> {
  const rows = await query<{ n: string }>("SELECT count(*) AS n FROM app.push_subscriptions WHERE user_id = $1", [userId]);
  return Number(rows[0]?.n ?? 0);
}

export async function recentNotices(userId: string, limit = 5) {
  return query<{ kind: string; channel: string; status: string; title: string | null; sent_at: string }>(
    "SELECT kind, channel, status, title, sent_at FROM app.notification_log WHERE user_id = $1 ORDER BY sent_at DESC LIMIT $2",
    [userId, limit],
  );
}

/** For the export: settings, devices (no keys) and the notification log. */
export async function guardExport(userId: string) {
  const [settings, devices, notifications] = await Promise.all([
    getSettings(userId),
    query("SELECT endpoint, user_agent, created_at, last_success_at FROM app.push_subscriptions WHERE user_id = $1", [userId]),
    query("SELECT kind, channel, status, title, body, sent_at FROM app.notification_log WHERE user_id = $1 ORDER BY sent_at DESC LIMIT 500", [userId]),
  ]);
  return { settings, devices, notifications };
}

/** The link in every email: stop all Commute Guard email for whoever holds the token. */
export async function unsubscribe(token: string): Promise<boolean> {
  if (!/^[0-9a-f]{32}$/.test(token)) return false;
  const rows = await query<{ user_id: string }>(
    "UPDATE app.guard_settings SET email_weekly = false, email_alerts = false, updated_at = now() WHERE unsubscribe_token = $1 RETURNING user_id",
    [token],
  );
  return rows.length > 0;
}

/** Ask the API to send "Commute Guard is on" to this rider's devices and email. */
export async function sendTest(userId: string): Promise<Record<string, string>> {
  const token = process.env.TRANSITIQ_GUARD_TOKEN;
  if (!token) return { error: "TRANSITIQ_GUARD_TOKEN is not set on the web server" };
  const base = process.env.TRANSITIQ_API_URL ?? "http://localhost:8000";
  const res = await fetch(new URL("internal/guard/test", base.endsWith("/") ? base : base + "/"), {
    method: "POST",
    headers: { "content-type": "application/json", "x-guard-token": token },
    body: JSON.stringify({ user_id: userId }),
    cache: "no-store",
  });
  if (!res.ok) return { error: `the API answered ${res.status}` };
  return res.json();
}
