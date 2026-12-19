"use client";

import { useEffect, useSyncExternalStore } from "react";
import type { Copy, Lang } from "@/lib/copy";
import { isMuted, play, restore, subscribe, toggle } from "@/lib/sound";

const ROWS = 6;

/** The top right corner: the way to the numbers, the sound, the other language. */
export function Corner({ copy, lang }: { copy: Copy; lang: Lang }) {
  const muted = useSyncExternalStore(subscribe, isMuted, () => false);
  useEffect(restore, []);

  return (
    <nav className="corner" aria-label="Freefall">
      <a href="#benchmarks" className="corner-link" onMouseEnter={() => play("tick")}>
        {copy.nav.bench} <span className="corner-count">[{ROWS}]</span>
      </a>
      <span className="corner-rule" aria-hidden="true" />
      <button type="button" className="corner-sound" aria-pressed={!muted} aria-label={copy.nav.sound} onClick={() => toggle()}>
        <svg viewBox="0 0 20 16" width="20" height="16" aria-hidden="true">
          <path d="M2 6h3l4-3.5v11L5 10H2z" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinejoin="round" />
          {muted ? (
            <path d="M13 5.5l4 5m0-5l-4 5" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
          ) : (
            <path d="M12.5 5.2a4 4 0 0 1 0 5.6M14.8 3.2a7 7 0 0 1 0 9.6" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
          )}
        </svg>
      </button>
      <span className="corner-rule" aria-hidden="true" />
      <a href={lang === "en" ? "/es/" : "/"} className="corner-link" hrefLang={copy.nav.other} onMouseEnter={() => play("tick")}>
        {copy.nav.other}
      </a>
    </nav>
  );
}
