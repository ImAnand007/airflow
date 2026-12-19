"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { parse } from "@/lib/commands";
import type { Copy, Lang } from "@/lib/copy";
import { Rise, Swap } from "@/components/Motion";
import { hum, play } from "@/lib/sound";
import { carry, reset } from "@/lib/stage";

type Phase = "idle" | "listening" | "done" | "ask" | "typing";
type Heard = { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> };
type Ear = {
  lang: string; interimResults: boolean; continuous: boolean;
  onresult: ((event: Heard) => void) | null; onerror: ((event: { error: string }) => void) | null; onend: (() => void) | null;
  start(): void; stop(): void;
};

const EXAMPLE_MS = 2800;
const RESULT_MS = 3600;
const DOUBLE_ESCAPE_MS = 600;

function isHoldKey(key: string): boolean {
  return key === " " || key === "Enter";
}

function makeEar(): Ear | null {
  const scope = window as unknown as { SpeechRecognition?: new () => Ear; webkitSpeechRecognition?: new () => Ear };
  const Recognition = scope.SpeechRecognition ?? scope.webkitSpeechRecognition;
  return Recognition ? new Recognition() : null;
}

/** The line that listens: hold the right Option key, say what to change on this page, and it changes. */
export function Prompt({ copy, lang }: { copy: Copy; lang: Lang }) {
  const text = copy.voice;
  const [phase, setPhase] = useState<Phase>("idle");
  const [heard, setHeard] = useState("");
  const [result, setResult] = useState("");
  const [example, setExample] = useState(0);
  const ear = useRef<Ear | null>(null);
  const asking = useRef(false);
  const lastEscape = useRef(0);
  const rest = useRef(0);

  const typing = useRef(false);

  const settle = useCallback((line: string, next: Phase = "done") => {
    const stay = next === "done" && typing.current;      // someone typing keeps the field: the answer shows beside it
    typing.current = next === "typing" || stay;
    window.clearTimeout(rest.current);
    setResult(line);
    setPhase(stay ? "typing" : next);
    if (next === "done" && !stay) rest.current = window.setTimeout(() => setPhase("idle"), RESULT_MS);
  }, []);

  const run = useCallback((said: string, listening = false) => {
    const started = performance.now();
    const commands = parse(said);
    if (asking.current) {
      asking.current = false;
      const yes = commands.some((command) => command.kind === "yes");
      if (yes) carry({ kind: "wipe" }, lang, text.note);
      play(yes ? "drop" : "pop");
      return settle(yes ? text.done.wipe : text.refused);
    }
    if (commands.some((command) => command.kind === "wipe")) {
      asking.current = true;
      play("pop");
      return settle(text.ask, "ask");
    }
    const real = commands.filter((command) => command.kind !== "yes" && command.kind !== "no");
    if (!real.length) {
      play("thud");
      return settle(text.unknown, listening ? "listening" : "done");
    }
    const lines = real.map((command) => (carry(command, lang, text.note) ? text.done[command.kind] : text.nothing));
    const took = performance.now() - started;
    play("check");
    settle(`${lines[lines.length - 1]} · ${took < 1 ? took.toFixed(1) : Math.round(took)} ms · ${text.rule}`, listening ? "listening" : "done");
  }, [lang, settle, text]);

  const listen = useCallback(() => {
    if (ear.current) return;
    typing.current = false;
    const session = makeEar();
    if (!session) return settle("", "typing");
    let acted = 0;
    let unsaid = "";
    let ranAny = false;
    window.clearTimeout(rest.current);
    setHeard("");
    setResult("");
    setPhase("listening");
    play("hold");
    hum(0.25);
    session.lang = lang === "es" ? "es-AR" : "en-US";
    session.interimResults = true;
    session.continuous = true;
    session.onresult = (event) => {
      let all = "";
      unsaid = "";
      for (let index = 0; index < event.results.length; index++) {
        const said = event.results[index][0].transcript;
        all += `${said} `;
        if (index < acted) continue;
        if (event.results[index].isFinal) {
          acted = index + 1;
          ranAny = true;
          run(said, true);
        } else unsaid += `${said} `;
      }
      setHeard(all.trim());
      hum(Math.min(1, 0.25 + all.trim().split(/\s+/).length * 0.09));
    };
    session.onerror = (event) => {
      if (event.error === "not-allowed" || event.error === "service-not-allowed") settle(text.denied, "typing");
    };
    session.onend = () => {
      ear.current = null;
      hum(0);
      if (unsaid.trim()) run(unsaid);
      else setPhase((now) => (now !== "listening" ? now : ranAny || asking.current ? (asking.current ? "ask" : "done") : "idle"));
      if (ranAny) rest.current = window.setTimeout(() => setPhase((now) => (now === "done" ? "idle" : now)), RESULT_MS);
    };
    ear.current = session;
    try {
      session.start();
    } catch {
      ear.current = null;
      settle("", "typing");
    }
  }, [lang, run, settle, text]);

  const release = useCallback(() => {
    ear.current?.stop();
    hum(0);
  }, []);

  useEffect(() => {
    const down = (event: KeyboardEvent) => {
      if (event.code === "AltRight" && !event.repeat) listen();
      if (event.key !== "Escape") return;
      const now = performance.now();
      if (now - lastEscape.current < DOUBLE_ESCAPE_MS) {
        asking.current = false;
        release();
        if (reset()) play("drop");
        settle(text.back);
      }
      lastEscape.current = now;
    };
    const up = (event: KeyboardEvent) => event.code === "AltRight" && release();
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    window.addEventListener("blur", release);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
      window.removeEventListener("blur", release);
    };
  }, [listen, release, settle, text]);

  useEffect(() => {
    if (phase !== "idle") return;
    const turn = window.setInterval(() => setExample((value) => value + 1), EXAMPLE_MS);
    return () => window.clearInterval(turn);
  }, [phase]);

  const answer = (yes: boolean) => run(yes ? text.yes : text.no);
  const words = heard ? heard.split(/\s+/) : [];

  return (
    <div className="prompt" data-phase={phase}>
      <button
        type="button"
        className="prompt-key"
        aria-label={text.hold}
        aria-pressed={phase === "listening"}
        title={text.privacy}
        onPointerDown={listen}
        onPointerUp={release}
        onPointerLeave={release}
        onPointerCancel={release}
        onContextMenu={(event) => event.preventDefault()}
        onKeyDown={(event) => {
          if (!isHoldKey(event.key) || event.repeat) return;
          event.preventDefault();
          listen();
        }}
        onKeyUp={(event) => {
          if (!isHoldKey(event.key)) return;
          event.preventDefault();
          release();
        }}
        onBlur={release}
      >
        ⌥
      </button>
      <div className="prompt-line" aria-live="polite">
        <span className="prompt-aura" aria-hidden="true" />
        {phase === "idle" && (
          <span className="prompt-hint">
            <span className="by-key">{text.hint}</span><span className="by-touch">{text.hintTouch}</span> <Swap className="prompt-example" text={`“${text.examples[example % text.examples.length]}”`} />
          </span>
        )}
        {phase === "listening" && (
          <span className="prompt-said">
            {words.map((word, index) => (
              <span key={index} className="prompt-word">{word} </span>
            ))}
            {result && <Rise className="prompt-done" key={result} text={`→ ${result}`} />}
          </span>
        )}
        {phase === "done" && <Rise className="prompt-done" key={result} text={`→ ${result}`} />}
        {phase === "ask" && (
          <span className="prompt-ask">
            {result}{" "}
            <button type="button" className="prompt-answer" onClick={() => answer(true)}>{text.yes}</button>
            <button type="button" className="prompt-answer" onClick={() => answer(false)}>{text.no}</button>
          </span>
        )}
        {phase === "typing" && (
          <form
            className="prompt-form"
            onSubmit={(event) => {
              event.preventDefault();
              const field = event.currentTarget.elements.namedItem("said") as HTMLInputElement;
              if (field.value.trim()) run(field.value);
              field.value = "";
            }}
          >
            <input name="said" className="prompt-input" autoFocus autoComplete="off" spellCheck={false} placeholder={text.placeholder} aria-label={text.typeLabel} onKeyDown={(event) => event.key === "Escape" && settle("", "idle")} />
            {result && <Rise className="prompt-done" key={result} text={`→ ${result}`} />}
          </form>
        )}
        {phase !== "typing" && <span className="prompt-caret" aria-hidden="true" />}
      </div>
    </div>
  );
}
