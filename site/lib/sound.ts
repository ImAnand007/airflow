"use client";

/**
 * The page's sounds, synthesized, no audio file: water. A drop is a sine that chirps upward as its
 * bubble closes; a pour is a saturated low tone through two resonances that keep moving; under them
 * a soft sub gives each one a body.
 */
export type Sound = "tab" | "tick" | "pop" | "drop" | "chime" | "hold" | "strike" | "check" | "thud" | "ink" | "settle";

const STORAGE_KEY = "freefall:sound";
const SCALE = [293.66, 329.63, 369.99, 440.0, 493.88, 587.33, 659.25, 739.99, 880.0, 987.77];
const SUB_HERTZ = 49;
const SILENCE = 0.0001;
const POUR_SECONDS = 0.5;

let context: AudioContext | null = null;
let master: AudioNode | null = null;
let curve: Float32Array<ArrayBuffer> | null = null;
let noiseBuffer: AudioBuffer | null = null;
let muted = false;
let counter = 0;
let pouring = 0;
let pourLevel = 0;
const listeners = new Set<() => void>();

function reducedMotion(): boolean {
  return typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches === true;
}

function output(): { audio: AudioContext; bus: AudioNode } | null {
  if (typeof window === "undefined") return null;
  if (!context) {
    const Audio = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Audio) return null;
    context = new Audio();
    const level = context.createDynamicsCompressor();
    const volume = context.createGain();
    level.threshold.value = -16;
    level.ratio.value = 3;
    level.attack.value = 0.003;
    level.release.value = 0.15;
    volume.gain.value = 0.75;
    level.connect(volume).connect(context.destination);
    master = level;
  }
  return master ? { audio: context, bus: master } : null;
}

function shaper(audio: AudioContext): WaveShaperNode {
  if (!curve) {
    curve = new Float32Array(2048);
    for (let index = 0; index < curve.length; index++) curve[index] = Math.tanh(2.4 * ((index / (curve.length - 1)) * 2 - 1)) / Math.tanh(2.4);
  }
  const node = audio.createWaveShaper();
  node.curve = curve;
  return node;
}

function noise(audio: AudioContext): AudioBuffer {
  if (!noiseBuffer || noiseBuffer.sampleRate !== audio.sampleRate) {
    noiseBuffer = audio.createBuffer(1, audio.sampleRate, audio.sampleRate);
    const samples = noiseBuffer.getChannelData(0);
    for (let index = 0; index < samples.length; index++) samples[index] = Math.random() * 2 - 1;
  }
  return noiseBuffer;
}

/** One drop of water: the pitch climbs as the bubble closes, and it is gone in a tenth of a second. */
function drop(audio: AudioContext, bus: AudioNode, at: number, hertz: number, gain: number, seconds = 0.11, climb = 1.9): void {
  for (const [ratio, share, late] of [[1, 1, 0], [2.02, 0.22, 0.012]] as const) {
    const tone = audio.createOscillator();
    const envelope = audio.createGain();
    const start = at + late;
    tone.type = "sine";
    tone.frequency.setValueAtTime(hertz * ratio, start);
    tone.frequency.exponentialRampToValueAtTime(hertz * ratio * climb, start + seconds * 0.7);
    envelope.gain.setValueAtTime(SILENCE, start);
    envelope.gain.linearRampToValueAtTime(gain * share, start + 0.004);
    envelope.gain.exponentialRampToValueAtTime(SILENCE, start + seconds);
    tone.connect(envelope).connect(bus);
    tone.start(start);
    tone.stop(start + seconds + 0.02);
  }
}

/** The body under a sound: a low sine, and a saturated copy of it so that small speakers hear it too. */
function sub(audio: AudioContext, bus: AudioNode, at: number, gain: number, hold: number, release: number): void {
  const tone = audio.createOscillator();
  const clean = audio.createGain();
  const driven = audio.createGain();
  const drive = shaper(audio);
  const soften = audio.createBiquadFilter();
  tone.type = "sine";
  tone.frequency.setValueAtTime(SUB_HERTZ * 1.1, at);
  tone.frequency.exponentialRampToValueAtTime(SUB_HERTZ, at + 0.05);
  clean.gain.setValueAtTime(0, at);
  clean.gain.linearRampToValueAtTime(gain, at + 0.008);
  clean.gain.setTargetAtTime(gain * 0.8, at + 0.03, hold * 0.7);
  clean.gain.setTargetAtTime(SILENCE, at + hold, release / 4.5);
  soften.type = "lowpass";
  soften.frequency.value = 700;
  driven.gain.setValueAtTime(0, at);
  driven.gain.linearRampToValueAtTime(gain * 0.8, at + 0.008);
  driven.gain.setTargetAtTime(SILENCE, at + 0.02, 0.07);
  tone.connect(clean).connect(bus);
  tone.connect(drive).connect(soften).connect(driven).connect(bus);
  tone.start(at);
  tone.stop(at + hold + release + 0.05);
}

