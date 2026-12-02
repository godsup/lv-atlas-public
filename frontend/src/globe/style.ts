import type {
  ExpressionSpecification,
  LayerSpecification,
  RasterDEMSourceSpecification,
  StyleSpecification,
} from "@maplibre/maplibre-gl-style-spec";
import type { Language } from "../i18n.ts";
import { type ImagerySource, TERRAIN, VECTOR_TILES } from "./config.ts";
import { hillshadeFor } from "./relief.ts";
import { WATER_IMAGE_ID } from "./waterPattern.ts";

export const LABEL_LAYERS = ["labels-countries", "labels-places"] as const;

/** Story pins and areas: the sources the globe fills from the story list, and their layers. */
export const STORY_SOURCE = "stories";
export const STORY_AREA_SOURCE = "story-areas";
export const STORY_LAYERS = {
  areaFill: "story-areas-fill",
  areaLine: "story-areas-line",
  clusters: "story-clusters",
  clusterCount: "story-cluster-count",
  pins: "story-pins",
  selectedPin: "story-pin-selected",
} as const;
/** Weather layers (M6): sources filled from the cached snapshot, drawn under the story pins. */
export const WEATHER_SOURCES = {
  waves: "weather-waves",
  waveArrows: "weather-wave-arrows",
  storms: "weather-storms",
} as const;
export const WEATHER_LAYERS = {
  waves: "weather-waves-fill",
  waveArrows: "weather-wave-arrows",
  stormFill: "weather-storms-fill",
  stormLine: "weather-storms-line",
} as const;

/** Above this zoom, pins never cluster. */
export const STORY_CLUSTER_MAX_ZOOM = 7;
const PIN_COLOR = "#ffb347";
const NOTHING_SELECTED = "";

/** A filter matching the selected story's features (nothing, while none is selected). */
export function selectedFilter(id: string | null): ExpressionSpecification {
  return ["==", ["get", "id"], id ?? NOTHING_SELECTED];
}

/** Place names in the UI language, falling back to the Latin-script and then the local name. */
export function labelField(language: Language): ExpressionSpecification {
  return language === "lv"
    ? ["coalesce", ["get", "name:lv"], ["get", "name:latin"], ["get", "name"]]
    : ["coalesce", ["get", "name:en"], ["get", "name_en"], ["get", "name:latin"], ["get", "name"]];
}

const WATER_FILTER: ExpressionSpecification = ["!=", ["get", "class"], "swimming_pool"];

const HALO = {
  "text-color": "#f4f8ff",
  "text-halo-color": "rgba(5, 12, 24, 0.85)",
  "text-halo-width": 1.4,
} as const;

export interface StyleInput {
  imagery: ImagerySource;
  language: Language;
  reliefExaggeration: number;
  waterAnimation: boolean;
}

export function imageryLayer(): LayerSpecification {
  return {
    id: "imagery",
    type: "raster",
    source: "imagery",
    paint: {
      "raster-fade-duration": 150,
      // A mild lift: satellite mosaics look dark and grey-green on screen, especially from
      // high up. Kept small so it still reads as a photo, not a painting (M7).
      "raster-brightness-min": 0.04,
      "raster-contrast": 0.12,
      "raster-saturation": 0.18,
    },
  };
}

