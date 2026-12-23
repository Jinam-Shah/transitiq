import { nextDays, roundedNow } from "@/lib/format";
import { directionHeading } from "@/lib/network";
import { planValues, tripsQuery } from "@/lib/plan";

const now = new Date("2027-01-05T13:02:00Z"); // Tue 8:02 AM in Boston

describe("planner URL", () => {
  it("defaults to leaving now from where you are", () => {
    const v = planValues({}, now);
    expect(v).toMatchObject({ mode: "now", day: "2027-01-05", time: "08:05", walk_to: "5", walk_from: "0", confidence: "0.9" });
  });

  it("reads the new fields and the old arrive_by links", () => {
    expect(planValues({ origin: "place-a", destination: "place-b", mode: "depart", day: "2027-01-06", time: "17:30" }, now)).toMatchObject({
      mode: "depart",
      day: "2027-01-06",
      time: "17:30",
    });
    const old = planValues({ arrive_by: "2027-01-07T09:15", walk_to_minutes: "8" }, now);
    expect(old).toMatchObject({ mode: "arrive", day: "2027-01-07", time: "09:15", walk_to: "8" });
    expect(planValues({ mode: "nonsense", confidence: "0.7", walk_to: "abc" }, now)).toMatchObject({ mode: "now", confidence: "0.9", walk_to: "5" });
  });

  it("turns the form into the API query", () => {
    const base = planValues({ origin: "place-a", destination: "place-b" }, now);
    expect(tripsQuery(base, now)).toMatchObject({ depart_at: "2027-01-05T08:02", origin: "place-a" });
    expect(tripsQuery({ ...base, mode: "arrive", time: "09:00" }, now)).toMatchObject({ arrive_by: "2027-01-05T09:00" });
    expect(tripsQuery({ ...base, mode: "depart", day: "2027-01-06", time: "18:00" }, now)).toMatchObject({ depart_at: "2027-01-06T18:00" });
  });
});

describe("days and directions", () => {
  it("lists the next days in Boston", () => {
    const d = nextDays(3, now);
    expect(d.map((x) => x.label)).toEqual(["Today", "Tomorrow", "Thursday, Jan 7"]);
    expect(d[2].value).toBe("2027-01-07");
    expect(roundedNow(new Date("2027-01-05T13:00:00Z"))).toBe("08:00");
  });

  it("names each direction's column", () => {
    expect(directionHeading(["Green-E"], 0)).toBe("Westbound");
    expect(directionHeading(["Green-D", "Green-E"], 1)).toBe("Eastbound");
    expect(directionHeading(["Red"], 1)).toBe("To Alewife");
    expect(directionHeading(["Green-B", "Red"], 0)).toBe("Westbound · To Ashmont/Braintree");
    expect(directionHeading([], 1)).toBe("Inbound");
  });
});
