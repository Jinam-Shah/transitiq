"""Commute Guard's tables in the private `app` schema (D-039).

The web app creates the same tables (web/src/lib/db.ts; a test keeps the two in step) and owns
the rows riders write: their settings and their devices' push subscriptions. The API reads
them and writes only `notification_log`. None of it is ever served by the public API (spec J).
"""

from __future__ import annotations

GUARD_SCHEMA = """
CREATE SCHEMA IF NOT EXISTS app;
ALTER TABLE IF EXISTS app.commutes ADD COLUMN IF NOT EXISTS guard boolean NOT NULL DEFAULT true;
CREATE TABLE IF NOT EXISTS app.guard_settings (
    user_id text PRIMARY KEY,
    email text,
    email_weekly boolean NOT NULL DEFAULT false,
    email_alerts boolean NOT NULL DEFAULT false,
    push_alerts boolean NOT NULL DEFAULT true,
    quiet_start smallint NOT NULL DEFAULT 22,
    quiet_end smallint NOT NULL DEFAULT 6,
    unsubscribe_token text NOT NULL DEFAULT replace(gen_random_uuid()::text, '-', ''),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS app.push_subscriptions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id text NOT NULL,
    endpoint text NOT NULL UNIQUE,
    p256dh text NOT NULL,
    auth text NOT NULL,
    user_agent text,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_success_at timestamptz
);
CREATE INDEX IF NOT EXISTS push_subscriptions_user ON app.push_subscriptions (user_id);
CREATE TABLE IF NOT EXISTS app.notification_log (
    id bigserial PRIMARY KEY,
    user_id text NOT NULL,
    commute_id uuid,
    kind text NOT NULL,
    service_date date,
    fingerprint text,
    channel text NOT NULL,
    status text NOT NULL,
    title text,
    body text,
    sent_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS notification_log_user ON app.notification_log (user_id, sent_at);
"""

GUARDED_TRIPS = """
SELECT c.id, c.user_id, c.label, c.origin, c.destination,
       to_char(c.arrive_by, 'HH24:MI') AS arrive_by, c.days, c.walk_to_minutes,
       c.walk_from_minutes, c.confidence,
       coalesce(s.push_alerts, true) AS push_alerts,
       coalesce(s.email_alerts, false) AS email_alerts,
       coalesce(s.email_weekly, false) AS email_weekly, s.email,
       coalesce(s.quiet_start, 22) AS quiet_start, coalesce(s.quiet_end, 6) AS quiet_end,
       s.unsubscribe_token
FROM app.commutes c LEFT JOIN app.guard_settings s USING (user_id)
WHERE c.guard
ORDER BY c.user_id, c.arrive_by
"""

SUBSCRIPTIONS = "SELECT id, endpoint, p256dh, auth FROM app.push_subscriptions WHERE user_id = %s"

ALREADY_SENT = """
SELECT 1 FROM app.notification_log
WHERE commute_id = %s AND service_date = %s AND fingerprint = %s AND channel = %s
  AND status = 'sent'
LIMIT 1
"""

LOG = """
INSERT INTO app.notification_log
    (user_id, commute_id, kind, service_date, fingerprint, channel, status, title, body)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
"""

FORGET_DEVICE = "DELETE FROM app.push_subscriptions WHERE id = %s"
DEVICE_OK = "UPDATE app.push_subscriptions SET last_success_at = now() WHERE id = %s"
HAS_COMMUTES = "SELECT to_regclass('app.commutes') IS NOT NULL AS ok"
