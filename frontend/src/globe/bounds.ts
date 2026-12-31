import type { Bounds, LngLat } from "./types.ts";

/** Longitude into -180..180. */
function wrap(longitude: number): number {
  return ((((longitude + 180) % 360) + 360) % 360) - 180;
}

/** Is a longitude inside a west..east span? The span may cross the antimeridian. */
export function longitudeInside(longitude: number, west: number, east: number): boolean {
  if (east - west >= 360) return true;
  const w = wrap(west);
  const e = wrap(east);
  const x = wrap(longitude);
  return w <= e ? x >= w && x <= e : x >= w || x <= e;
}

export function pointInside([longitude, latitude]: LngLat, [[west, south], [east, north]]: Bounds) {
  return latitude >= south && latitude <= north && longitudeInside(longitude, west, east);
}
