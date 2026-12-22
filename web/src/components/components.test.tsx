import { fireEvent, render, screen } from "@testing-library/react";
import { HourlyChart } from "@/components/HourlyChart";
import { LineStatusBoard } from "@/components/LineStatusBoard";
import { StationSearch } from "@/components/StationSearch";
import { SweetSpotChart } from "@/components/SweetSpotChart";
import { TripCard } from "@/components/TripCard";
import type { Station } from "@/lib/network";
import type { SweetSpot, Trip } from "@/lib/types";

const trip: Trip = {
  origin: "place-lngmd",
  destination: "place-alfcl",
  arrive_by: "2027-01-05T09:00:00-05:00",
  confidence: 0.9,
  leave_by: "2027-01-05T08:01-05:00",
  legs: [
    {
      line: "Green",
      routes: ["Green-E"],
      direction_id: 1,
      origin: "place-lngmd",
      destination: "place-pktrm",
      board_by: "2027-01-05T08:06-05:00",
      arrive_by: "2027-01-05T08:31-05:00",
      journey_minutes: { p50: 18.2, p80: 21.0, p90: 24.6, p95: 27.0 },
      scheduled_ride_minutes: 14.0,
      scheduled_headway_minutes: 7.5,
    },
    {
      line: "Red",
      routes: ["Red"],
      direction_id: 1,
      origin: "place-pktrm",
      destination: "place-alfcl",
      board_by: "2027-01-05T08:34-05:00",
      arrive_by: "2027-01-05T09:00-05:00",
      journey_minutes: { p50: 20.1, p80: 23.4, p90: 25.9, p95: 28.8 },
      scheduled_ride_minutes: 17.0,
      scheduled_headway_minutes: 6.0,
    },
  ],
  transfers: 1,
  transfer_minutes: 3,
  door_to_door_minutes: { typical: 47, bad_day: 63 },
  schedule: { leave_by: "2027-01-05T08:03-05:00", extra_buffer_minutes: 1.6 },
  conditions: { day_type: "weekday", weather: "forecast", recent_delays: "typical for this line and hour" },
  summary: "",
  model_run: "20261222T085129Z",
};
const names = { "place-lngmd": "Longwood Medical Area", "place-pktrm": "Park Street", "place-alfcl": "Alewife" };

