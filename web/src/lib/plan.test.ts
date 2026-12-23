import { nextDays, roundedNow } from "@/lib/format";
import { directionHeading } from "@/lib/network";
import { bestTimeWindow, journeysQuery, planValues } from "@/lib/plan";

const now = new Date("2027-01-05T13:02:00Z"); // Tue 8:02 AM in Boston

describe("planner URL", () => {
  it("defaults to leaving now, no walking, the safe margin", () => {
    const v = planValues({}, now);
    expect(v).toMatchObject({ mode: "now", day: "2027-01-05", time: "08:05", walk_to: "0", walk_from: "0", confidence: "0.9" });
    expect(v.from).toBeUndefined();
  });

  it("reads station and stop ids, and the old origin/destination and arrive_by links", () => {
    expect(planValues({ from: "place-lngmd", to: "50940", mode: "depart", day: "2027-01-06", time: "17:30" }, now)).toMatchObject({
      from: "place-lngmd",
      to: "50940",
      mode: "depart",
      time: "17:30",
    });
    const old = planValues({ origin: "place-davis", destination: "place-pktrm", arrive_by: "2027-01-07T09:15", walk_to_minutes: "8" }, now);
    expect(old).toMatchObject({ from: "place-davis", to: "place-pktrm", mode: "arrive", day: "2027-01-07", time: "09:15", walk_to: "8" });
    expect(planValues({ from: "<script>", mode: "nonsense", confidence: "0.7" }, now)).toMatchObject({ from: undefined, mode: "now", confidence: "0.9" });
  });

  it("turns the form into the API query", () => {
    const base = planValues({ from: "place-a", to: "123", walk_to: "5" }, now);
    expect(journeysQuery(base, now)).toEqual({
      from: "place-a",
      to: "123",
      depart_at: "2027-01-05T08:02",
      walk_to_minutes: "5",
      walk_from_minutes: "0",
      confidence: "0.9",
    });
    expect(journeysQuery({ ...base, mode: "arrive", time: "09:00" }, now)).toMatchObject({ arrive_by: "2027-01-05T09:00" });
  });

  it("asks for best-time points around the chosen arrival", () => {
    expect(bestTimeWindow("09:00")).toEqual({ start: "07:00", end: "09:40", step_minutes: 20 });
    expect(bestTimeWindow("05:30")).toEqual({ start: "05:00", end: "06:10", step_minutes: 20 });
  });
});

describe("days and directions", () => {
  it("lists the next days in Boston", () => {
    const d = nextDays(3, now);
    expect(d.map((x) => x.label)).toEqual(["Today", "Tomorrow", "Thursday, Jan 7"]);
    expect(roundedNow(new Date("2027-01-05T13:00:00Z"))).toBe("08:00");
  });

  it("names each direction's column", () => {
    expect(directionHeading(["Green-E"], 0)).toBe("Westbound");
    expect(directionHeading(["Red"], 1)).toBe("To Alewife");
  });
});
