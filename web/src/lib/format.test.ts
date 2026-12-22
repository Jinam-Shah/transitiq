import { clockTime, dayNames, minutes, minutesUntil, nextArriveBy, pct } from "@/lib/format";

describe("formatting", () => {
  it("formats rates, minutes and Boston clock times", () => {
    expect(pct(0.9123)).toBe("91%");
    expect(pct(0.9123, 1)).toBe("91.2%");
    expect(pct(null)).toBe("–");
    expect(minutes(17.6)).toBe("18 min");
    expect(clockTime("2027-01-05T08:31:00-05:00")).toBe("8:31 AM");
    expect(clockTime("2027-01-05T13:31:00Z")).toBe("8:31 AM"); // shown in Boston time
  });

  it("names day sets", () => {
    expect(dayNames([5, 1, 2, 3, 4])).toBe("Weekdays");
    expect(dayNames([1, 2, 3, 4, 5, 6, 7])).toBe("Every day");
    expect(dayNames([6, 7])).toBe("Sat, Sun");
  });

  it("counts minutes until a time", () => {
    const now = new Date("2027-01-05T13:00:00Z");
    expect(minutesUntil("2027-01-05T13:04:40Z", now)).toBe("5 min");
    expect(minutesUntil("2027-01-05T12:59:00Z", now)).toBe("now");
  });
});

describe("nextArriveBy (the next trip of a saved commute, Boston time)", () => {
  const weekdays = [1, 2, 3, 4, 5];

  it("uses today when the arrive-by time is still ahead", () => {
    // Tuesday 2027-01-05, 7:00 Boston (12:00 UTC)
    expect(nextArriveBy("09:00", weekdays, new Date("2027-01-05T12:00:00Z"))).toBe("2027-01-05T09:00");
  });

  it("moves to the next matching day once today's time has passed", () => {
    // Tuesday 9:30 Boston -> Wednesday
    expect(nextArriveBy("09:00", weekdays, new Date("2027-01-05T14:30:00Z"))).toBe("2027-01-06T09:00");
    // Friday 10:00 Boston -> Monday
    expect(nextArriveBy("09:00", weekdays, new Date("2027-01-08T15:00:00Z"))).toBe("2027-01-11T09:00");
  });

  it("uses the Boston date, not the UTC date, late in the evening", () => {
    // Monday 2027-01-04 22:00 Boston = Tuesday 03:00 UTC; a Monday-only commute at 23:00 is today
    expect(nextArriveBy("23:00", [1], new Date("2027-01-05T03:00:00Z"))).toBe("2027-01-04T23:00");
  });

  it("does not skip a day across the daylight-saving change", () => {
    // Saturday 2027-03-13 23:30 EST; clocks jump on Sunday 03-14. Next Sunday commute = 03-14
    expect(nextArriveBy("08:00", [7], new Date("2027-03-14T04:30:00Z"))).toBe("2027-03-14T08:00");
  });

  it("returns null with no days", () => {
    expect(nextArriveBy("09:00", [], new Date("2027-01-05T12:00:00Z"))).toBeNull();
  });
});
