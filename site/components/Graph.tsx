"use client";

import { useState, type CSSProperties } from "react";
import { Rise } from "@/components/Motion";
import type { GraphWords } from "@/lib/graph-copy";
import { WIDTH, reach, type Graph as Shape } from "@/lib/graphs";
import { play } from "@/lib/sound";

const CHAR = 9;
const HALF_HEIGHT = 14;
const STEP_MS = 120;

type Box = { x: number; y: number; half: number };
type Route = { d: string; head: string };

function wobble(seed: number, turn: number): number {
  return ((Math.imul(seed + 1, 2654435761) + Math.imul(turn + 1, 40503)) >>> 0) % 15 - 7;
}

function point(x: number, y: number): string {
  return `${x.toFixed(1)} ${y.toFixed(1)}`;
}

/** A line drawn by hand from one stage to another, and the two strokes of its arrowhead. */
function route(from: Box, to: Box, seed: number): Route {
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  const across = Math.abs(dy) < 30 || Math.abs(dx) - from.half - to.half > 40;
  const side = dx >= 0 ? 1 : -1;
  const down = dy >= 0 ? 1 : -1;
  const start = across ? { x: from.x + side * (from.half + 8), y: from.y } : { x: from.x, y: from.y + down * (HALF_HEIGHT + 3) };
  const end = across ? { x: to.x - side * (to.half + 11), y: to.y } : { x: to.x, y: to.y - down * (HALF_HEIGHT + 9) };
  const reachX = (end.x - start.x) * 0.46;
  const reachY = (end.y - start.y) * 0.46;
  const one = across ? { x: start.x + reachX, y: start.y + wobble(seed, 1) } : { x: start.x + wobble(seed, 1), y: start.y + reachY };
  const two = across ? { x: end.x - reachX, y: end.y + wobble(seed, 2) } : { x: end.x + wobble(seed, 2), y: end.y - reachY };
  const angle = Math.atan2(end.y - two.y, end.x - two.x);
  const barb = (turn: number) => point(end.x - 9 * Math.cos(angle + turn), end.y - 9 * Math.sin(angle + turn));
  return {
    d: `M ${point(start.x, start.y)} C ${point(one.x, one.y)}, ${point(two.x, two.y)}, ${point(end.x, end.y)}`,
    head: `M ${barb(0.42)} L ${point(end.x, end.y)} L ${barb(-0.42)}`,
  };
}

/** Stages and what feeds what. Picking a stage lights everything it leads to, one link at a time. */
export function Graph({ shape, words }: { shape: Shape; words: GraphWords }) {
  const [picked, setPicked] = useState(shape.first);
  const lit = reach(shape, picked);
  const boxes = new Map(shape.stages.map((stage) => [stage.id, { x: stage.x, y: stage.y, half: (words.stages[stage.id][0].length * CHAR) / 2 }]));
  const pickedWords = words.stages[picked];

  const pick = (id: string, index: number) => {
    setPicked(id);
    play("strike", index);
    const deepest = Math.max(...reach(shape, id).values());
    for (let depth = 1; depth <= deepest; depth++) window.setTimeout(() => play("tab", index + depth), depth * STEP_MS);
  };

  return (
    <>
      <div className="graph-scroll">
        <svg className="graph" viewBox={`0 0 ${WIDTH} ${shape.height}`} role="group" aria-label={words.about}>
          {shape.border !== undefined && words.sides && (
            <g className="border" aria-hidden="true">
              <path d={`M ${shape.border} 8 L ${shape.border} ${shape.height - 8}`} />
              <text x={shape.border - 12} y={16} textAnchor="end">{words.sides[0]}</text>
              <text x={shape.border + 12} y={16}>{words.sides[1]}</text>
            </g>
          )}
          {shape.links.map(([source, target], index) => {
            const drawn = route(boxes.get(source) as Box, boxes.get(target) as Box, index);
            const on = lit.has(source) && lit.has(target);
            const delay = { "--delay": `${(lit.get(source) ?? 0) * STEP_MS}ms` } as CSSProperties;
            return (
              <g key={`${picked}-${source}-${target}`} className="link" data-lit={on} style={delay} aria-hidden="true">
                <path d={drawn.d} pathLength={1} />
                <path className="link-head" d={drawn.head} />
              </g>
            );
          })}
          {shape.stages.map((stage, index) => {
            const [label] = words.stages[stage.id];
            const half = (boxes.get(stage.id) as Box).half;
            const state = stage.id === picked ? "picked" : lit.has(stage.id) ? "lit" : "idle";
            const delay = { "--delay": `${(lit.get(stage.id) ?? 0) * STEP_MS}ms` } as CSSProperties;
            return (
              <g
                key={stage.id}
                className="stage"
                data-state={state}
                style={delay}
                role="button"
                tabIndex={0}
                aria-pressed={stage.id === picked}
                aria-label={label}
                onClick={() => pick(stage.id, index)}
                onMouseEnter={() => stage.id !== picked && play("tick")}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    pick(stage.id, index);
                  }
                }}
              >
                <rect className="stage-hit" x={stage.x - half - 10} y={stage.y - 22} width={half * 2 + 20} height={44} />
                <rect className="stage-block" x={stage.x - half - 7} y={stage.y - HALF_HEIGHT} width={half * 2 + 14} height={HALF_HEIGHT * 2} rx={2} />
                <text x={stage.x} y={stage.y} textAnchor="middle" dominantBaseline="central">{label}</text>
              </g>
            );
          })}
        </svg>
      </div>
      <div className="works-foot">
        <em role="status" aria-live="polite" aria-atomic="true">
          <span className="read-only">{pickedWords[0]} · {pickedWords[1]}</span>
          <span aria-hidden="true"><Rise key={picked} text={pickedWords[1]} /></span>
        </em>
        <span>{words.hint}</span>
      </div>
    </>
  );
}