export function buildStyle(input: StyleInput): StyleSpecification {
  const { imagery, language, reliefExaggeration, waterAnimation } = input;
  const dem: RasterDEMSourceSpecification = {
    type: "raster-dem",
    tiles: [...TERRAIN.tiles],
    tileSize: TERRAIN.tileSize,
    maxzoom: TERRAIN.maxzoom,
    encoding: TERRAIN.encoding,
  };

  return {
    version: 8,
    projection: { type: "globe" },
    glyphs: VECTOR_TILES.glyphs,
    // No fog settings: MapLibre doesn't apply fog on the globe projection.
    sky: {
      "sky-color": "#0b1d3a",
      "horizon-color": "#5b8fd6",
      "sky-horizon-blend": 0.8,
      // A glowing atmosphere around the planet that fades out as you zoom in.
      "atmosphere-blend": ["interpolate", ["linear"], ["zoom"], 0, 1, 5, 1, 7, 0],
    },
    terrain: { source: "terrain", exaggeration: reliefExaggeration },
    sources: {
      imagery: {
        type: "raster",
        tiles: imagery.tiles,
        tileSize: imagery.tileSize,
        maxzoom: imagery.maxzoom,
        attribution: imagery.attribution,
      },
      // MapLibre recommends separate sources for terrain and hillshade.
      terrain: { ...dem, attribution: TERRAIN.attribution },
      hillshade: dem,
      openfreemap: { type: "vector", url: VECTOR_TILES.url },
      [STORY_SOURCE]: {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
        cluster: true,
        clusterRadius: 36,
        clusterMaxZoom: STORY_CLUSTER_MAX_ZOOM,
      },
      [STORY_AREA_SOURCE]: { type: "geojson", data: { type: "FeatureCollection", features: [] } },
    },
    layers: [
      imageryLayer(),
      {
        id: "hillshade",
        type: "hillshade",
        source: "hillshade",
        paint: {
          "hillshade-exaggeration": hillshadeFor(reliefExaggeration),
          "hillshade-shadow-color": "rgba(0, 0, 0, 0.45)",
          "hillshade-highlight-color": "rgba(255, 255, 255, 0.12)",
          "hillshade-accent-color": "rgba(0, 0, 0, 0)",
        },
      },
      {
        // A faint, static blue so seas, lakes and rivers read as water at every zoom.
        id: "water-tint",
        type: "fill",
        source: "openfreemap",
        "source-layer": "water",
        filter: WATER_FILTER,
        paint: { "fill-color": "rgb(30, 90, 160)", "fill-opacity": 0.18 },
      },
      {
        id: "water-shimmer",
        type: "fill",
        source: "openfreemap",
        "source-layer": "water",
        filter: WATER_FILTER,
        layout: { visibility: waterAnimation ? "visible" : "none" },
        paint: { "fill-pattern": WATER_IMAGE_ID, "fill-opacity": 0.4 },
      },
      {
        id: "country-borders",
        type: "line",
        source: "openfreemap",
        "source-layer": "boundary",
        filter: ["all", ["==", ["get", "admin_level"], 2], ["!=", ["get", "maritime"], 1]],
        paint: {
          "line-color": "rgba(255, 255, 255, 0.55)",
          "line-width": ["interpolate", ["linear"], ["zoom"], 2, 0.6, 8, 1.6],
        },
      },
      {
        id: "labels-countries",
        type: "symbol",
        source: "openfreemap",
        "source-layer": "place",
        filter: ["==", ["get", "class"], "country"],
        layout: {
          "text-field": labelField(language),
          "text-font": ["Noto Sans Bold"],
          "text-size": ["interpolate", ["linear"], ["zoom"], 2, 11, 6, 16],
          "text-transform": "uppercase",
          "text-letter-spacing": 0.08,
          "text-max-width": 8,
        },
        paint: HALO,
      },
      {
        id: "labels-places",
        type: "symbol",
        source: "openfreemap",
        "source-layer": "place",
        minzoom: 4,
        filter: ["in", ["get", "class"], ["literal", ["city", "town"]]],
        layout: {
          "text-field": labelField(language),
          "text-font": ["Noto Sans Regular"],
          "text-size": ["interpolate", ["linear"], ["zoom"], 4, 10, 10, 15],
          "text-max-width": 8,
        },
        paint: HALO,
      },
      ...storyLayers(),
    ],
  };
}

/** Story areas (faint, the selected one stronger), pin clusters with counts, and pins. */
function storyLayers(): LayerSpecification[] {
  const selected = selectedFilter(null);
  return [
    {
      id: STORY_LAYERS.areaFill,
      type: "fill",
      source: STORY_AREA_SOURCE,
      paint: {
        "fill-color": PIN_COLOR,
        "fill-opacity": ["case", selected, 0.22, 0.08],
      },
    },
    {
      id: STORY_LAYERS.areaLine,
      type: "line",
      source: STORY_AREA_SOURCE,
      paint: {
        "line-color": PIN_COLOR,
        "line-width": ["case", selected, 2.5, 1.2],
        "line-dasharray": [2, 1.5],
      },
    },
    {
      id: STORY_LAYERS.clusters,
      type: "circle",
      source: STORY_SOURCE,
      filter: ["has", "point_count"],
      paint: {
        "circle-color": PIN_COLOR,
        "circle-opacity": 0.9,
        "circle-radius": ["step", ["get", "point_count"], 14, 5, 18, 20, 24],
        "circle-stroke-color": "#1b1206",
        "circle-stroke-width": 2,
        "circle-pitch-alignment": "viewport",
      },
    },
    {
      id: STORY_LAYERS.clusterCount,
      type: "symbol",
      source: STORY_SOURCE,
      filter: ["has", "point_count"],
      layout: {
        "text-field": ["get", "point_count_abbreviated"],
        "text-font": ["Noto Sans Bold"],
        "text-size": 13,
        "text-allow-overlap": true,
        "text-ignore-placement": true,
      },
      paint: { "text-color": "#1b1206" },
    },
    {
      id: STORY_LAYERS.pins,
      type: "circle",
      source: STORY_SOURCE,
      filter: ["!", ["has", "point_count"]],
      paint: {
        "circle-color": PIN_COLOR,
        "circle-radius": 8,
        "circle-stroke-color": "#ffffff",
        "circle-stroke-width": 2,
        "circle-pitch-alignment": "viewport",
      },
    },
    {
      id: STORY_LAYERS.selectedPin,
      type: "circle",
      source: STORY_SOURCE,
      filter: ["all", ["!", ["has", "point_count"]], selected],
      paint: {
        "circle-color": "rgba(0, 0, 0, 0)",
        "circle-radius": 14,
        "circle-stroke-color": "#ffffff",
        "circle-stroke-width": 3,
        "circle-pitch-alignment": "viewport",
      },
    },
  ];
}
