import { describe, expect, it } from "vitest";
import type { Weather } from "../api/weather.ts";
import {
  gridBounds,
  step,
  stormCells,
  toComponents,
  waveArrows,
  wavePoints,
  windAt,
  windField,
} from "./weather.ts";

/** A 2 x 2 grid: lon 20..22, lat 56..57. */
function weather(changes: Partial<Weather> = {}): Weather {
  return {
    source: "Open-Meteo",
    attribution: "Weather data by Open-Meteo.com (CC BY 4.0)",
    attribution_url: "https://open-meteo.com/",
    fetched_at: "2026-12-02T12:00:00Z",
    valid_at: "2026-12-02T12:00:00Z",
    stale: false,
    grid: { lon0: 20, lat0: 56, dlon: 2, dlat: 1, nx: 2, ny: 2 },
    wind: { speed: [10, 10, 10, 10], direction: [270, 270, 270, 270], gusts: [12, 12, 12, 12] },
    waves: { height: [1, null, 2, 4.5], direction: [270, null, 270, 270], period: [5, null, 6, 7] },
    storms: [{ lon: 22, lat: 57, reasons: ["waves"] }],
    ...changes,
  };
}

describe("wind field", () => {
  it("turns 'wind from the west' into an eastward push", () => {
    const [u, v] = toComponents(10, 270);
    expect(u).toBeCloseTo(10);
    expect(v).toBeCloseTo(0);
    const [, north] = toComponents(5, 0); // from the north: blows south
    expect(north).toBeCloseTo(-5);
  });

  it("interpolates inside the grid and gives nothing outside it", () => {
    const field = windField(
      weather({ wind: { speed: [0, 10, 0, 10], direction: [270, 270, 270, 270], gusts: [] } }),
    );
    expect(windAt(field, [21, 56.5])?.[0]).toBeCloseTo(5); // halfway between 0 and 10
    expect(windAt(field, [22, 57])?.[0]).toBeCloseTo(10);
    expect(windAt(field, [19.9, 56.5])).toBeNull();
    expect(windAt(field, [21, 57.1])).toBeNull();
  });

  it("gives nothing where a grid point has no data", () => {
    const field = windField(
      weather({ wind: { speed: [10, null, 10, 10], direction: [270, 270, 270, 270], gusts: [] } }),
    );
    expect(windAt(field, [21, 56.5])).toBeNull();
  });

  it("moves particles with the wind, wider steps in longitude further north", () => {
    expect(step([20, 0], [10, 0], 0.01)).toEqual([20.1, 0]);
    expect(step([20, 60], [10, 0], 0.01)[0]).toBeCloseTo(20.2);
    expect(gridBounds(weather().grid)).toEqual([
      [20, 56],
      [22, 57],
    ]);
  });
});

describe("wave and storm layers", () => {
  it("draws only sea points, with their height", () => {
    const points = wavePoints(weather());
    expect(points.features.map((f) => f.properties.height)).toEqual([1, 2, 4.5]);
    expect(points.features[1]?.geometry.coordinates).toEqual([20, 57]);
    expect(waveArrows(weather()).features).toHaveLength(3);
  });

  it("outlines storm cells", () => {
    const [storm] = stormCells(weather()).features;
    expect(storm?.properties.reasons).toBe("waves");
    expect(storm?.geometry.coordinates[0]).toContainEqual([23, 57.5]);
  });
});
