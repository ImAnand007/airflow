import type { Lang } from "@/lib/copy";

/** What a sentence said to the page can ask of it. Decided by rules, like the app's fast path. */
export type Part = "benchmarks" | "how" | "clips" | "footer" | "logo" | "lead" | "download" | "notes" | "clouds";
export type Color = "orange" | "blue" | "green" | "violet" | "pink" | "red" | "yellow" | "teal";
export type Command =
  | { kind: "color"; color: Color }
  | { kind: "theme"; dark: boolean }
  | { kind: "hide" | "show"; part: Part }
  | { kind: "go"; to: Part | "top" | "bottom" }
  | { kind: "tab"; group: "bench" | "works"; index: number }
  | { kind: "note"; text: string }
  | { kind: "size"; step: 1 | -1 }
  | { kind: "sound"; on: boolean }
  | { kind: "language"; lang: Lang }
  | { kind: "cloud" | "undo" | "reset" | "wipe" | "yes" | "no" };

const COLORS: [RegExp, Color][] = [
  [/\b(blue|azul)\b/, "blue"], [/\b(green|verde)\b/, "green"], [/\b(violet|purple|violeta|morado|lila)\b/, "violet"],
  [/\b(pink|rosa|rosado)\b/, "pink"], [/\b(red|rojo)\b/, "red"], [/\b(yellow|amarillo)\b/, "yellow"],
  [/\b(teal|turquoise|turquesa|celeste)\b/, "teal"], [/\b(orange|naranja|anaranjado)\b/, "orange"],
];
const PARTS: [RegExp, Part][] = [
  [/bench|numbers|numeros|table|tabla|\bbars\b|barras/, "benchmarks"],
  [/diagram|how it works|como funciona|architecture|arquitectura|cascad/, "how"],
  [/clip|video/, "clips"], [/footer|\bpie\b/, "footer"], [/\bnotes?\b|\bnotas?\b/, "notes"],
  [/clouds|nubes/, "clouds"], [/logo|title|titulo|\bname\b|nombre/, "logo"],
  [/download|descarga|button|boton/, "download"], [/paragraph|parrafo|\btext\b|\btexto\b/, "lead"],
];
const TABS: [RegExp, "bench" | "works", number][] = [
  [/\b(speed|velocidad)\b/, "bench", 0], [/\b(cost|costo|price|precio)\b/, "bench", 1], [/\b(size|tamano|peso)\b/, "bench", 2],
  [/what leaves|que sale|privacy|privacidad/, "works", 1], [/asks first|pregunta primero|safety|seguridad/, "works", 2],
  [/pipeline|cascade|cascada/, "works", 0],
  [/when it looks|cuando mira|\bsight\b|\bvision\b/, "works", 3],
];
const REMOVE = /\b(delete|remove|hide|erase|borra\w*|elimina\w*|saca\w*|quita\w*|esconde\w*|oculta\w*)\b/;
const RESTORE = /\b(show|bring back|restore|mostra\w*|muestra\w*|trae\w*|devolve\w*|volve a poner|pone de nuevo)\b/;
const GO = /\b(go to|scroll to|take me to|anda a|anda al|ir a|llevame|baja a|subi a)\b/;
const NOTE = /\b(?:note|nota)\b.*?\b(?:saying|that says|que diga|que dice|diciendo)\b\s*(.+)$|\b(?:saying|that says|que diga|que dice)\b\s*(.+)$/;
const SPLIT = /\s*(?:,|\band then\b|\bthen\b|\band\b|\by despues\b|\bdespues\b|\by luego\b|\bluego\b|\by\b)\s*/;

/** Lower case, no accents, punctuation as spaces: one character stays one character. */
export function fold(text: string): string {
  return Array.from(text.toLowerCase(), (char) => {
    const plain = char.normalize("NFD")[0];
    return /[a-z0-9ñ ]/.test(plain) ? plain.replace("ñ", "n") : " ";
  }).join("");
}

function one(said: string): Command | null {
  const text = said.replace(/\s+/g, " ").trim();
  if (!text) return null;
  if (/^(yes|yeah|yep|si|dale|ok|okay|confirm\w*|hacelo|do it)$/.test(text)) return { kind: "yes" };
  if (/^(no|nope|cancel\w*|para|stop)$/.test(text)) return { kind: "no" };
  if (/\b(reset|restablec\w*|reinicia\w*|start over|como estaba|volve todo|restore everything)\b/.test(text)) return { kind: "reset" };
  if (/\b(undo|deshace\w*|deshaz|volve atras|vuelve atras|go back|revert\w*)\b/.test(text)) return { kind: "undo" };
  if (REMOVE.test(text) && /\b(everything|it all|the page|todo|la pagina)\b/.test(text)) return { kind: "wipe" };
  const part = PARTS.find(([words]) => words.test(text))?.[1];
  if (REMOVE.test(text) && part) return { kind: "hide", part };
  const tab = TABS.find(([words]) => words.test(text));
  if (tab) return { kind: "tab", group: tab[1], index: tab[2] };
  if (GO.test(text) && part) return { kind: "go", to: part };
  if (/\b(top|arriba de todo|al principio|subi|scroll up)\b/.test(text)) return { kind: "go", to: "top" };
  if (/\b(bottom|al final|abajo de todo|baja|scroll down)\b/.test(text)) return { kind: "go", to: "bottom" };
  if (RESTORE.test(text) && part) return { kind: "show", part };
  const color = COLORS.find(([words]) => words.test(text))?.[1];
  if (color) return { kind: "color", color };
  if (/\b(dark|oscur\w*|noche|negro|lights off|apaga la luz)\b/.test(text)) return { kind: "theme", dark: true };
  if (/\b(light|clar\w*|blanco|lights on|prende la luz)\b/.test(text)) return { kind: "theme", dark: false };
  if (/\b(bigger|larger|agranda\w*|mas grande|zoom in)\b/.test(text)) return { kind: "size", step: 1 };
  if (/\b(smaller|achica\w*|mas chic\w*|mas pequen\w*|zoom out)\b/.test(text)) return { kind: "size", step: -1 };
  if (/\b(unmute|sound on|prende el sonido|activa el sonido|con sonido)\b/.test(text)) return { kind: "sound", on: true };
  if (/\b(mute|silenc\w*|sound off|apaga el sonido|sin sonido)\b/.test(text)) return { kind: "sound", on: false };
  if (/\b(english|ingles)\b/.test(text)) return { kind: "language", lang: "en" };
  if (/\b(spanish|espanol|castellano)\b/.test(text)) return { kind: "language", lang: "es" };
  if (/\b(cloud|nube)\b/.test(text)) return { kind: "cloud" };
  if (part) return { kind: "go", to: part };
  return null;
}

/** The commands in a sentence, in the order they were said; none when nothing in it is one. */
export function parse(said: string): Command[] {
  const folded = fold(said);
  const note = NOTE.exec(folded);
  if (note) {
    const words = note[1] ?? note[2];
    const text = said.slice(folded.length - words.length).trim().replace(/[.。]+$/, "");
    return text ? [{ kind: "note", text: text.slice(0, 80) }] : [];
  }
  return folded.split(SPLIT).map(one).filter((command): command is Command => command !== null);
}
