import type { StorySummary } from "../api/stories.ts";
import type { Bounds, LngLat } from "../globe/types.ts";

/** Longitude into -180..180. */
function wrap(longitude: number): number {
  return ((((longitude + 180) % 360) + 360) % 360) - 180;
}

/** Is a longitude inside a west..east span? The span may cross the antimeridian. */
function longitudeInside(longitude: number, west: number, east: number): boolean {
  if (east - west >= 360) return true;
  const w = wrap(west);
  const e = wrap(east);
  const x = wrap(longitude);
  return w <= e ? x >= w && x <= e : x >= w || x <= e;
}

function pointInside([longitude, latitude]: LngLat, [[west, south], [east, north]]: Bounds) {
  return latitude >= south && latitude <= north && longitudeInside(longitude, west, east);
}

/** The area's own bounding box, for a cheap overlap test. */
function areaBounds(story: StorySummary): Bounds | null {
  const ring = story.area?.coordinates[0];
  if (!ring || ring.length === 0) return null;
  const longitudes = ring.map(([x]) => x);
  const latitudes = ring.map(([, y]) => y);
  return [
    [Math.min(...longitudes), Math.min(...latitudes)],
    [Math.max(...longitudes), Math.max(...latitudes)],
  ];
}

function boundsOverlap(a: Bounds, b: Bounds): boolean {
  const [[aw, as], [ae, an]] = a;
  const [[bw, bs], [be, bn]] = b;
  if (as > bn || an < bs) return false;
  return (
    longitudeInside(bw, aw, ae) ||
    longitudeInside(be, aw, ae) ||
    longitudeInside(aw, bw, be) ||
    longitudeInside(ae, bw, be)
  );
}

/**
 * The stories visible on the map: the pin is in view, or part of the story's area is. With no
 * bounds yet (the globe is still loading), every story counts as visible.
 */
export function storiesInView(stories: StorySummary[], bounds: Bounds | null): StorySummary[] {
  if (!bounds) return stories;
  return stories.filter((story) => {
    if (pointInside(story.pin, bounds)) return true;
    const area = areaBounds(story);
    return area !== null && boundsOverlap(bounds, area);
  });
}
