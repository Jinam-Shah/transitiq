import { render, screen } from "@testing-library/react";
import { BucketChart } from "@/components/BucketChart";
import { LeaveByCard } from "@/components/LeaveByCard";
import type { LeaveBy } from "@/lib/types";

const answer: LeaveBy = {
  line: "Red",
  direction_id: 0,
  origin: "place-davis",
  destination: "place-pktrm",
  arrive_by: "2027-01-05T09:00:00-05:00",
  confidence: 0.9,
  leave_by: "2027-01-05T08:31-05:00",
  be_on_platform_by: "2027-01-05T08:39-05:00",
  journey_minutes: { p50: 17.2, p80: 19.7, p90: 20.5, p95: 22.6 },
  door_to_door_minutes: { typical: 25, bad_day: 31 },
  schedule: { ride_minutes: 15, headway_minutes: 9, leave_by: "2027-01-05T08:28-05:00", extra_buffer_minutes: -2.6 },
  conditions: {
    day_type: "weekday",
    weather: "forecast",
    alerts: { delay_alerts: 0, disruption_alerts: 1, alert_max_severity: 6 },
    recent_delays: "typical for this line and hour",
  },
  summary: "",
  model_run: "20261222T085129Z",
};

describe("LeaveByCard", () => {
  it("shows the answer, the spread and the timetable comparison", () => {
    render(<LeaveByCard r={answer} originName="Davis" destinationName="Park Street" />);
    expect(screen.getByText("Leave by 8:31 AM")).toBeInTheDocument();
    expect(screen.getByText(/to arrive by 9:00 AM on 90% of days/)).toBeInTheDocument();
    expect(screen.getByText("Red Line · Davis → Park Street")).toBeInTheDocument();
    expect(screen.getByText("25 min")).toBeInTheDocument(); // typical
    expect(screen.getByText("31 min")).toBeInTheDocument(); // bad days
    expect(screen.getByText("8:28 AM")).toBeInTheDocument(); // what the schedule says
    expect(screen.getByText(/over-cautious here: you can leave 3 min later/)).toBeInTheDocument();
    expect(screen.getByText(/1 disruption/)).toBeInTheDocument();
    expect(screen.getByText("22.6 min")).toBeInTheDocument(); // p95 in the spread legend
  });

  it("says so when the schedule asks for too little time, and copes without a schedule", () => {
    const later = { ...answer, schedule: { ...answer.schedule, extra_buffer_minutes: 4.2 } };
    const { unmount } = render(<LeaveByCard r={later} />);
    expect(screen.getByText(/Leave 4 min earlier than the timetable suggests/)).toBeInTheDocument();
    unmount();
    const none = { ...answer, schedule: { ride_minutes: null, headway_minutes: null, leave_by: null, extra_buffer_minutes: null } };
    render(<LeaveByCard r={none} />);
    expect(screen.queryByText(/timetable/)).not.toBeInTheDocument();
  });
});

describe("BucketChart", () => {
  it("draws one bar per bucket with data and skips missing ones", () => {
    render(
      <BucketChart
        label="On-time rate"
        points={[
          { bucket: 32, value: 0.9 },
          { bucket: 33, value: null },
          { bucket: 34, value: 1.4 }, // clipped to max
        ]}
      />,
    );
    const bars = screen.getAllByTestId("bar");
    expect(bars).toHaveLength(2);
    expect(bars[1].getAttribute("height")).toBe("120");
    expect(screen.getByRole("img", { name: "On-time rate" })).toBeInTheDocument();
  });
});
