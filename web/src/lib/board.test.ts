import { arrivalBoard, chipLabel, type Arrival } from "@/lib/network";

const t = (m: number) => `2027-01-05T08:${String(m).padStart(2, "0")}:00-05:00`;
const a = (route_id: string, dir: number, m: number, extra: Partial<Arrival> = {}): Arrival => ({
  route_id,
  direction_id: dir,
  headsign: null,
  arrival_time: t(m),
  departure_time: t(m),
  time: t(m),
  status: null,
  ...extra,
});

describe("departure board", () => {
  it("puts each line's directions side by side and buses in their own section (Ashmont)", () => {
    const bus = { route_kind: "bus", route_short: "21", route_color: "#FFC72C" };
    const board = arrivalBoard([
      a("21", 0, 1, { ...bus, headsign: "Forest Hills" }),
      a("21", 0, 9, { ...bus, headsign: "Forest Hills" }),
      a("21", 0, 19, { ...bus, headsign: "Forest Hills" }),
      a("Red", 1, 5, { direction_name: "Alewife", headsign: "Alewife" }),
      a("Mattapan", 0, 3, { direction_name: "Mattapan" }),
      a("Red", 1, 2, { direction_name: "Alewife", headsign: "Alewife" }),
    ]);
    expect(board.lines.map((l) => l.line)).toEqual(["Red", "Mattapan"]);
    expect(board.lines[0].columns).toHaveLength(1);
    expect(board.lines[0].columns[0].heading).toBe("To Alewife");
    expect(board.lines[0].columns[0].rows.map((r) => r.time)).toEqual([t(2), t(5)]); // soonest first
    expect(board.others).toHaveLength(1);
    expect(board.others[0].title).toBe("Buses");
    expect(board.others[0].rows).toHaveLength(2); // next two per route and direction
  });

  it("leaves out trips that end at this stop", () => {
    const board = arrivalBoard([
      a("Red", 0, 1, { departure_time: null, headsign: "Ashmont" }), // arriving at the terminus
      a("Red", 1, 2, { headsign: "Alewife", direction_name: "Alewife" }),
      a("Red", 1, 0, { arrival_time: null, departure_time: null, time: null, status: "Boarding" }),
    ]);
    expect(board.lines[0].columns.map((c) => c.heading)).toEqual(["To Alewife"]);
    expect(board.lines[0].columns[0].rows).toHaveLength(2);
  });

  it("calls Green Line directions westbound and eastbound, across branches", () => {
    const board = arrivalBoard([a("Green-B", 0, 1), a("Green-D", 0, 2), a("Green-E", 1, 3), a("Orange", 1, 4, { direction_name: "Oak Grove" })]);
    const green = board.lines.find((l) => l.line === "Green")!;
    expect(green.columns.map((c) => c.heading)).toEqual(["Westbound", "Eastbound"]);
    expect(green.columns[0].rows.map((r) => r.route_id)).toEqual(["Green-B", "Green-D"]);
    expect(board.lines.find((l) => l.line === "Orange")!.columns[0].heading).toBe("To Oak Grove");
  });

  it("labels chips the way riders say them", () => {
    expect(chipLabel({ route_id: "Green-E" })).toBe("E");
    expect(chipLabel({ route_id: "742", route_short: "SL2" })).toBe("SL2");
    expect(chipLabel({ route_id: "CR-Fairmount", route_name: "Fairmount Line", route_kind: "commuter_rail" })).toBe("Fairmount");
  });
});