describe("TripCard", () => {
  it("lays out the journey: leave time, each leg with its branch, the change, and the totals", () => {
    render(<TripCard trip={trip} names={names} walkTo={5} />);
    expect(screen.getByText("Leave by 8:01 AM")).toBeInTheDocument();
    expect(screen.getByText(/at least 90% of days/)).toBeInTheDocument();
    expect(screen.getByText("Green Line E")).toBeInTheDocument();
    expect(screen.getByText("toward Medford/Tufts")).toBeInTheDocument();
    expect(screen.getByText("toward Alewife")).toBeInTheDocument();
    expect(screen.getByText(/Change at Park Street \(arrive by 8:31 AM, 3 min/)).toBeInTheDocument();
    expect(screen.getByText("47 min")).toBeInTheDocument();
    expect(screen.getByText("63 min")).toBeInTheDocument();
    expect(screen.getByText(/Walk 5 min to Longwood Medical Area/)).toBeInTheDocument();
    expect(screen.getByText(/Real trips need/)).toBeInTheDocument(); // timetable comparison
  });

  it("says any of several Green branches will do, and warns about elevators on the route", () => {
    const trunk = { ...trip, transfers: 0, legs: [{ ...trip.legs[0], routes: ["Green-B", "Green-C", "Green-D"], direction_id: 1 }] };
    const access = [
      { alert_id: "1", effect: "ELEVATOR_CLOSURE", header: "Park Street elevator 804 unavailable", stops: ["place-pktrm"] },
      { alert_id: "2", effect: "ELEVATOR_CLOSURE", header: "Wonderland elevator out", stops: ["place-wondl"] },
    ];
    render(<TripCard trip={trunk} names={names} access={access} />);
    expect(screen.getByText("Green Line (B, C or D)")).toBeInTheDocument();
    expect(screen.getByText(/take any B, C or D train/)).toBeInTheDocument();
    expect(screen.getByText("Park Street elevator 804 unavailable")).toBeInTheDocument();
    expect(screen.queryByText("Wonderland elevator out")).not.toBeInTheDocument();
  });
});

const stations: Station[] = [
  { id: "place-lngmd", name: "Longwood Medical Area", lines: ["Green"] },
  { id: "place-pktrm", name: "Park Street", lines: ["Red", "Green"] },
  { id: "place-prmnl", name: "Prudential", lines: ["Green"] },
  { id: "place-alfcl", name: "Alewife", lines: ["Red"] },
];

describe("StationSearch", () => {
  it("suggests as you type, understands nicknames, and submits the station id", () => {
    const { container } = render(
      <form>
        <StationSearch stations={stations} name="origin" label="From" />
      </form>,
    );
    const box = screen.getByRole("combobox");
    fireEvent.change(box, { target: { value: "p" } });
    const options = screen.getAllByRole("option");
    expect(options.map((o) => o.textContent)).toEqual(["Park Street", "Prudential"]);
    fireEvent.keyDown(box, { key: "ArrowDown" });
    fireEvent.keyDown(box, { key: "Enter" });
    expect(container.querySelector<HTMLInputElement>('input[name="origin"]')!.value).toBe("place-prmnl");
    expect(box).toHaveValue("Prudential");

    fireEvent.change(box, { target: { value: "LMA" } });
    expect(screen.getByRole("option")).toHaveTextContent("Longwood Medical Area");
    fireEvent.mouseDown(screen.getByRole("option"));
    expect(container.querySelector<HTMLInputElement>('input[name="origin"]')!.value).toBe("place-lngmd");

    fireEvent.change(box, { target: { value: "zzz" } });
    expect(screen.getByText(/No subway station matches/)).toBeInTheDocument();
    expect(container.querySelector<HTMLInputElement>('input[name="origin"]')!.value).toBe("");
  });
});

describe("charts and status", () => {
  it("draws one bar per hour with data", () => {
    render(
      <HourlyChart
        label="test"
        low={0.5}
        high={1}
        points={[
          { hour: 7, value: 0.9 },
          { hour: 8, value: null },
          { hour: 9, value: 0.6 },
        ]}
      />,
    );
    expect(screen.getAllByTestId("bar")).toHaveLength(2);
  });

  it("points out the quickest arrival time", () => {
    const pt = (t: string, allow: number) => ({
      arrive_by: `2027-01-05T${t}:00-05:00`,
      leave_by: "2027-01-05T07:00-05:00",
      typical_minutes: allow - 10,
      bad_day_minutes: allow + 5,
      minutes_to_allow: allow,
    });
    const data: SweetSpot = {
      origin: "a",
      destination: "b",
      day: "2027-01-05",
      confidence: 0.9,
      points: [pt("08:30", 60), pt("08:45", 64), pt("09:00", 66), pt("09:15", 58)],
      best: pt("09:15", 58),
    };
    render(<SweetSpotChart data={data} chosen="2027-01-05T09:00" />);
    expect(screen.getByText("9:15 AM")).toBeInTheDocument();
    expect(screen.getByText(/8 min less than 9:00 AM/)).toBeInTheDocument();
  });

  it("shows each line's status and the alert behind it", () => {
    render(
      <LineStatusBoard
        rows={[
          { route_id: "Red", status: "normal", headlines: [] },
          { route_id: "Blue", status: "delays", headlines: ["Blue Line: delays of about 15 minutes"] },
          { route_id: "Green-E", status: "notice", headlines: ["Symphony closed"] },
        ]}
      />,
    );
    expect(screen.getByText("1 line with delays or disruptions")).toBeInTheDocument();
    expect(screen.getByText("Green Line E")).toBeInTheDocument();
    expect(screen.getByText("Blue Line: delays of about 15 minutes")).toBeInTheDocument();
    expect(screen.getByText("Good service")).toBeInTheDocument();
  });
});
