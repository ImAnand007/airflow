"use client";

import { useEffect, useRef, useState } from "react";
import type { Copy, Lang } from "@/lib/copy";

export type ClipName = "hold" | "act" | "ask" | "stop";

type ClipWords = {
  pause: string;
  play: string;
  descriptions: Record<ClipName, string>;
};

const CLIP_WORDS: Record<Lang, ClipWords> = {
  en: {
    pause: "pause",
    play: "play",
    descriptions: {
      hold: "A short looping animation shows the Option key held down while speech appears, then a check mark confirming that Freefall hears you.",
      act: "A short looping animation shows a voice request to open Wikipedia, which opens in a browser tab before the sentence ends.",
      ask: "A short looping animation shows a request to send an email, a confirmation asking whether to send it, and choosing No so nothing is sent.",
      stop: "A short looping animation shows two quick presses of Escape stopping an action in progress without touching anything else.",
    },
  },
  es: {
    pause: "pausar",
    play: "reproducir",
    descriptions: {
      hold: "Animación breve en bucle que muestra la tecla Opción mantenida mientras aparece un mensaje de voz y luego una marca de confirmación.",
      act: "Animación breve en bucle que muestra el pedido de abrir Wikipedia por voz; la página se abre en una pestaña antes de terminar la frase.",
      ask: "Animación breve en bucle que muestra un pedido para enviar un correo, una tarjeta que pregunta si enviarlo y la elección de No, así que no se envía nada.",
      stop: "Animación breve en bucle que muestra dos toques seguidos de Escape para frenar una acción en curso sin tocar nada más.",
    },
  },
};

/** One onboarding clip with an accessible play and pause control. */
export function DemoVideo({ name, index, copy, lang }: { name: ClipName; index: number; copy: Copy; lang: Lang }) {
  const [isPlaying, setIsPlaying] = useState(false);
  const video = useRef<HTMLVideoElement>(null);
  const words = CLIP_WORDS[lang];
  const title = copy.clips.names[index];
  const action = isPlaying ? words.pause : words.play;
  const descriptionId = `${name}-description`;

  useEffect(() => {
    const element = video.current;
    if (!element) return;

    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const pauseWhenReduced = (): void => {
      if (reducedMotion.matches) element.pause();
    };

    if (!reducedMotion.matches) void element.play().catch(() => undefined);
    reducedMotion.addEventListener("change", pauseWhenReduced);
    return () => reducedMotion.removeEventListener("change", pauseWhenReduced);
  }, []);

  const togglePlayback = (): void => {
    const element = video.current;
    if (!element) return;

    if (element.paused) {
      void element.play().catch(() => undefined);
      return;
    }

    element.pause();
  };

  return (
    <figure>
      <video
        ref={video}
        muted
        loop
        playsInline
        preload="metadata"
        poster={`/video/${name}.webp`}
        width={520}
        height={514}
        aria-label={title}
        aria-describedby={descriptionId}
        onPlay={() => setIsPlaying(true)}
        onPause={() => setIsPlaying(false)}
      >
        <source src={`/video/${name}.${lang}.mp4`} type="video/mp4" />
      </video>
      <figcaption style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", gap: "1ch" }}>
        <span>
          <span className="dim">0{index + 1}</span> {title}
        </span>
        <button
          type="button"
          className="dim"
          aria-label={`${action}: ${title}`}
          onClick={togglePlayback}
          style={{ appearance: "none", border: 0, padding: 0, background: "none", cursor: "pointer", whiteSpace: "nowrap" }}
        >
          {action}
        </button>
      </figcaption>
      <p id={descriptionId} className="read-only">{words.descriptions[name]}</p>
    </figure>
  );
}
