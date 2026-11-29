import type { Bounds, LngLat, RegionId } from "./types.ts";

/** A preset either fits a box (with a camera tilt) or shows a whole-planet view. */
export type Region = { bounds: Bounds; pitch: number } | { center: LngLat };

export const REGIONS: Record<RegionId, Region> = {
  latvia: {
    bounds: [
      [20.97, 55.67],
      [28.24, 58.09],
    ],
    pitch: 30,
  },
  baltics: {
    bounds: [
      [20.9, 53.89],
      [28.3, 59.7],
    ],
    pitch: 20,
  },
  // Denmark, Finland, Iceland, Norway and Sweden, plus the Baltic states.
  nordicBaltic: {
    bounds: [
      [-24.5, 53.89],
      [31.6, 71.2],
    ],
    pitch: 0,
  },
  europe: {
    bounds: [
      [-25, 34.5],
      [45, 71.2],
    ],
    pitch: 0,
  },
  world: { center: [24.1, 25] },
};

export const REGION_ORDER: readonly RegionId[] = [
  "latvia",
  "baltics",
  "nordicBaltic",
  "europe",
  "world",
];

export const DEFAULT_REGION: RegionId = "latvia";
