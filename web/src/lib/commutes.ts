/**
 * Saved commutes: validation and storage, always scoped to the signed-in user (spec J).
 */
import "server-only";
import { z } from "zod";
import { query } from "@/lib/db";

export const commuteSchema = z.object({
  label: z.string().trim().min(1).max(60),
  // any MBTA station ("place-...") or stop id (D-038)
  origin: z.string().regex(/^[A-Za-z0-9_.:-]{1,64}$/),
  destination: z.string().regex(/^[A-Za-z0-9_.:-]{1,64}$/),
  arrive_by: z.string().regex(/^([01]\d|2[0-3]):[0-5]\d$/),
  days: z.array(z.coerce.number().int().min(1).max(7)).min(1).max(7),
  walk_to_minutes: z.coerce.number().int().min(0).max(60).default(0),
  walk_from_minutes: z.coerce.number().int().min(0).max(60).default(0),
  confidence: z.coerce.number().refine((v) => [0.5, 0.8, 0.9, 0.95].includes(v)).default(0.9),
});
export type CommuteInput = z.infer<typeof commuteSchema>;
export type Commute = CommuteInput & { id: string; created_at: string; guard: boolean };

const COLUMNS = `id, label, origin, destination, to_char(arrive_by, 'HH24:MI') AS arrive_by,
  days, walk_to_minutes, walk_from_minutes, confidence, guard, created_at`;

export async function listCommutes(userId: string): Promise<Commute[]> {
  return query<Commute>(
    `SELECT ${COLUMNS} FROM app.commutes WHERE user_id = $1 ORDER BY created_at`,
    [userId],
  );
}

export async function addCommute(userId: string, c: CommuteInput): Promise<void> {
  const count = await query<{ n: string }>(
    "SELECT count(*) AS n FROM app.commutes WHERE user_id = $1",
    [userId],
  );
  if (Number(count[0].n) >= 20) throw new Error("at most 20 saved commutes");
  await query(
    `INSERT INTO app.commutes (user_id, label, origin, destination, arrive_by, days,
       walk_to_minutes, walk_from_minutes, confidence)
     VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)`,
    [userId, c.label, c.origin, c.destination, c.arrive_by, c.days, c.walk_to_minutes,
      c.walk_from_minutes, c.confidence],
  );
}

export async function deleteCommute(userId: string, id: string): Promise<void> {
  await query("DELETE FROM app.commutes WHERE user_id = $1 AND id = $2", [userId, id]);
  await query("DELETE FROM app.notification_log WHERE user_id = $1 AND commute_id = $2", [userId, id]);
}

/** Commute Guard on or off for one trip. */
export async function setTripGuard(userId: string, id: string, on: boolean): Promise<void> {
  await query("UPDATE app.commutes SET guard = $3 WHERE user_id = $1 AND id = $2", [userId, id, on]);
}

/** Everything kept for a rider: trips, Commute Guard settings, devices and log (spec J). */
export async function deleteAllCommutes(userId: string): Promise<number> {
  const rows = await query<{ id: string }>(
    "DELETE FROM app.commutes WHERE user_id = $1 RETURNING id",
    [userId],
  );
  for (const table of ["app.guard_settings", "app.push_subscriptions", "app.notification_log"]) {
    await query(`DELETE FROM ${table} WHERE user_id = $1`, [userId]);
  }
  return rows.length;
}
