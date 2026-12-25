import { describe, expect, it } from "vitest";
import { askerId, cleanQuestion, clientIp, columnLabel, formatCell } from "./ask";

describe("Ask TransitIQ helpers", () => {
  it("cleans questions and refuses empty or long ones", () => {
    expect(cleanQuestion("  Which\nline is\tlate? ")).toBe("Which line is late?");
    expect(cleanQuestion("hi")).toBeNull();
    expect(cleanQuestion("x".repeat(301))).toBeNull();
    expect(cleanQuestion(42)).toBeNull();
  });

  it("hides who is asking behind a keyed hash", () => {
    const a = askerId("github:123", "secret-1");
    expect(a).toMatch(/^[A-Za-z0-9_-]{22}$/);
    expect(a).toBe(askerId("github:123", "secret-1"));
    expect(a).not.toBe(askerId("github:124", "secret-1"));
    expect(a).not.toBe(askerId("github:123", "secret-2"));
    expect(a).not.toContain("123");
  });

  it("takes the first forwarded IP", () => {
    expect(clientIp(new Headers({ "x-forwarded-for": "203.0.113.9, 10.0.0.1" }))).toBe("203.0.113.9");
    expect(clientIp(new Headers())).toBe("local");
  });

  it("formats cells and column names for people", () => {
    expect(formatCell(27919)).toBe("27,919");
    expect(formatCell(0.050979)).toBe("0.051");
    expect(formatCell(1326.95)).toBe("1,327");
    expect(formatCell(null)).toBe("–");
    expect(formatCell(true)).toBe("yes");
    expect(columnLabel("on_time_pct")).toBe("On time %");
    expect(columnLabel("route_name")).toBe("Route name");
  });
});
