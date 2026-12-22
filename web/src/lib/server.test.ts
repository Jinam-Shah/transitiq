// @vitest-environment node
import { apiUrl } from "@/lib/api";
import { demoPasswordOk } from "@/lib/auth";
import { commuteSchema } from "@/lib/commutes";

describe("server helpers", () => {
  it("builds API URLs and drops empty parameters", () => {
    process.env.TRANSITIQ_API_URL = "http://api:8000";
    const u = apiUrl("v1/planner/leave-by", { origin: "place-davis", confidence: 0.9, walk: "", x: undefined });
    expect(u.toString()).toBe("http://api:8000/v1/planner/leave-by?origin=place-davis&confidence=0.9");
  });

  it("accepts the demo password only when one is configured", () => {
    expect(demoPasswordOk("secret", "secret")).toBe(true);
    expect(demoPasswordOk("secreT", "secret")).toBe(false);
    expect(demoPasswordOk("secret", undefined)).toBe(false); // demo login off
    expect(demoPasswordOk(undefined, "secret")).toBe(false);
  });

  it("validates saved commutes", () => {
    const ok = commuteSchema.parse({
      label: " Work ",
      origin: "place-davis",
      destination: "place-pktrm",
      arrive_by: "09:00",
      days: ["1", "2", "3"],
      walk_to_minutes: "8",
      confidence: "0.9",
    });
    expect(ok).toMatchObject({ label: "Work", days: [1, 2, 3], walk_to_minutes: 8, walk_from_minutes: 0, confidence: 0.9 });
    const bad = (over: object) =>
      commuteSchema.safeParse({ label: "W", origin: "place-a", destination: "place-b", arrive_by: "09:00", days: [1], ...over }).success;
    expect(bad({ origin: "'; DROP TABLE" })).toBe(false);
    expect(bad({ arrive_by: "25:00" })).toBe(false);
    expect(bad({ days: [] })).toBe(false);
    expect(bad({ days: [8] })).toBe(false);
    expect(bad({ confidence: 0.7 })).toBe(false);
    expect(bad({ walk_to_minutes: 99 })).toBe(false);
  });
});
