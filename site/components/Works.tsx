"use client";

import { useEffect, useState } from "react";
import { Graph } from "@/components/Graph";
import type { Copy, Lang } from "@/lib/copy";
import { GRAPH_COPY } from "@/lib/graph-copy";
import { GRAPHS } from "@/lib/graphs";
import { play } from "@/lib/sound";

/** The three diagrams of how it works, one at a time. */
export function Works({ copy, lang }: { copy: Copy; lang: Lang }) {
  const [tab, setTab] = useState(0);
  const names = copy.works.tabs;
  const shape = GRAPHS[tab];
  const words = GRAPH_COPY[lang][shape.id];

  useEffect(() => {
    const asked = (event: Event) => {
      const detail = (event as CustomEvent<{ group: string; index: number }>).detail;
      if (detail.group === "works") setTab(detail.index);
    };
    window.addEventListener("freefall:tab", asked);
    return () => window.removeEventListener("freefall:tab", asked);
  }, []);

  const show = (index: number) => {
    setTab(index);
    play("tab", index + 2);
  };

  return (
    <div className="works">
      <div className="tabs" role="tablist" aria-label={copy.works.title}>
        {names.map((name, index) => (
          <button
            key={name}
            type="button"
            role="tab"
            aria-selected={index === tab}
            tabIndex={index === tab ? 0 : -1}
            className="tab"
            onClick={() => show(index)}
            onKeyDown={(event) => {
              if (event.key === "ArrowRight") show((tab + 1) % names.length);
              if (event.key === "ArrowLeft") show((tab + names.length - 1) % names.length);
            }}
          >
            {name}
          </button>
        ))}
      </div>
      <p className="works-about">{words.about}</p>
      <Graph key={shape.id} shape={shape} words={words} />
    </div>
  );
}
