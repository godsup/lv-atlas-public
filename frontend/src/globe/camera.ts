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
 * How much of the map a panel covers: a narrow panel floating over the map is a sidebar (a left
 * or right inset, by which half it sits in), a wide one a sheet (bottom inset). A panel beside or
 * below the map, as on phones, covers nothing.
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
    const onRight = panel.left + panel.width / 2 > map.left + map.width / 2;
    return onRight
      ? { ...none, right: Math.round(map.right - panel.left) }
      : { ...none, left: Math.round(panel.right - map.left) };
  }
  return { ...none, bottom: Math.round(map.bottom - panel.top) };
}

/** Several panels at once: on each side, the largest inset wins. */
export function combineInsets(...all: Insets[]): Insets {
  return all.reduce(
    (a, b) => ({
      top: Math.max(a.top, b.top),
      right: Math.max(a.right, b.right),
      bottom: Math.max(a.bottom, b.bottom),
      left: Math.max(a.left, b.left),
    }),
    { top: 0, right: 0, bottom: 0, left: 0 },
  );
}

/** Padding for fitting a region: the margin plus whatever the panels cover. */
export function framePadding(margin: number, insets: Insets): Insets {
  return {
    top: margin + insets.top,
    right: margin + insets.right,
    bottom: margin + insets.bottom,
    left: margin + insets.left,
  };
}

/** Where a flight's target should land, relative to the canvas centre: mid-way in the free area. */
export function centerOffset(insets: Insets): [number, number] {
  return [(insets.left - insets.right) / 2, (insets.top - insets.bottom) / 2];
}

/** The part of the canvas no panel covers. */
export function freeSize(width: number, height: number, insets: Insets): [number, number] {
  return [
    Math.max(1, width - insets.left - insets.right),
    Math.max(1, height - insets.top - insets.bottom),
  ];
}