/** A splash of filtered noise: `from` to `to` hertz, for the wet edge of a hit or the thump of a landing. */
function splash(audio: AudioContext, bus: AudioNode, at: number, gain: number, seconds: number, from: number, to: number, sharp = 2.2): void {
  const source = audio.createBufferSource();
  const band = audio.createBiquadFilter();
  const envelope = audio.createGain();
  source.buffer = noise(audio);
  band.type = "bandpass";
  band.Q.value = sharp;
  band.frequency.setValueAtTime(from, at);
  band.frequency.exponentialRampToValueAtTime(to, at + seconds);
  envelope.gain.setValueAtTime(SILENCE, at);
  envelope.gain.linearRampToValueAtTime(gain, at + 0.006);
  envelope.gain.exponentialRampToValueAtTime(SILENCE, at + seconds);
  source.connect(band).connect(envelope).connect(bus);
  source.start(at, Math.random() * 0.5);
  source.stop(at + seconds + 0.02);
}

/** Water being poured: a saturated low tone through two resonances that jump every few hundredths of a second. */
function pour(audio: AudioContext, bus: AudioNode, at: number, seconds: number, gain: number): void {
  const tone = audio.createOscillator();
  const push = audio.createGain();
  const drive = shaper(audio);
  const thin = audio.createBiquadFilter();
  const one = audio.createBiquadFilter();
  const two = audio.createBiquadFilter();
  const envelope = audio.createGain();
  tone.type = "sawtooth";
  tone.frequency.setValueAtTime(SUB_HERTZ, at);
  push.gain.value = 1.6;
  thin.type = "highpass";
  thin.frequency.value = 200;
  one.type = "bandpass";
  one.Q.value = 7;
  two.type = "bandpass";
  two.Q.value = 5;
  tone.connect(push).connect(drive).connect(thin);
  thin.connect(one).connect(envelope);
  thin.connect(two).connect(envelope);
  envelope.connect(bus);
  envelope.gain.setValueAtTime(0, at);
  one.frequency.setValueAtTime(230 + Math.random() * 120, at);
  two.frequency.setValueAtTime(320 + Math.random() * 160, at);
  for (let passed = 0; passed < seconds; passed += 0.022 + Math.random() * 0.016) {
    const part = passed / seconds;
    const shape = Math.min(1, part / 0.12) * Math.min(1, (1 - part) / 0.3);
    one.frequency.setTargetAtTime(200 + Math.random() * 160, at + passed, 0.007);
    two.frequency.setTargetAtTime(280 + Math.random() * 200, at + passed, 0.007);
    tone.frequency.setTargetAtTime(47 + Math.random() * 5, at + passed, 0.01);
    envelope.gain.setTargetAtTime(gain * Math.max(0.04, shape) * (0.45 + Math.random() * 0.55), at + passed, 0.006);
  }
  envelope.gain.setTargetAtTime(SILENCE, at + seconds, 0.03);
  tone.start(at);
  tone.stop(at + seconds + 0.2);
}

function note(step: number): number {
  return SCALE[((step % SCALE.length) + SCALE.length) % SCALE.length];
}

