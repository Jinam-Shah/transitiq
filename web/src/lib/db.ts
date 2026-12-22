/**
 * Postgres for user data: saved commutes (D-034). Same database as the published gold tables
 * (local Docker or Neon), separate `app` schema. Saved commutes reveal where people live and
 * work (spec J): they are only ever read for their owner and never reach the public API.
 */
import "server-only";
import { Pool } from "pg";

const SCHEMA = `
CREATE SCHEMA IF NOT EXISTS app;
CREATE TABLE IF NOT EXISTS app.commutes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id text NOT NULL,
    label text NOT NULL,
    origin text NOT NULL,
    destination text NOT NULL,
    arrive_by time NOT NULL,
    days smallint[] NOT NULL,
    walk_to_minutes smallint NOT NULL DEFAULT 0,
    walk_from_minutes smallint NOT NULL DEFAULT 0,
    confidence real NOT NULL DEFAULT 0.9,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS commutes_user ON app.commutes (user_id);
`;

let pool: Pool | null = null;
let ready: Promise<void> | null = null;

export function db(): Pool {
  const url = process.env.TRANSITIQ_WEB_DATABASE_URL;
  if (!url) throw new Error("TRANSITIQ_WEB_DATABASE_URL is not set");
  if (!pool) pool = new Pool({ connectionString: url, max: 3 });
  return pool;
}

/** Creates the schema once; if that fails (database briefly down), the next call retries. */
export function ensureSchema(p: Pool = db()): Promise<void> {
  if (!ready) {
    ready = p.query(SCHEMA).then(
      () => undefined,
      (err) => {
        ready = null; // do not cache the failure
        throw err;
      },
    );
  }
  return ready;
}

export async function query<T>(sql: string, params: unknown[] = []): Promise<T[]> {
  const p = db();
  await ensureSchema(p);
  const res = await p.query(sql, params);
  return res.rows as T[];
}
