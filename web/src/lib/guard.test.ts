import { keyBytes } from "@/components/PushToggle";
import { settingsSchema, subscriptionSchema } from "@/lib/guard";

describe("Commute Guard settings", () => {
  const base = { email: "", email_weekly: false, email_alerts: false, push_alerts: true, quiet_start: "22", quiet_end: "6" };

  it("accepts no email, reads hours as numbers", () => {
    const ok = settingsSchema.parse(base);
    expect(ok).toEqual({ email: null, email_weekly: false, email_alerts: false, push_alerts: true, quiet_start: 22, quiet_end: 6 });
  });

  it("checks the email and the hours", () => {
    expect(settingsSchema.parse({ ...base, email: "  me@example.com " }).email).toBe("me@example.com");
    expect(settingsSchema.safeParse({ ...base, email: "not-an-email" }).success).toBe(false);
    expect(settingsSchema.safeParse({ ...base, quiet_start: "24" }).success).toBe(false);
  });
});

describe("push subscriptions", () => {
  const sub = { endpoint: "https://fcm.googleapis.com/fcm/send/abc", keys: { p256dh: "B".repeat(87), auth: "a".repeat(22) } };

  it("accepts what a browser sends, over https only", () => {
    expect(subscriptionSchema.safeParse(sub).success).toBe(true);
    expect(subscriptionSchema.safeParse({ ...sub, endpoint: "http://evil.test/x" }).success).toBe(false);
    expect(subscriptionSchema.safeParse({ ...sub, keys: { p256dh: "x", auth: "y" } }).success).toBe(false);
  });

  it("turns the VAPID public key into bytes for the browser", () => {
    // 65 bytes of an uncompressed P-256 point, base64url without padding
    const key = "BLGCVBkMq57XZxXrOIXrUQ7aEMfkWZ7_v0g8fp7Y7hZ1Qf4gS2d0Q9w5V2Jq7m3VbXyWZxY8kLkq6gJm2Wq1Yxk";
    const bytes = keyBytes(key);
    expect(bytes).toHaveLength(65);
    expect(bytes[0]).toBe(4);
  });
});
