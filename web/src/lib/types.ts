// Shapes returned by the TransitIQ API (api/src/transitiq_api/routers/*).
export type LeaveBy = {
  line: string;
  direction_id: number;
  origin: string;
  destination: string;
  arrive_by: string;
  confidence: number;
  leave_by: string;
  be_on_platform_by: string;
  journey_minutes: { p50: number; p80: number; p90: number; p95: number };
  door_to_door_minutes: { typical: number; bad_day: number };
  schedule: {
    ride_minutes: number | null;
    headway_minutes: number | null;
    leave_by: string | null;
    extra_buffer_minutes: number | null;
  };
  conditions: {
    day_type: string;
    weather: string;
    alerts: { delay_alerts: number; disruption_alerts: number; alert_max_severity: number } | string;
    recent_delays: string;
  };
  summary: string;
  model_run: string;
};

export type PlannerStation = { line: string; station_id: string; name?: string | null };

export type Route = {
  route_id: string;
  route_name: string;
  route_short_name: string | null;
  mode: string;
  color: string | null;
};

export type RouteDetail = Route & {
  day_type: string;
  overall: {
    on_time_rate: number | null;
    headway_adherence: number | null;
    bunching_events: number | null;
    judged_trips: number | null;
    ghost_trips: number | null;
    ghost_rate: number | null;
  };
  by_time_bucket: {
    time_bucket: number;
    bucket_start: string;
    on_time_rate: number | null;
    headway_adherence: number | null;
    bunching_index: number | null;
    ghost_rate: number | null;
  }[];
};

export type StationDetail = {
  station_id: string;
  stop_name: string;
  municipality: string | null;
  wheelchair_boarding: number | null;
  in_current_gtfs: boolean;
  day_type: string;
  wait_by_time_bucket: {
    time_bucket: number;
    bucket_start: string;
    expected_wait_seconds: number | null;
    wait_p90_seconds: number | null;
  }[];
  outages_now: Outage[];
};

export type Outage = {
  facility_id: string;
  facility_type: string;
  facility_name: string;
  station_id?: string;
  station_name?: string | null;
  start_ts: string;
  end_ts: string | null;
};

export type Prediction = {
  route_id: string | null;
  route_name?: string | null;
  route_short?: string | null;
  route_kind?: NetworkRoute["kind"] | null;
  route_color?: string | null;
  route_text_color?: string | null;
  direction_id: number | null;
  direction_name?: string | null;
  headsign: string | null;
  arrival_time: string | null;
  departure_time: string | null;
  time?: string | null;
  status: string | null;
};

export type Vehicle = {
  vehicle_id: string;
  label: string | null;
  direction_id: number | null;
  lat: number | null;
  lon: number | null;
  bearing: number | null;
  current_status: string | null;
  stop_id?: string | null;
  route_id?: string | null;
  updated_at: string | null;
};

export type TripLeg = {
  line: string;
  routes: string[];
  direction_id: number;
  origin: string;
  destination: string;
  board_by: string;
  arrive_by: string;
  journey_minutes: { p50: number; p80: number; p90: number; p95: number };
  scheduled_ride_minutes: number | null;
  scheduled_headway_minutes: number | null;
  pieced_from?: number; // >1: timed from shorter rides on the same train (D-035)
};

export type Trip = {
  origin: string;
  destination: string;
  arrive_by: string;
  confidence: number;
  leave_by: string;
  legs: TripLeg[];
  transfers: number;
  transfer_minutes: number;
  door_to_door_minutes: { typical: number; bad_day: number };
  schedule: { leave_by: string | null; extra_buffer_minutes: number | null };
  conditions: { day_type: string; weather: string; recent_delays: string };
  summary: string;
  model_run: string;
  label?: string; // "Best", "Fewer changes", "Alternative" (from /v1/planner/trips)
  depart_at?: string;
};

export type TripOptionsResponse = { mode: "arrive" | "depart"; options: Trip[] };

export type SweetSpotPoint = {
  arrive_by: string;
  leave_by: string;
  typical_minutes: number;
  bad_day_minutes: number;
  minutes_to_allow: number;
};

export type SweetSpot = {
  origin: string;
  destination: string;
  day: string;
  confidence: number;
  points: SweetSpotPoint[];
  best: SweetSpotPoint;
};

export type LineStatus = { route_id: string; status: "normal" | "notice" | "delays" | "major"; headlines: string[] };

export type AccessAlert = { alert_id: string; effect: string; header: string; stops: string[] };

export type NetworkRoute = {
  route_id: string;
  short_name: string | null;
  long_name: string | null;
  name: string;
  kind: "subway" | "light_rail" | "silver_line" | "bus" | "commuter_rail" | "ferry" | "other";
  color: string;
  text_color: string;
  directions: string[];
  sort_order: number | null;
};

export type NetworkStation = { station_id: string; name: string; lat: number; lon: number; wheelchair: boolean };

export type RouteNetwork = {
  route_id: string;
  patterns: { pattern_id: string; name: string; direction_id: number; headsign: string; stops: string[]; shape: [number, number][] }[];
  stations: NetworkStation[];
  platforms: Record<string, string>; // platform stop id -> station id
};

export type JourneyPlace = { name?: string; label?: string; stop_id?: string; station_id?: string; lat: number; lon: number };

export type JourneyLeg =
  | { kind: "walk"; depart: string; arrive: string; minutes: number; from: JourneyPlace | Record<string, never>; to: JourneyPlace | Record<string, never> }
  | {
      kind: "ride";
      mode: "bus" | "subway" | "light_rail" | "commuter_rail" | "ferry" | "silver_line" | "other";
      route_id: string;
      route_short: string | null;
      route_name: string | null;
      color: string;
      text_color: string;
      headsign: string;
      direction_id: number;
      depart: string;
      arrive: string;
      minutes: number;
      stops: number;
      from: JourneyPlace;
      to: JourneyPlace;
      path: [number, number][];
      reliability: { extra_minutes: number } | null;
    };

export type Journey = {
  depart: string;
  arrive: string;
  minutes: number;
  walk_minutes: number;
  transfers: number;
  modes: string[];
  legs: JourneyLeg[];
  reliability: { subway_legs: number; subway_legs_checked: number; extra_minutes: number; safe_depart: string; confidence: number };
};

export type JourneysResponse = {
  from: { label: string; lat: number; lon: number; source: string; alternatives: { label: string; lat: number; lon: number }[] };
  to: { label: string; lat: number; lon: number; source: string; alternatives: { label: string; lat: number; lon: number }[] };
  mode: "depart" | "arrive";
  when: string;
  options: Journey[];
};
