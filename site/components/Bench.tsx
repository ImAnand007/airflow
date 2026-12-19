"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { Copy } from "@/lib/copy";
import { inks, paint, scrambled, specks } from "@/lib/grain";
import { OWN, TABLES, shown, times, type Row } from "@/lib/numbers";
import { play } from "@/lib/sound";

const HOLD_MS = 300;
const FILL_MS = 420;
const STAGGER_MS = 45;
const BAR_HEIGHT = 13;

type Line = { canvas: HTMLCanvasElement | null; label: HTMLElement | null; diff: HTMLElement | null; ours: HTMLElement | null; grain: Float32Array | null; share: number };

function ease(t: number): number {
  return t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2;
}

/** The comparison tables. Each bar starts as the other's whole time and pours down to ours. */
export function Bench({ copy }: { copy: Copy }) {
  const [tab, setTab] = useState(0);
  const table = TABLES[tab];
  const text = copy.bench;
  const othersLabel = text.head.others.replace(" (100%)", "");
  const body = useRef<HTMLDivElement>(null);
  const lines = useRef<Line[]>([]);
  const frame = useRef(0);
  const seen = useRef(false);

  const draw = useCallback((line: Line, share: number) => {
    const canvas = line.canvas;
    if (!canvas) return;
    const width = Math.round(canvas.clientWidth);
    if (width && canvas.width !== width) canvas.width = width;
    line.grain = specks(canvas, line.grain);
    line.share = share;
    paint(canvas, line.grain, share, inks());
  }, []);

  const settle = useCallback((rows: Row[]) => {
    rows.forEach((row, index) => {
      const line = lines.current[index];
      if (!line) return;
      draw(line, row.freefall / row.others);
      if (line.label) line.label.textContent = text.rows[row.id as keyof typeof text.rows];
      if (line.diff) line.diff.textContent = `${times(row)}× ${text.better[TABLES.find((item) => item.rows.includes(row))?.better ?? "faster"]}`;
      if (line.ours) line.ours.textContent = shown(row.freefall, row);
    });
  }, [draw, text]);

  const pour = useCallback((rows: Row[], better: keyof typeof text.better) => {
    window.cancelAnimationFrame(frame.current);
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return settle(rows);
    const started = performance.now();
    play("ink");
    const step = (now: number) => {
      let busy = false;
      rows.forEach((row, index) => {
        const line = lines.current[index];
        if (!line) return;
        const since = now - started - index * STAGGER_MS;
        const part = Math.min(1, Math.max(0, (since - HOLD_MS) / FILL_MS));
        const moved = ease(part);
        const value = row.others + (row.freefall - row.others) * moved;
        const name = text.rows[row.id as keyof typeof text.rows];
        const arriving = Math.min(1, Math.max(0, since) / (FILL_MS * 0.6));
        draw(line, value / row.others);
        if (line.label) line.label.textContent = arriving < 1 ? scrambled(name, 1 - arriving) : name;
        if (line.diff) line.diff.textContent = `${(row.others / value).toFixed(1)}× ${text.better[better]}`;
        if (line.ours) line.ours.textContent = shown(value, row);
        if (part < 1) busy = true;
      });
      if (busy) frame.current = window.requestAnimationFrame(step);
      else play("settle");
    };
    frame.current = window.requestAnimationFrame(step);
  }, [draw, settle, text]);

  useEffect(() => {
    const node = body.current;
    if (!node) return;
    if (seen.current) pour(table.rows, table.better);
    else settle(table.rows);
    const arrive = new IntersectionObserver((entries) => {
      if (seen.current || !entries.some((entry) => entry.isIntersecting)) return;
      seen.current = true;
      pour(table.rows, table.better);
    }, { threshold: 0.4 });
    const repaint = () => lines.current.forEach((line) => line && draw(line, line.share));
    const resized = new ResizeObserver(repaint);
    const dressed = new MutationObserver(repaint);
    arrive.observe(node);
    resized.observe(node);
    dressed.observe(document.documentElement, { attributes: true, attributeFilter: ["style", "data-theme"] });
    return () => {
      window.cancelAnimationFrame(frame.current);
      arrive.disconnect();
      resized.disconnect();
      dressed.disconnect();
    };
  }, [table, draw, pour, settle]);

  useEffect(() => {
    const asked = (event: Event) => {
      const detail = (event as CustomEvent<{ group: string; index: number }>).detail;
      if (detail.group === "bench") setTab(detail.index);
    };
    window.addEventListener("freefall:tab", asked);
    return () => window.removeEventListener("freefall:tab", asked);
  }, []);

  const pick = (index: number) => {
    seen.current = true;
    if (index === tab) pour(table.rows, table.better);
    setTab(index);
  };

  return (
    <div className="bench" ref={body}>
      <div className="bench-top">
        <div className="tabs" role="tablist" aria-label={text.title}>
          {TABLES.map((item, index) => (
            <button
              key={item.id}
              type="button"
              role="tab"
              id={`bench-tab-${item.id}`}
              aria-selected={index === tab}
              aria-controls="bench-panel"
              tabIndex={index === tab ? 0 : -1}
              className="tab"
              onClick={() => pick(index)}
              onKeyDown={(event) => {
                if (event.key === "ArrowRight") pick((tab + 1) % TABLES.length);
                if (event.key === "ArrowLeft") pick((tab + TABLES.length - 1) % TABLES.length);
              }}
            >
              {text.tabs[item.id]}
            </button>
          ))}
          <span className="redacted" style={{ width: "7ch" }} aria-hidden="true" />
          <span className="redacted" style={{ width: "5ch" }} aria-hidden="true" />
        </div>
        <span className="bench-stamp">{text.stamp}</span>
      </div>

      <div className="bench-table" role="tabpanel" id="bench-panel" aria-labelledby={`bench-tab-${table.id}`}>
        <div role="table" aria-label={text.title}>
          <div className="bench-head" role="row">
            <span role="columnheader">{text.head.workload}</span>
            <span className="bench-head-bar" role="columnheader">
              <span className="accent">{text.head.freefall}</span>
              <span>{text.head.others}</span>
            </span>
            <span className="right" role="columnheader">{text.head.difference}</span>
            <span className="right" role="columnheader">{text.head.freefall}</span>
            <span className="right" role="columnheader">{othersLabel}</span>
          </div>
          {table.rows.map((row, index) => {
            const keep = (part: "canvas" | "label" | "diff" | "ours") => (node: HTMLElement | null) => {
              const line = (lines.current[index] ??= { canvas: null, label: null, diff: null, ours: null, grain: null, share: 0 });
              if (part === "canvas") line.canvas = node as HTMLCanvasElement | null;
              else line[part] = node;
            };
            return (
              <div className="bench-row" key={row.id} role="row" onMouseEnter={() => play("tick", index)}>
                <span className="bench-label" role="cell" ref={keep("label")}>{text.rows[row.id as keyof typeof text.rows]}</span>
                <canvas
                  className="bar"
                  height={BAR_HEIGHT}
                  role="cell"
                  aria-label={`${text.head.freefall}: ${shown(row.freefall, row)} · ${othersLabel}: ${shown(row.others, row)}`}
                  ref={keep("canvas")}
                />
                <span className="bench-diff right" role="cell" ref={keep("diff")}>
                  {times(row)}× {text.better[table.better]}
                </span>
                <span className="right ink" role="cell" ref={keep("ours")}>{shown(row.freefall, row)}</span>
                <span className="right" role="cell">{shown(row.others, row)}</span>
              </div>
            );
          })}
        </div>
      </div>

      <dl className="own">
        {OWN.map((item) => (
          <div key={item.id}>
            <dt>{item.value}</dt>
            <dd>{text.own[item.id]}</dd>
          </div>
        ))}
      </dl>
      <p className="note">{text.note}</p>
    </div>
  );
}
