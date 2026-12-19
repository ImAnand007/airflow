"use client";

import { useState, type CSSProperties } from "react";

/** Text that comes in a letter at a time: each one rises a little and comes into focus. */
export function Rise({ text, className }: { text: string; className?: string }) {
  let at = 0;
  return (
    <span className={className}>
      <span className="read-only">{text}</span>
      {text.split(" ").map((word, index) => (
        <span className="rise-word" key={index} aria-hidden="true">
          {Array.from(word, (char) => (
            <span className="rise-char" key={at} style={{ "--i": at++ } as CSSProperties}>{char}</span>
          ))}
          {" "}
        </span>
      ))}
    </span>
  );
}

/** A line whose text changes: the old one lifts away while the new one comes in under it. */
export function Swap({ text, className }: { text: string; className?: string }) {
  const [pair, setPair] = useState<{ now: string; before: string | null }>({ now: text, before: null });
  if (pair.now !== text) setPair({ now: text, before: pair.now });
  return (
    <span className={`swap${className ? ` ${className}` : ""}`}>
      {pair.before !== null && (
        <span className="swap-out" key={`out-${pair.before}`} aria-hidden="true" onAnimationEnd={() => setPair((kept) => ({ now: kept.now, before: null }))}>
          {pair.before}
        </span>
      )}
      <Rise key={pair.now} text={pair.now} />
    </span>
  );
}
