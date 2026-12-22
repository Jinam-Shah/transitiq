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

export type GhostRow = {
  route_id: string;
  route_name: string | null;
  mode: string | null;
  judged_trips: number;
  ghost_trips: number;
  canceled_trips: number;
  ghost_rate: number | null;
  first_day: string;
  last_day: string;
};

export type GhostSummary = {
  mode: string;
  judged_trips: number;
  ghost_trips: number;
  canceled_trips: number;
  ghost_rate: number | null;
  first_day: string;
  last_day: string;
};

export type Prediction = {
  route_id: string | null;
  direction_id: number | null;
  headsign: string | null;
  arrival_time: string | null;
  departure_time: string | null;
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
  updated_at: string | null;
};
