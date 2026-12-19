/** A bar painted grain by grain: a hatched track, and a fill whose leading edge dissolves into specks. */
export type Inks = { fill: number[]; dark: number[]; light: number[]; track: number[] };

const HATCH_EVERY = 6;
const TRACK_ALPHA = 92;

function channels(color: string): number[] {
  const hex = color.trim().replace("#", "");
  const full = hex.length === 3 ? Array.from(hex, (digit) => digit + digit).join("") : hex;
  return [0, 2, 4].map((at) => parseInt(full.slice(at, at + 2), 16) || 0);
}

/** The colours the page is wearing now: they change when someone tells it to. */
export function inks(): Inks {
  const style = getComputedStyle(document.documentElement);
  const read = (name: string) => channels(style.getPropertyValue(name));
  const fill = read("--orange");
  return { fill, dark: fill.map((value) => Math.round(value * 0.56)), light: read("--orange-soft"), track: read("--ink") };
}

/** One random number per pixel, made once for a size, so the grain holds still while the bar moves. */
export function specks(canvas: HTMLCanvasElement, kept: Float32Array | null): Float32Array {
  const count = canvas.width * canvas.height;
  if (kept && kept.length === count) return kept;
  const fresh = new Float32Array(count);
  for (let index = 0; index < count; index++) fresh[index] = Math.random();
  return fresh;
}

export function paint(canvas: HTMLCanvasElement, grain: Float32Array, share: number, colors: Inks): void {
  const context = canvas.getContext("2d");
  const { width, height } = canvas;
  if (!context || !width || !height) return;
  const image = context.createImageData(width, height);
  const pixels = image.data;
  const filled = share * width;
  const edge = Math.min(Math.max(filled * 0.32, 3), 46);
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const index = y * width + x;
      const at = index * 4;
      const speck = grain[index];
      const depth = x < filled ? Math.min(1, (filled - x) / edge) : 0;
      let color: number[] | null = null;
      if (depth > 0 && speck < depth ** 0.85) color = speck > 0.93 * depth ? colors.dark : speck < 0.025 ? colors.light : colors.fill;
      if (color) pixels.set([color[0], color[1], color[2], 255], at);
      else if ((x + y) % HATCH_EVERY === 0) pixels.set([colors.track[0], colors.track[1], colors.track[2], TRACK_ALPHA], at);
    }
  }
  context.putImageData(image, 0, 0);
}

const LETTERS = "abcdefghijklmnopqrstuvwxyz0123456789·-";

/** A label on its way in: each letter is still a random one with probability `noise`. */
export function scrambled(text: string, noise: number): string {
  return Array.from(text, (char) => (char !== " " && Math.random() < noise ? LETTERS[Math.floor(Math.random() * LETTERS.length)] : char)).join("");
}
