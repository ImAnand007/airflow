/** Results from documentation/BENCHMARKS.md (22 dec 2026) and the baseline of documentation/CHANGELOG.md (18 dec 2026). */
export type RowId = "spoken" | "spanish" | "english" | "written" | "run1" | "run2" | "run3" | "run4" | "finderFirst" | "ownOrder";
export type ChoiceId = "live" | "rules" | "spoken" | "apps" | "web" | "sight" | "clicks" | "difficult" | "background";
export type ResultRow = { id: RowId; passed: number; total: number };
export type Timing =
  | { kind: "firstAction"; milliseconds: number; p90Milliseconds: number }
  | { kind: "medians"; values: { id: "group" | "es" | "en"; seconds: number }[] }
  | { kind: "range"; fromSeconds: number; toSeconds: number }
  | { kind: "latency"; milliseconds: number }
  | { kind: "told"; id: "live" | "rules" };
export type Stamp = "launch" | "baseline";
export type Choice = { id: ChoiceId; stamp: Stamp; rows: ResultRow[]; timing: Timing };

export const CHOICES: Choice[] = [
  {
    id: "live",
    stamp: "launch",
    rows: [
      { id: "run1", passed: 8, total: 15 },
      { id: "run2", passed: 6, total: 15 },
      { id: "run3", passed: 8, total: 15 },
      { id: "run4", passed: 10, total: 15 },
    ],
    timing: { kind: "told", id: "live" },
  },
  {
    id: "rules",
    stamp: "launch",
    rows: [
      { id: "spanish", passed: 50, total: 62 },
      { id: "english", passed: 52, total: 62 },
    ],
    timing: { kind: "told", id: "rules" },
  },
  {
    id: "spoken",
    stamp: "baseline",
    rows: [{ id: "spoken", passed: 49, total: 50 }],
    timing: { kind: "firstAction", milliseconds: 191, p90Milliseconds: 414 },
  },
  {
    id: "apps",
    stamp: "baseline",
    rows: [
      { id: "spanish", passed: 35, total: 36 },
      { id: "english", passed: 36, total: 36 },
    ],
    timing: { kind: "medians", values: [{ id: "group", seconds: 3.0 }] },
  },
  {
    id: "web",
    stamp: "baseline",
    rows: [
      { id: "spanish", passed: 53, total: 54 },
      { id: "english", passed: 51, total: 54 },
    ],
    timing: { kind: "medians", values: [{ id: "es", seconds: 2.4 }, { id: "en", seconds: 2.2 }] },
  },
  {
    id: "sight",
    stamp: "baseline",
    rows: [
      { id: "spanish", passed: 33, total: 36 },
      { id: "english", passed: 32, total: 36 },
    ],
    timing: { kind: "medians", values: [{ id: "group", seconds: 1.3 }] },
  },
  {
    id: "clicks",
    stamp: "baseline",
    rows: [{ id: "written", passed: 10, total: 10 }],
    timing: { kind: "latency", milliseconds: 214 },
  },
  {
    id: "difficult",
    stamp: "baseline",
    rows: [
      { id: "run1", passed: 9, total: 28 },
      { id: "run2", passed: 12, total: 28 },
      { id: "run3", passed: 8, total: 28 },
      { id: "run4", passed: 12, total: 28 },
    ],
    timing: { kind: "range", fromSeconds: 3.5, toSeconds: 3.9 },
  },
  {
    id: "background",
    stamp: "baseline",
    rows: [
      { id: "finderFirst", passed: 11, total: 13 },
      { id: "ownOrder", passed: 9, total: 13 },
    ],
    timing: { kind: "medians", values: [{ id: "group", seconds: 0.9 }] },
  },
];

export const HIGHLIGHTS = [
  { value: "8, 6, 8, 10", id: "live" },
  { value: "50/62, 52/62", id: "rules" },
  { value: "9, 12, 8, 12", id: "difficult" },
] as const;

export function share(row: ResultRow): number {
  return row.passed / row.total;
}

export function formatCount(row: ResultRow): string {
  return `${row.passed}/${row.total}`;
}

export function seconds(value: number): string {
  return `${value.toFixed(1)} s`;
}
