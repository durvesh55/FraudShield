import type { Level } from "@/lib/types";

export const LEVELS: Level[] = ["LOW", "MEDIUM", "HIGH", "CRITICAL"];
export const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

/** One hour of one weekday (1 is Monday), with its transactions counted by risk level. */
export type HourCell = { weekday: number; hour: number } & Record<Level, number>;

/** One column in the scene: parts are stacked from the ground up. */
export interface Tower { col: number; row: number; parts: { level: Level; size: number }[]; title: string; detail: string }
export interface Skyline { towers: Tower[]; cols: number; rows: number; /** Size drawn at full height. */ full: number; colLabels: { at: number; text: string }[]; rowLabels: string[] }

const clock = (h: number) => `${String(h % 24).padStart(2, "0")}:00`;
const totalOf = (c: HourCell) => LEVELS.reduce((n, l) => n + c[l], 0);
const when = (c: HourCell) => `${DAYS[c.weekday - 1]}, ${clock(c.hour)} to ${clock(c.hour + 1)}`;

export function weekSkyline(cells: HourCell[]): Skyline {
  return {
    cols: 24, rows: 7, full: Math.max(1, ...cells.map(totalOf)),
    rowLabels: DAYS.map((d) => d.slice(0, 3)), colLabels: [0, 6, 12, 18].map((h) => ({ at: h, text: clock(h) })),
    towers: cells.map((c) => {
      const n = totalOf(c);
      const risky = LEVELS.slice(1).reverse().filter((l) => c[l]).map((l) => `${c[l]} ${l.toLowerCase()} risk`);
      return {
        col: c.hour, row: c.weekday - 1, title: when(c), parts: LEVELS.filter((l) => c[l]).map((level) => ({ level, size: c[level] })),
        detail: `${n} ${n === 1 ? "transaction" : "transactions"}${risky.length ? `, ${risky.join(", ")}` : ""}`,
      };
    }),
  };
}

/** The two facts the picture is there to show, in words. */
export function weekFacts(cells: HourCell[]): { busiest: string | null; riskiest: { level: Level; when: string } | null } {
  const top = (score: (c: HourCell) => number) => cells.reduce<HourCell | null>((a, c) => (score(c) > (a ? score(a) : 0) ? c : a), null);
  const busiest = top(totalOf);
  const level = (["CRITICAL", "HIGH", "MEDIUM"] as const).find((l) => cells.some((c) => c[l] > 0));
  const risky = level && top((c) => c[level]);
  return { busiest: busiest && when(busiest), riskiest: level && risky ? { level, when: when(risky) } : null };
}

const PER_ROW = 24;
/** One tower per scored event, in order; height is the risk score. */
export function eventSkyline(events: { risk_score: number | null; risk_level: Level | null; title: string }[]): Skyline {
  const scored = events.filter((e) => e.risk_level !== null);
  return {
    cols: scored.length > 12 ? PER_ROW : 12, rows: Math.max(1, Math.ceil(scored.length / PER_ROW)), full: 100, colLabels: [], rowLabels: [],
    towers: scored.map((e, i) => ({ col: i % PER_ROW, row: Math.floor(i / PER_ROW), parts: [{ level: e.risk_level!, size: e.risk_score ?? 0 }], title: e.title.replace(" · ", ": "), detail: `Risk score ${e.risk_score ?? 0}` })),
  };
}
