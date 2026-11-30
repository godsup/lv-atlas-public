/**
 * The animated water surface: a seamlessly tiling pattern of broad, soft patches of light that
 * drift slowly, drawn over every water area of the map at low opacity. (The first version used
 * small bright glints; the owner found them silly, see docs/decisions.md.) MapLibre calls
 * render() before each frame; a timer asks for a new frame a few times a second, and between
 * frames the map can rest.
 */

export const WATER_IMAGE_ID = "lv-atlas-water";
export const WATER_PATTERN_SIZE = 256;
const FRAMES_PER_SECOND = 10;
const TAU = Math.PI * 2;

// Wave directions (whole numbers of waves per tile, so the pattern repeats seamlessly) and speeds
// in radians per second. Few, long waves moving slowly give gentle swells rather than sparkles.
const WAVES = [
  { kx: 1, ky: 1, speed: 0.35 },
  { kx: 2, ky: -1, speed: -0.25 },
  { kx: -1, ky: 2, speed: 0.2 },
] as const;
const MAX_ALPHA = 90;

/** Brightness 0..1 at a pixel. */
export function waterLevel(x: number, y: number, timeSeconds: number, size: number): number {
  let sum = 0;
  for (const wave of WAVES) {
    sum += Math.sin((TAU * (wave.kx * x + wave.ky * y)) / size + timeSeconds * wave.speed);
  }
  return (sum + WAVES.length) / (2 * WAVES.length);
}

/** RGBA pixels for one moment of the pattern: soft, faint highlights with no hard edges. */
export function waterFrame(timeSeconds: number, size = WATER_PATTERN_SIZE): Uint8ClampedArray {
  const pixels = new Uint8ClampedArray(size * size * 4);
  for (let y = 0; y < size; y += 1) {
    for (let x = 0; x < size; x += 1) {
      const level = waterLevel(x, y, timeSeconds, size);
      const i = (y * size + x) * 4;
      pixels[i] = 200;
      pixels[i + 1] = 228;
      pixels[i + 2] = 255;
      pixels[i + 3] = Math.round(level ** 2 * MAX_ALPHA);
    }
  }
  return pixels;
}

export interface WaterImage {
  width: number;
  height: number;
  data: Uint8ClampedArray;
  render(): boolean;
  onRemove(): void;
  setEnabled(enabled: boolean): void;
}

export function createWaterImage(
  requestFrame: () => void,
  now = () => performance.now(),
): WaterImage {
  let enabled = false;
  let lastFrame = -Infinity;
  let timer: ReturnType<typeof setInterval> | undefined;

  const stop = () => {
    if (timer !== undefined) clearInterval(timer);
    timer = undefined;
  };

  const image: WaterImage = {
    width: WATER_PATTERN_SIZE,
    height: WATER_PATTERN_SIZE,
    data: waterFrame(0),
    render() {
      const time = now();
      if (!enabled || time - lastFrame < 1000 / FRAMES_PER_SECOND) return false;
      lastFrame = time;
      image.data = waterFrame(time / 1000);
      return true;
    },
    onRemove: stop,
    setEnabled(next) {
      enabled = next;
      stop();
      if (next) timer = setInterval(requestFrame, 1000 / FRAMES_PER_SECOND);
    },
  };
  return image;
}
