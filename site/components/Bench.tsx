"use client";

import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import type { Copy } from "@/lib/copy";
import { inks, paint, scrambled, specks } from "@/lib/grain";
import { CHOICES, HIGHLIGHTS, formatCount, seconds, share, type ResultRow, type Timing } from "@/lib/numbers";
import { play } from "@/lib/sound";

const HOLD_MS = 300;
const FILL_MS = 420;
const STAGGER_MS = 45;
const BAR_HEIGHT = 13;

type Line = { canvas: HTMLCanvasElement | null; label: HTMLElement | null; count: HTMLElement | null; grain: Float32Array | null; share: number };

function ease(t: number): number {
  return t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2;
}

function formatTiming(timing: Timing, text: Copy["bench"]): string {
  if (timing.kind === "told") return text.told[timing.id];
  if (timing.kind === "firstAction") {
    return `${text.timing.firstAction} ${timing.milliseconds} ms (${text.timing.p90} ${timing.p90Milliseconds} ms)`;
  }
  if (timing.kind === "latency") return `${timing.milliseconds} ms`;
  if (timing.kind === "range") {
    return `${text.timing.medians} ${timing.fromSeconds.toFixed(1)} ${text.timing.to} ${timing.toSeconds.toFixed(1)} s`;
  }
  if (timing.values.length === 1) {
    return `${text.timing.median} ${seconds(timing.values[0].seconds)}`;
  }
  const parts = timing.values.map((entry) => `${seconds(entry.seconds)} (${text.languages[entry.id as "es" | "en"]})`);
  return `${text.timing.median} ${parts.join(" · ")}`;
}

/** Airflow task counts and what was measured with them, one battery at a time. */
export function Bench({ copy }: { copy: Copy }) {
  const [tab, setTab] = useState(0);
  const choice = CHOICES[tab];
  const text = copy.bench;
  const body = useRef<HTMLDivElement>(null);
  const lines = useRef<Line[]>([]);
  const tabButtons = useRef<(HTMLButtonElement | null)[]>([]);
  const frame = useRef(0);
  const seen = useRef(false);

  const draw = useCallback((line: Line, fraction: number) => {
    const canvas = line.canvas;
    if (!canvas) return;
    const width = Math.round(canvas.clientWidth);
    if (width && canvas.width !== width) canvas.width = width;
    line.grain = specks(canvas, line.grain);
    line.share = fraction;
    paint(canvas, line.grain, fraction, inks());
  }, []);

  const settle = useCallback((rows: ResultRow[]) => {
    rows.forEach((row, index) => {
      const line = lines.current[index];
      if (!line) return;
      draw(line, share(row));
      if (line.label) line.label.textContent = text.rows[row.id];
      if (line.count) line.count.textContent = formatCount(row);
    });
  }, [draw, text]);

  const pour = useCallback((rows: ResultRow[]) => {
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
        const value = row.passed * moved;
        const name = text.rows[row.id];
        const arriving = Math.min(1, Math.max(0, since) / (FILL_MS * 0.6));
        draw(line, value / row.total);
        if (line.label) line.label.textContent = arriving < 1 ? scrambled(name, 1 - arriving) : name;
        if (line.count) line.count.textContent = `${Math.round(value)}/${row.total}`;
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
    if (seen.current) pour(choice.rows);
    else settle(choice.rows);
    const arrive = new IntersectionObserver((entries) => {
      if (seen.current || !entries.some((entry) => entry.isIntersecting)) return;
      seen.current = true;
      pour(choice.rows);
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
  }, [choice, draw, pour, settle]);

  useEffect(() => {
    const asked = (event: Event) => {
      const detail = (event as CustomEvent<{ group: string; index: number }>).detail;
      if (detail.group === "bench") setTab(detail.index);
    };
    window.addEventListener("airflow:tab", asked);
    return () => window.removeEventListener("airflow:tab", asked);
  }, []);

  const pick = (index: number, shouldFocus = false) => {
    seen.current = true;
    if (index === tab) pour(choice.rows);
    else setTab(index);
    if (shouldFocus) tabButtons.current[index]?.focus();
  };

  const onTabKey = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    if (event.key === "ArrowRight") pick((index + 1) % CHOICES.length, true);
    if (event.key === "ArrowLeft") pick((index + CHOICES.length - 1) % CHOICES.length, true);
    if (event.key === "Home") pick(0, true);
    if (event.key === "End") pick(CHOICES.length - 1, true);
    if (["ArrowRight", "ArrowLeft", "Home", "End"].includes(event.key)) event.preventDefault();
  };

  return (
    <div className="bench" ref={body}>
      <div className="bench-top">
        <div className="tabs" role="tablist" aria-label={text.title}>
          {CHOICES.map((item, index) => (
            <button
              key={item.id}
              type="button"
              role="tab"
              id={`bench-tab-${item.id}`}
              aria-selected={index === tab}
              aria-controls="bench-panel"
              tabIndex={index === tab ? 0 : -1}
              className="tab"
              ref={(node) => { tabButtons.current[index] = node; }}
              onClick={() => pick(index)}
              onKeyDown={(event) => onTabKey(event, index)}
            >
              {text.tabs[item.id]}
            </button>
          ))}
        </div>
        <span className="bench-stamp">{text.stamp[choice.stamp]}</span>
      </div>

      <p className="bench-summary" role="status" aria-live="polite">{formatTiming(choice.timing, text)}</p>

      <div className="bench-table" role="tabpanel" id="bench-panel" aria-labelledby={`bench-tab-${choice.id}`}>
        <div role="table" aria-label={text.title}>
          <div className="bench-head" role="row">
            <span role="columnheader">{text.head.result}</span>
            <span role="columnheader">{text.head.tasks}</span>
            <span className="right" role="columnheader">{text.head.completed}</span>
          </div>
          {choice.rows.map((row, index) => {
            const keep = (part: "canvas" | "label" | "count") => (node: HTMLElement | null) => {
              const line = (lines.current[index] ??= { canvas: null, label: null, count: null, grain: null, share: 0 });
              if (part === "canvas") line.canvas = node as HTMLCanvasElement | null;
              else line[part] = node;
            };
            return (
              <div className="bench-row" key={row.id} role="row" onMouseEnter={() => play("tick", index)}>
                <span className="bench-label" role="cell" ref={keep("label")}>{text.rows[row.id]}</span>
                <canvas
                  className="bar"
                  height={BAR_HEIGHT}
                  role="cell"
                  aria-label={`${text.rows[row.id]}: ${text.head.completed} ${formatCount(row)}`}
                  ref={keep("canvas")}
                />
                <span className="bench-count right ink" role="cell" ref={keep("count")}>{formatCount(row)}</span>
              </div>
            );
          })}
        </div>
      </div>

      <dl className="own">
        {HIGHLIGHTS.map((item) => (
          <div key={item.id}>
            <dt>{item.value}</dt>
            <dd>{text.own[item.id]}</dd>
          </div>
        ))}
      </dl>
      <p className="note">{text.launch}</p>
      <p className="note">{text.basis} {text.note}</p>
    </div>
  );
}
