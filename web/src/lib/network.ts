// The subway as riders see it: lines, Green Line branches, directions, colours, and station
// search. Pure helpers, shared by server and client components (tested in network.test.ts).

export type RouteInfo = {
  id: string;
  line: string; // the trunk the model and the reliability marts use ("Green" for B-E)
  name: string;
  short: string; // the letter or initial on the chip
  color: string;
  text: string;
  directions: [string, string]; // direction_id 0, 1 (MBTA direction_destinations)
};

export const SUBWAY: RouteInfo[] = [
  { id: "Red", line: "Red", name: "Red Line", short: "RL", color: "#DA291C", text: "#fff", directions: ["Ashmont/Braintree", "Alewife"] },
  { id: "Orange", line: "Orange", name: "Orange Line", short: "OL", color: "#ED8B00", text: "#fff", directions: ["Forest Hills", "Oak Grove"] },
  { id: "Blue", line: "Blue", name: "Blue Line", short: "BL", color: "#003DA5", text: "#fff", directions: ["Bowdoin", "Wonderland"] },
  { id: "Green-B", line: "Green", name: "Green Line B", short: "B", color: "#00843D", text: "#fff", directions: ["Boston College", "Government Center"] },
  { id: "Green-C", line: "Green", name: "Green Line C", short: "C", color: "#00843D", text: "#fff", directions: ["Cleveland Circle", "Government Center"] },
  { id: "Green-D", line: "Green", name: "Green Line D", short: "D", color: "#00843D", text: "#fff", directions: ["Riverside", "Union Square"] },
  { id: "Green-E", line: "Green", name: "Green Line E", short: "E", color: "#00843D", text: "#fff", directions: ["Heath Street", "Medford/Tufts"] },
  { id: "Mattapan", line: "Mattapan", name: "Mattapan Trolley", short: "M", color: "#DA291C", text: "#fff", directions: ["Mattapan", "Ashmont"] },
];
export const ROUTE_BY_ID: Record<string, RouteInfo> = Object.fromEntries(SUBWAY.map((r) => [r.id, r]));
export const LINE_COLOR: Record<string, string> = {
  Red: "#DA291C",
  Orange: "#ED8B00",
  Blue: "#003DA5",
  Green: "#00843D",
  Mattapan: "#DA291C",
  ...Object.fromEntries(SUBWAY.map((r) => [r.id, r.color])),
};
export const LINE_ROUTES: Record<string, string[]> = {
  Red: ["Red"],
  Orange: ["Orange"],
  Blue: ["Blue"],
  Green: ["Green-B", "Green-C", "Green-D", "Green-E"],
  Mattapan: ["Mattapan"],
};

/** "B, C or D" from ["Green-B", "Green-C", "Green-D"]; "" for non-Green or unknown. */
export function branchLetters(routes: string[]): string {
  const letters = routes.filter((r) => r.startsWith("Green-")).map((r) => r.slice(6)).sort();
  if (letters.length <= 1) return letters.join("");
  return `${letters.slice(0, -1).join(", ")} or ${letters[letters.length - 1]}`;
}

/** Which way to ride: "toward Alewife", "toward Heath Street", "westbound". */
export function towardLabel(line: string, direction: number, routes: string[] = []): string {
  if (line === "Green") {
    if (routes.length === 1 && ROUTE_BY_ID[routes[0]]) {
      return `toward ${ROUTE_BY_ID[routes[0]].directions[direction]}`;
    }
    return direction === 0 ? "westbound" : "eastbound";
  }
  const r = ROUTE_BY_ID[line];
  return r ? `toward ${r.directions[direction]}` : "";
}

/** "Green Line E", "Green Line (B, C or D)", "Red Line". */
export function legName(line: string, routes: string[] = []): string {
  if (line !== "Green") return ROUTE_BY_ID[line]?.name ?? `${line} Line`;
  const letters = branchLetters(routes);
  if (!letters) return "Green Line";
  return routes.length === 1 ? `Green Line ${letters}` : `Green Line (${letters})`;
}

// ---------- stations ----------
export type PlannerStationRow = { line: string; station_id: string; name?: string | null };
export type Station = { id: string; name: string; lines: string[] };

const LINE_ORDER = ["Red", "Orange", "Blue", "Green", "Mattapan"];

