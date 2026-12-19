"use client";

import type { Color, Command, Part } from "@/lib/commands";
import type { Lang } from "@/lib/copy";
import { isMuted, setMuted } from "@/lib/sound";

/** Carrying out what was said to the page. Every change returns the way back, so it can be undone. */
type Undo = () => void;
type Paint = { fill: string; deep: string; soft: string; ink: string; inkDark: string; cloud: [string, string, string] };

const PAINTS: Record<Color, Paint> = {
  orange: { fill: "#ff8a3d", deep: "#f0772a", soft: "#ffa767", ink: "#b4470f", inkDark: "#ff9a57", cloud: ["#ffc98f", "#ff8a3d", "#f58fb0"] },
  blue: { fill: "#5b9dff", deep: "#3f86f2", soft: "#8ab9ff", ink: "#1d5fcc", inkDark: "#8ab9ff", cloud: ["#a9d4ff", "#5b9dff", "#9c8cff"] },
  green: { fill: "#4cc38a", deep: "#35ad74", soft: "#7dd8ac", ink: "#17703f", inkDark: "#7dd8ac", cloud: ["#c5f0b0", "#4cc38a", "#58c7d9"] },
  violet: { fill: "#a78bfa", deep: "#9274f0", soft: "#c4b1ff", ink: "#6b46d9", inkDark: "#c4b1ff", cloud: ["#d9c8ff", "#a78bfa", "#f58fd0"] },
  pink: { fill: "#f58fb0", deep: "#ec739a", soft: "#fab4cb", ink: "#b8336a", inkDark: "#fab4cb", cloud: ["#ffd0c2", "#f58fb0", "#c79bff"] },
  red: { fill: "#f0645a", deep: "#e24a40", soft: "#f68f87", ink: "#b3261e", inkDark: "#f68f87", cloud: ["#ffb199", "#f0645a", "#f58fb0"] },
  yellow: { fill: "#f5c542", deep: "#e8b32a", soft: "#f9d873", ink: "#7a5a00", inkDark: "#f9d873", cloud: ["#ffe9a6", "#f5c542", "#ff9d5c"] },
  teal: { fill: "#3cc4c4", deep: "#25adad", soft: "#73d9d9", ink: "#0f6f73", inkDark: "#73d9d9", cloud: ["#b8f0e0", "#3cc4c4", "#5b9dff"] },
};
const PAINT_VARIABLES = ["--orange", "--orange-deep", "--orange-soft", "--ink-accent-light", "--ink-accent-dark", "--cloud-a", "--cloud-b", "--cloud-c"];
const EVERY_PART: Part[] = ["logo", "lead", "download", "benchmarks", "how", "clips", "footer"];
const SCALES = [0.88, 1, 1.12, 1.26];
const CLOUD = "M17 42a13 13 0 0 1-2.2-25.8A18 18 0 0 1 49.5 14 14 14 0 0 1 48 42z";

const history: Undo[] = [];

function root(): HTMLElement {
  return document.documentElement;
}

