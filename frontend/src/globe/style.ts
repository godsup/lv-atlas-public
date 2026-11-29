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
    paint: { "raster-fade-duration": 150 },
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
    ],
  };
}
