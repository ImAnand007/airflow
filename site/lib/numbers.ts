/** Every figure the page shows. Ours were measured; the others are the best their authors publish. */
export type Row = { id: string; freefall: number; others: number; unit: string; digits: number };
export type Table = { id: "speed" | "cost" | "size"; better: "faster" | "cheaper" | "smaller"; rows: Row[] };

export const TABLES: Table[] = [
  {
    id: "speed",
    better: "faster",
    rows: [
      { id: "task", freefall: 1.6, others: 8.0, unit: "s", digits: 1 },
      { id: "sum", freefall: 1.1, others: 8.0, unit: "s", digits: 1 },
      { id: "press", freefall: 0.1, others: 0.5, unit: "s", digits: 2 },
      { id: "planner", freefall: 0.55, others: 1.6, unit: "s", digits: 2 },
    ],
  },
  { id: "cost", better: "cheaper", rows: [{ id: "onetask", freefall: 0.003, others: 0.02, unit: "$", digits: 3 }] },
  { id: "size", better: "smaller", rows: [{ id: "download", freefall: 1.5, others: 2.2, unit: "gb", digits: 1 }] },
];

export const OWN = [
  { value: "81-94 ms", id: "rule" },
  { value: "191 ms", id: "first" },
  { value: "94% / 89%", id: "picker" },
] as const;

export function times(row: Row): string {
  return (row.others / row.freefall).toFixed(1);
}

export function shown(value: number, row: Row): string {
  const text = value.toFixed(row.digits);
  return row.unit === "$" ? `$${text}` : `${text} ${row.unit}`;
}