function render(audio: AudioContext, bus: AudioNode, sound: Sound, index?: number): void {
  const at = audio.currentTime + 0.005;
  const step = index ?? counter++;
  if (sound === "tab") {
    sub(audio, bus, at, 0.3, 0.1, 0.3);
    drop(audio, bus, at, note(step), 0.2);
    drop(audio, bus, at + 0.07, note(step + 2) * 1.5, 0.06, 0.07);
  } else if (sound === "tick") {
    drop(audio, bus, at, 880 + (step % 3) * 90, 0.05, 0.045, 1.6);
  } else if (sound === "pop") {
    sub(audio, bus, at, 0.26, 0.08, 0.25);
    drop(audio, bus, at, note(step + 3), 0.18, 0.09, 2.2);
    drop(audio, bus, at + 0.055, note(step + 5), 0.1, 0.08, 2.2);
  } else if (sound === "strike") {
    splash(audio, bus, at, 0.1, 0.012, 3200, 2400, 0.8);
    sub(audio, bus, at, 0.46, 0.34, 0.5);
    splash(audio, bus, at, 0.05, 0.26, 420, 190);
    drop(audio, bus, at + 0.01, note(step) * 0.75, 0.12, 0.14);
  } else if (sound === "check") {
    sub(audio, bus, at, 0.4, 0.2, 0.4);
    [0, 2, 4].forEach((up, turn) => drop(audio, bus, at + turn * 0.075, note(step + up) * 1.5, 0.15 - turn * 0.02, 0.1));
  } else if (sound === "thud") {
    splash(audio, bus, at, 1.6, 0.04, 180, 150, 1.2);
    drop(audio, bus, at, 240, 0.14, 0.16, 0.55);
  } else if (sound === "ink") {
    splash(audio, bus, at, 0.08, 0.012, 3000, 2400, 0.8);
    sub(audio, bus, at, 0.42, 0.3, 0.5);
    pour(audio, bus, at + 0.2, 0.45, 0.2);
  } else if (sound === "settle") {
    splash(audio, bus, at, 1.8, 0.035, 180, 160, 1.2);
    drop(audio, bus, at + 0.02, 520, 0.07, 0.08);
  } else if (sound === "chime") {
    sub(audio, bus, at, 0.3, 0.2, 0.4);
    [0, 2, 4, 7].forEach((up, turn) => drop(audio, bus, at + turn * 0.06, note(up) * 2, 0.13, turn === 3 ? 0.2 : 0.1));
  } else if (sound === "drop") {
    sub(audio, bus, at, 0.44, 0.3, 0.5);
    [7, 5, 3, 0].forEach((up, turn) => drop(audio, bus, at + turn * 0.06, note(up) * 1.5, 0.14, 0.1, 0.6));
    pour(audio, bus, at + 0.1, 0.4, 0.14);
  } else {
    splash(audio, bus, at, 0.07, 0.22, 250, 2200, 4);
    sub(audio, bus, at + 0.2, 0.36, 0.2, 0.4);
    drop(audio, bus, at + 0.2, note(0), 0.14, 0.13);
  }
}

/** Play one sound. Silent when muted, with reduced motion, or before the browser allows audio. */
export function play(sound: Sound, index?: number): void {
  if (muted || reducedMotion()) return;
  const out = output();
  if (!out) return;
  const go = () => {
    try {
      render(out.audio, out.bus, sound, index);
    } catch {
      /* a sound that cannot play is not worth an error on the page */
    }
  };
  if (out.audio.state === "running") go();
  else out.audio.resume().then(go).catch(() => undefined);
}

/** Water running under a held key: 0 turns it off, up to 1 pours harder as more is heard. */
export function hum(level: number): void {
  pourLevel = muted || reducedMotion() ? 0 : Math.max(0, Math.min(1, level));
  if (pourLevel === 0) {
    window.clearInterval(pouring);
    pouring = 0;
    return;
  }
  if (pouring) return;
  const more = () => {
    const out = output();
    if (out && out.audio.state === "running") pour(out.audio, out.bus, out.audio.currentTime + 0.01, POUR_SECONDS, 0.07 + pourLevel * 0.1);
  };
  more();
  pouring = window.setInterval(more, POUR_SECONDS * 760);
}

export function isMuted(): boolean {
  return muted;
}

export function restore(): void {
  try {
    muted = window.localStorage.getItem(STORAGE_KEY) === "0";
  } catch {
    muted = false;
  }
  listeners.forEach((listener) => listener());
}

export function setMuted(value: boolean): void {
  if (muted !== value) toggle();
}

export function toggle(): boolean {
  muted = !muted;
  if (muted) hum(0);
  try {
    window.localStorage.setItem(STORAGE_KEY, muted ? "0" : "1");
  } catch {
    /* private browsing: the choice lasts for this visit */
  }
  listeners.forEach((listener) => listener());
  if (!muted) play("chime");
  return muted;
}

export function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