export function groupStations(rows: PlannerStationRow[]): Station[] {
  const by = new Map<string, Station>();
  for (const r of rows) {
    const s = by.get(r.station_id) ?? { id: r.station_id, name: r.name ?? r.station_id, lines: [] };
    if (!s.lines.includes(r.line)) s.lines.push(r.line);
    by.set(r.station_id, s);
  }
  for (const s of by.values()) s.lines.sort((a, b) => LINE_ORDER.indexOf(a) - LINE_ORDER.indexOf(b));
  return [...by.values()].sort((a, b) => a.name.localeCompare(b.name));
}

// What people type instead of the official name.
const ALIASES: Record<string, string[]> = {
  "place-lngmd": ["lma", "longwood medical"],
  "place-dwnxg": ["dtx", "downtown"],
  "place-gover": ["gov center", "govt center"],
  "place-chmnl": ["mgh", "charles"],
  "place-jfk": ["jfk", "umass"],
  "place-pktrm": ["park st"],
  "place-sstat": ["south sta"],
  "place-north": ["north sta", "td garden"],
  "place-bbsta": ["back bay"],
  "place-hymnl": ["hynes", "icon"],
  "place-masta": ["mass ave"],
  "place-bucen": ["bu central"],
  "place-buest": ["bu east"],
  "place-aport": ["logan", "airport"],
  "place-nuniv": ["northeastern", "neu"],
  "place-mfa": ["mfa", "museum of fine arts"],
  "place-harsq": ["harvard square"],
  "place-knncl": ["kendall", "mit"],
  "place-tumnl": ["tufts medical"],
  "place-mdftf": ["tufts", "medford"],
};

const norm = (s: string) =>
  s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, " ").trim();

/** Ranked matches: name starts with the query, then a word does, then an alias, then anywhere. */
export function searchStations(stations: Station[], query: string, limit = 8): Station[] {
  const q = norm(query);
  if (!q) return [];
  const scored: [number, Station][] = [];
  for (const s of stations) {
    const n = norm(s.name);
    let score = -1;
    if (n.startsWith(q)) score = 0;
    else if (n.split(" ").some((w) => w.startsWith(q))) score = 1;
    else if ((ALIASES[s.id] ?? []).some((a) => norm(a).startsWith(q))) score = 2;
    else if (n.includes(q)) score = 3;
    if (score >= 0) scored.push([score, s]);
  }
  scored.sort((a, b) => a[0] - b[0] || a[1].name.localeCompare(b[1].name));
  return scored.slice(0, limit).map(([, s]) => s);
}

// ---------- reliability in plain words ----------
export type Grade = { letter: "A" | "B" | "C" | "D" | "F"; words: string; color: string };

/**
 * A grade from headway adherence: how often the next train came within 1.5x the scheduled
 * gap. Segment on-time rates are 96-99% on every line, so they cannot tell lines apart; the
 * gap between trains is what riders feel.
 */
export function grade(headwayAdherence: number | null | undefined): Grade | null {
  if (headwayAdherence === null || headwayAdherence === undefined) return null;
  const h = headwayAdherence;
  if (h >= 0.9) return { letter: "A", words: "Very dependable", color: "#15803d" };
  if (h >= 0.85) return { letter: "B", words: "Dependable", color: "#4d7c0f" };
  if (h >= 0.8) return { letter: "C", words: "Usually fine", color: "#a16207" };
  if (h >= 0.75) return { letter: "D", words: "Often irregular", color: "#c2410c" };
  return { letter: "F", words: "Unreliable", color: "#b91c1c" };
}

type Bucket = { time_bucket: number } & Record<string, number | string | null>;

/** 15-minute buckets -> one value per service hour (5 AM to midnight), the mean of buckets. */
export function hourly(buckets: Bucket[], key: string, fromHour = 5, toHour = 23) {
  const out: { hour: number; value: number | null }[] = [];
  for (let h = fromHour; h <= toHour; h++) {
    const vals = buckets
      .filter((b) => Math.floor(b.time_bucket / 4) === h && typeof b[key] === "number")
      .map((b) => b[key] as number);
    out.push({ hour: h, value: vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null });
  }
  return out;
}

export function hourLabel(h: number): string {
  const hh = ((h + 11) % 12) + 1;
  return `${hh} ${h < 12 || h === 24 ? "AM" : "PM"}`;
}

/** The best and worst service hours by a value (higher is better), ignoring empty hours. */
export function bestWorst(points: { hour: number; value: number | null }[]) {
  const known = points.filter((p) => p.value !== null) as { hour: number; value: number }[];
  if (!known.length) return null;
  const best = known.reduce((a, b) => (b.value > a.value ? b : a));
  const worst = known.reduce((a, b) => (b.value < a.value ? b : a));
  return { best, worst };
}

