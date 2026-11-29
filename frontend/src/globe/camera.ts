import type { Insets } from "./types.ts";

/** Padding around a region when fitting it into the view, scaled to the screen. */
export function fitPadding(width: number, height: number): number {
  return Math.round(Math.min(width, height) * 0.06) + 16;
}

/** The zoom at which the whole planet fits: at zoom 0 the globe is 512/π pixels across. */
export function worldZoom(width: number, height: number): number {
  const target = 0.8 * Math.min(width, height);
  return Math.max(0, Math.log2(target / (512 / Math.PI)));
}

interface Rect {
  top: number;
  right: number;
  bottom: number;
  left: number;
  width: number;
  height: number;
}

/**
 * How much of the map the controls panel covers: a narrow panel floating over the map is a
 * sidebar (left inset), a wide one a sheet (bottom inset). A panel beside or below the map, as
 * on phones, covers nothing.
 */
export function overlayInsets(map: Rect, panel: Rect): Insets {
  const none: Insets = { top: 0, right: 0, bottom: 0, left: 0 };
  const overlaps =
    panel.left < map.right &&
    panel.right > map.left &&
    panel.top < map.bottom &&
    panel.bottom > map.top;
  if (panel.width === 0 || panel.height === 0 || !overlaps) return none;
  if (panel.width < map.width * 0.6) {
    return { ...none, left: Math.round(panel.right - map.left) };
  }
  return { ...none, bottom: Math.round(map.bottom - panel.top) };
}
