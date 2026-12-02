import type { Weather, WeatherGrid } from "../api/weather.ts";
import type { LngLat } from "./types.ts";

/**
 * Weather on the globe, as plain logic (tested without WebGL): the wind field the particles
 * follow, and GeoJSON for the wave and storm layers.
 */

export interface WeatherLayers {
  wind: boolean;
  waves: boolean;
  storms: boolean;
}

export const NO_WEATHER_LAYERS: WeatherLayers = { wind: false, waves: false, storms: false };

/** Wind as east (u) and north (v) components in m/s, on the snapshot's grid. */
export interface WindField {
  grid: WeatherGrid;
  u: (number | null)[];
  v: (number | null)[];
}

const RAD = Math.PI / 180;

/** Meteorological direction is where the wind comes FROM; u/v point where it goes. */
export function toComponents(speed: number, fromDegrees: number): [number, number] {
  return [-speed * Math.sin(fromDegrees * RAD), -speed * Math.cos(fromDegrees * RAD)];
}

export function windField(weather: Weather): WindField {
  const { speed, direction } = weather.wind;
  const u: (number | null)[] = [];
  const v: (number | null)[] = [];
  speed.forEach((s, index) => {
    const d = direction[index];
    if (s === null || d === null || d === undefined) {
      u.push(null);
      v.push(null);
    } else {
      const [east, north] = toComponents(s, d);
      u.push(east);
      v.push(north);
    }
  });
  return { grid: weather.grid, u, v };
}

/** The wind at a point, interpolated between the four grid points around it. */
export function windAt(field: WindField, [lon, lat]: LngLat): [number, number] | null {
  const { lon0, lat0, dlon, dlat, nx, ny } = field.grid;
  const x = (lon - lon0) / dlon;
  const y = (lat - lat0) / dlat;
  if (x < 0 || y < 0 || x > nx - 1 || y > ny - 1) return null;
  const i = Math.min(Math.floor(x), nx - 2);
  const j = Math.min(Math.floor(y), ny - 2);
  const fx = x - i;
  const fy = y - j;
  const corners = [j * nx + i, j * nx + i + 1, (j + 1) * nx + i, (j + 1) * nx + i + 1];
  const weights = [(1 - fx) * (1 - fy), fx * (1 - fy), (1 - fx) * fy, fx * fy];
  let u = 0;
  let v = 0;
  for (let k = 0; k < 4; k++) {
    const cu = field.u[corners[k]!];
    const cv = field.v[corners[k]!];
    if (cu === null || cu === undefined || cv === null || cv === undefined) return null;
    u += cu * weights[k]!;
    v += cv * weights[k]!;
  }
  return [u, v];
}

/** Where the grid ends: particles are born inside it. */
export function gridBounds(grid: WeatherGrid): [LngLat, LngLat] {
  return [
    [grid.lon0, grid.lat0],
    [grid.lon0 + (grid.nx - 1) * grid.dlon, grid.lat0 + (grid.ny - 1) * grid.dlat],
  ];
}

/** One particle step: `scale` is degrees moved per (m/s) per frame at the equator. */
export function step([lon, lat]: LngLat, [u, v]: [number, number], scale: number): LngLat {
  return [lon + (u * scale) / Math.max(Math.cos(lat * RAD), 0.2), lat + v * scale];
}

/** Colour for a wind speed in m/s: calm blue to gale red (Beaufort-ish bands). */
export function windColor(speed: number): string {
  if (speed < 3.4) return "rgba(190, 230, 255, 0.8)";
  if (speed < 8) return "rgba(140, 220, 190, 0.85)";
  if (speed < 13.9) return "rgba(250, 225, 120, 0.9)";
  if (speed < 17.2) return "rgba(255, 160, 80, 0.95)";
  return "rgba(255, 80, 80, 1)";
}

/** Wave heights in metres, as the legend and the fill colours use them. */
export const WAVE_STOPS: [number, string][] = [
  [0, "#2c7fb8"],
  [1, "#41b6c4"],
  [2, "#a1dab4"],
  [3, "#fdae61"],
  [4, "#d7191c"],
];

type Polygon = { type: "Polygon"; coordinates: LngLat[][] };
type Line = { type: "LineString"; coordinates: LngLat[] };
export interface Features<G, P> {
  type: "FeatureCollection";
  features: { type: "Feature"; geometry: G; properties: P }[];
}

function cell(lon: number, lat: number, grid: WeatherGrid): Polygon {
  const hx = grid.dlon / 2;
  const hy = grid.dlat / 2;
  return {
    type: "Polygon",
    coordinates: [
      [
        [lon - hx, lat - hy],
        [lon + hx, lat - hy],
        [lon + hx, lat + hy],
        [lon - hx, lat + hy],
        [lon - hx, lat - hy],
      ],
    ],
  };
}

function pointAt(index: number, grid: WeatherGrid): LngLat {
  const j = Math.floor(index / grid.nx);
  const i = index % grid.nx;
  return [grid.lon0 + i * grid.dlon, grid.lat0 + j * grid.dlat];
}

type Point = { type: "Point"; coordinates: LngLat };

/** Sea points with their wave height (land has no waves and stays clear). Drawn as soft,
 * blurred discs that blend into each other, so the coarse grid doesn't show as squares. */
export function wavePoints(weather: Weather): Features<Point, { height: number }> {
  const features: Features<Point, { height: number }>["features"] = [];
  weather.waves.height.forEach((height, index) => {
    if (height === null) return;
    features.push({
      type: "Feature",
      geometry: { type: "Point", coordinates: pointAt(index, weather.grid) },
      properties: { height },
    });
  });
  return { type: "FeatureCollection", features };
}

/** Short lines showing where the waves travel, longer for higher waves. */
export function waveArrows(weather: Weather): Features<Line, { height: number }> {
  const features: Features<Line, { height: number }>["features"] = [];
  weather.waves.height.forEach((height, index) => {
    const from = weather.waves.direction[index];
    if (height === null || from === null || from === undefined) return;
    const [lon, lat] = pointAt(index, weather.grid);
    const length = 0.25 + Math.min(height, 6) * 0.08;
    const [u, v] = toComponents(1, from);
    const half: LngLat = [(u * length) / 2 / Math.cos(lat * RAD), (v * length) / 2];
    features.push({
      type: "Feature",
      geometry: {
        type: "LineString",
        coordinates: [
          [lon - half[0], lat - half[1]],
          [lon + half[0], lat + half[1]],
        ],
      },
      properties: { height },
    });
  });
  return { type: "FeatureCollection", features };
}

export function stormCells(weather: Weather): Features<Polygon, { reasons: string }> {
  return {
    type: "FeatureCollection",
    features: weather.storms.map((storm) => ({
      type: "Feature",
      geometry: cell(storm.lon, storm.lat, weather.grid),
      properties: { reasons: storm.reasons.join(",") },
    })),
  };
}