/**
 * Column heading for arrivals in one direction at a station: "Westbound" for Green trains,
 * "To Alewife" for Red, and both joined where lines meet ("To Ashmont/Braintree · Westbound").
 */
export function directionHeading(routes: string[], direction: number): string {
  const parts: string[] = [];
  for (const id of routes) {
    const r = ROUTE_BY_ID[id];
    const part = !r ? `Direction ${direction}` : r.line === "Green" ? (direction === 0 ? "Westbound" : "Eastbound") : `To ${r.directions[direction]}`;
    if (!parts.includes(part)) parts.push(part);
  }
  return parts.join(" · ") || (direction === 0 ? "Outbound" : "Inbound");
}

// ---------- arrivals at a station, grouped the way riders read a departure board ----------
export type Arrival = {
  route_id: string | null;
  route_name?: string | null;
  route_short?: string | null;
  route_kind?: string | null;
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

export type ArrivalBoard = {
  lines: { line: string; name: string; color: string; columns: { heading: string; rows: Arrival[] }[] }[];
  others: { kind: "silver_line" | "commuter_rail" | "bus" | "ferry"; title: string; rows: Arrival[] }[];
};

const OTHER_TITLES = { silver_line: "Silver Line", commuter_rail: "Commuter Rail", bus: "Buses", ferry: "Ferries" } as const;

/**
 * Departures only (trips ending at this stop are left out). Subway lines first, each with its two directions side by side (Green: Westbound and
 * Eastbound; other lines: "To <terminus>"); then Silver Line, Commuter Rail, buses and ferries,
 * the next two departures of each route and direction.
 */
export function arrivalBoard(rows: Arrival[], perColumn = 4, perRouteDirection = 2): ArrivalBoard {
  const timeOf = (a: Arrival) => a.time ?? a.arrival_time ?? a.departure_time ?? "";
  // a trip ending here has an arrival but no departure: nobody boards it, so it is not shown
  const boardable = rows.filter((a) => a.departure_time || !a.arrival_time || a.status);
  const sorted = [...boardable].sort((a, b) => timeOf(a).localeCompare(timeOf(b)));
  const lines: ArrivalBoard["lines"] = [];
  for (const line of ["Red", "Mattapan", "Orange", "Blue", "Green"]) {
    const mine = sorted.filter((a) => a.route_id && (ROUTE_BY_ID[a.route_id]?.line === line));
    if (!mine.length) continue;
    const columns = [0, 1]
      .map((dir) => {
        const list = mine.filter((a) => a.direction_id === dir);
        const heading =
          line === "Green"
            ? dir === 0
              ? "Westbound"
              : "Eastbound"
            : `To ${list[0]?.direction_name ?? ROUTE_BY_ID[line]?.directions[dir] ?? (dir ? "inbound" : "outbound")}`;
        return { heading, rows: list.slice(0, perColumn) };
      })
      .filter((c) => c.rows.length);
    lines.push({ line, name: line === "Green" ? "Green Line" : (ROUTE_BY_ID[line]?.name ?? line), color: LINE_COLOR[line], columns });
  }
  const others: ArrivalBoard["others"] = [];
  for (const kind of ["silver_line", "commuter_rail", "bus", "ferry"] as const) {
    const mine = sorted.filter((a) => a.route_kind === kind);
    if (!mine.length) continue;
    const seen = new Map<string, number>();
    const kept = mine.filter((a) => {
      const k = `${a.route_id}:${a.direction_id}`;
      const n = (seen.get(k) ?? 0) + 1;
      seen.set(k, n);
      return n <= perRouteDirection;
    });
    others.push({ kind, title: OTHER_TITLES[kind], rows: kept });
  }
  return { lines, others };
}

/** Short label for a route chip: "SL1", "39", "Fairmount", "E". */
export function chipLabel(r: { route_id: string | null; route_short?: string | null; route_name?: string | null; route_kind?: string | null }): string {
  if (r.route_id && ROUTE_BY_ID[r.route_id]) return ROUTE_BY_ID[r.route_id].short;
  if (r.route_short) return r.route_short;
  if (r.route_kind === "commuter_rail") return (r.route_name ?? r.route_id ?? "CR").replace(/ Line$/, "");
  return r.route_name ?? r.route_id ?? "?";
}
