import { bestWorst, branchLetters, grade, groupStations, hourly, legName, searchStations, towardLabel } from "@/lib/network";
import { countdown, dayLabel } from "@/lib/format";

describe("lines and branches", () => {
  it("names branches the way riders say them", () => {
    expect(branchLetters(["Green-D", "Green-B", "Green-C"])).toBe("B, C or D");
    expect(branchLetters(["Green-E"])).toBe("E");
    expect(branchLetters(["Red"])).toBe("");
    expect(legName("Green", ["Green-E"])).toBe("Green Line E");
    expect(legName("Green", ["Green-B", "Green-C"])).toBe("Green Line (B or C)");
    expect(legName("Red")).toBe("Red Line");
  });

  it("gives the direction by terminus, or east/west on the shared Green trunk", () => {
    expect(towardLabel("Red", 1)).toBe("toward Alewife");
    expect(towardLabel("Orange", 0)).toBe("toward Forest Hills");
    expect(towardLabel("Green", 0, ["Green-E"])).toBe("toward Heath Street");
    expect(towardLabel("Green", 1, ["Green-B", "Green-C"])).toBe("eastbound");
  });
});

describe("stations", () => {
  const stations = groupStations([
    { line: "Red", station_id: "place-pktrm", name: "Park Street" },
    { line: "Green", station_id: "place-pktrm", name: "Park Street" },
    { line: "Green", station_id: "place-lngmd", name: "Longwood Medical Area" },
    { line: "Orange", station_id: "place-dwnxg", name: "Downtown Crossing" },
    { line: "Red", station_id: "place-dwnxg", name: "Downtown Crossing" },
    { line: "Green", station_id: "place-lngw", name: "Longwood" },
  ]);

  it("merges one station's lines in map order", () => {
    expect(stations.find((s) => s.id === "place-pktrm")!.lines).toEqual(["Red", "Green"]);
    expect(stations.find((s) => s.id === "place-dwnxg")!.lines).toEqual(["Red", "Orange"]);
  });

  it("ranks name starts, then word starts, then nicknames", () => {
    expect(searchStations(stations, "long").map((s) => s.name)).toEqual(["Longwood", "Longwood Medical Area"]);
    expect(searchStations(stations, "street").map((s) => s.name)).toEqual(["Park Street"]);
    expect(searchStations(stations, "lma").map((s) => s.name)).toEqual(["Longwood Medical Area"]);
    expect(searchStations(stations, "DTX").map((s) => s.name)).toEqual(["Downtown Crossing"]);
    expect(searchStations(stations, "  ")).toEqual([]);
  });
});

describe("reliability in words", () => {
  it("grades the share of trains on their scheduled gap", () => {
    expect(grade(0.91)!.letter).toBe("A");
    expect(grade(0.87)!.letter).toBe("B");
    expect(grade(0.79)!.letter).toBe("D");
    expect(grade(0.6)!.letter).toBe("F");
    expect(grade(null)).toBeNull();
  });

  it("averages 15-minute buckets into hours and finds the best and worst", () => {
    const buckets = [
      { time_bucket: 28, v: 0.8 }, // 7:00
      { time_bucket: 29, v: 0.9 }, // 7:15
      { time_bucket: 32, v: 0.6 }, // 8:00
      { time_bucket: 36, v: null }, // 9:00, no data
    ];
    const h = hourly(buckets, "v", 7, 9);
    expect(h.map((x) => x.value && Math.round(x.value * 100))).toEqual([85, 60, null]);
    const bw = bestWorst(h)!;
    expect([bw.best.hour, bw.worst.hour]).toEqual([7, 8]);
    expect(bw.best.value).toBeCloseTo(0.85);
  });
});

describe("time words", () => {
  const now = new Date("2027-01-05T13:00:00Z"); // 8:00 AM in Boston
  it("counts down and back", () => {
    expect(countdown("2027-01-05T13:23:00Z", now)).toBe("in 23 min");
    expect(countdown("2027-01-05T14:05:00Z", now)).toBe("in 1 h 5 min");
    expect(countdown("2027-01-05T12:48:00Z", now)).toBe("12 min ago");
    expect(countdown("2027-01-05T13:00:20Z", now)).toBe("now");
  });
  it("labels the day in Boston time", () => {
    expect(dayLabel("2027-01-05T09:00:00-05:00", now)).toBe("Today");
    expect(dayLabel("2027-01-06T09:00:00-05:00", now)).toBe("Tomorrow");
    expect(dayLabel("2027-01-08T09:00:00-05:00", now)).toBe("Fri, Jan 8");
  });
});