function still(): boolean {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function parts(part: Part): HTMLElement[] {
  return Array.from(document.querySelectorAll<HTMLElement>(`[data-part="${part}"]`));
}

function paint(color: Color): Undo {
  const style = root().style;
  const before = PAINT_VARIABLES.map((name) => style.getPropertyValue(name));
  const next = PAINTS[color];
  [next.fill, next.deep, next.soft, next.ink, next.inkDark, ...next.cloud].forEach((value, index) => style.setProperty(PAINT_VARIABLES[index], value));
  return () => PAINT_VARIABLES.forEach((name, index) => (before[index] ? style.setProperty(name, before[index]) : style.removeProperty(name)));
}

function theme(dark: boolean): Undo {
  const before = root().dataset.theme;
  if (dark) root().dataset.theme = "dark";
  else delete root().dataset.theme;
  return () => (before ? (root().dataset.theme = before) : delete root().dataset.theme);
}

function setHidden(element: HTMLElement, hidden: boolean): void {
  if (element.hidden === hidden) return;
  if (still() || !element.animate) {
    element.hidden = hidden;
    return;
  }
  const gone = { opacity: 0, filter: "blur(6px)", transform: "translateY(10px)" };
  const here = { opacity: 1, filter: "blur(0)", transform: "none" };
  if (hidden) {
    element.animate([here, gone], { duration: 320, easing: "cubic-bezier(0.4, 0, 1, 1)" }).finished.then(() => (element.hidden = true)).catch(() => (element.hidden = true));
  } else {
    element.hidden = false;
    element.animate([gone, here], { duration: 420, easing: "cubic-bezier(0.22, 1, 0.36, 1)" });
  }
}

function hide(which: Part[], hidden: boolean): Undo {
  const changed = which.flatMap(parts).filter((element) => element.hidden !== hidden);
  changed.forEach((element) => setHidden(element, hidden));
  return () => changed.forEach((element) => setHidden(element, !hidden));
}

function note(text: string, label: string): Undo {
  const line = document.createElement("p");
  const stamp = document.createElement("strong");
  stamp.className = "stamp";
  stamp.textContent = label;
  line.className = "said";
  line.append(stamp, ` ${text}`);
  document.querySelector('[data-part="notes"]')?.append(line);
  return () => line.remove();
}

function cloud(): Undo {
  const sky = document.querySelector('[data-part="clouds"]');
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  const width = 44 + Math.round(Math.random() * 70);
  svg.setAttribute("viewBox", "0 0 64 44");
  svg.setAttribute("class", "drift");
  svg.style.cssText = `left:${38 + Math.random() * 54}%;top:${70 + Math.random() * 380}px;width:${width}px;animation-delay:${-Math.random() * 6}s`;
  path.setAttribute("d", CLOUD);
  path.setAttribute("fill", "url(#cloud-fill)");
  svg.append(path);
  sky?.append(svg);
  return () => svg.remove();
}

function scale(step: 1 | -1): Undo {
  const style = root().style;
  const before = style.getPropertyValue("--scale");
  const at = SCALES.indexOf(Number(before || 1));
  style.setProperty("--scale", String(SCALES[Math.max(0, Math.min(SCALES.length - 1, (at < 0 ? 1 : at) + step))]));
  return () => (before ? style.setProperty("--scale", before) : style.removeProperty("--scale"));
}

function go(to: Part | "top" | "bottom"): void {
  const behavior: ScrollBehavior = still() ? "auto" : "smooth";
  if (to === "top") window.scrollTo({ top: 0, behavior });
  else if (to === "bottom") window.scrollTo({ top: document.body.scrollHeight, behavior });
  else parts(to)[0]?.scrollIntoView({ behavior, block: "start" });
}

/** Do one thing that was asked. False when there was nothing to do (nothing to undo, already there). */
export function carry(command: Command, lang: Lang, noteLabel: string): boolean {
  switch (command.kind) {
    case "color": history.push(paint(command.color)); return true;
    case "theme": history.push(theme(command.dark)); return true;
    case "hide": history.push(hide([command.part], true)); return true;
    case "show": history.push(hide([command.part], false)); go(command.part); return true;
    case "wipe": history.push(hide(EVERY_PART, true)); return true;
    case "note": history.push(note(command.text, noteLabel)); return true;
    case "cloud": history.push(cloud()); return true;
    case "size": history.push(scale(command.step)); return true;
    case "go": go(command.to); return true;
    case "tab":
      window.dispatchEvent(new CustomEvent("freefall:tab", { detail: { group: command.group, index: command.index } }));
      go(command.group === "bench" ? "benchmarks" : "how");
      return true;
    case "sound": {
      const before = isMuted();
      setMuted(!command.on);
      history.push(() => setMuted(before));
      return true;
    }
    case "language":
      if (command.lang === lang) return false;
      window.location.assign(command.lang === "es" ? "/es/" : "/");
      return true;
    case "undo": {
      const back = history.pop();
      back?.();
      return back !== undefined;
    }
    case "reset": return reset();
    default: return false;
  }
}

/** Everything back to how the page arrived. */
export function reset(): boolean {
  const had = history.length > 0;
  while (history.length) history.pop()?.();
  return had;
}
