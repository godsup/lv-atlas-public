import type { FeatureCollection, Point, Polygon } from "geojson";
import type { StoryPin } from "./types.ts";

export interface StoryProperties {
  id: string;
}

/** Pins as GeoJSON points (the clustered source). */
export function pinFeatures(pins: StoryPin[]): FeatureCollection<Point, StoryProperties> {
  return {
    type: "FeatureCollection",
    features: pins.map((pin) => ({
      type: "Feature",
      geometry: { type: "Point", coordinates: [...pin.position] },
      properties: { id: pin.id },
    })),
  };
}

/** The areas of the stories that have one. */
export function areaFeatures(pins: StoryPin[]): FeatureCollection<Polygon, StoryProperties> {
  return {
    type: "FeatureCollection",
    features: pins.flatMap((pin) =>
      pin.area
        ? [
            {
              type: "Feature" as const,
              geometry: {
                type: "Polygon" as const,
                coordinates: pin.area.coordinates.map((ring) => ring.map((p) => [...p])),
              },
              properties: { id: pin.id },
            },
          ]
        : [],
    ),
  };
}
