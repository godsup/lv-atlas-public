/**
 * Map data sources. All of them are free; the imagery choice is recorded in docs/decisions.md.
 */

export interface ImagerySource {
  id: "esri-world-imagery" | "eox-s2cloudless-2016";
  tiles: string[];
  tileSize: number;
  maxzoom: number;
  attribution: string;
}

// Esri requires "Powered by Esri" plus the data credit from the service metadata.
const ESRI_ATTRIBUTION =
  'Powered by <a href="https://www.esri.com/" target="_blank" rel="noopener">Esri</a>' +
  " | Source: Esri, Vantor, Earthstar Geographics, and the GIS User Community";

const EOX_ATTRIBUTION =
  '<a href="https://s2maps.eu" target="_blank" rel="noopener">Sentinel-2 cloudless</a>' +
  " by EOX IT Services GmbH (Contains modified Copernicus Sentinel data 2016 &amp; 2017)";

export function esriImagery(apiKey: string): ImagerySource {
  return {
    id: "esri-world-imagery",
    tiles: [
      "https://ibasemaps-api.arcgis.com/arcgis/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}" +
        `?token=${encodeURIComponent(apiKey)}`,
    ],
    tileSize: 256,
    maxzoom: 19,
    attribution: ESRI_ATTRIBUTION,
  };
}

/** Sentinel-2 cloudless 2016 (CC BY 4.0): no account needed, used when no Esri key is set. */
export const EOX_2016: ImagerySource = {
  id: "eox-s2cloudless-2016",
  tiles: ["https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/g/{z}/{y}/{x}.jpg"],
  tileSize: 256,
  maxzoom: 14,
  attribution: EOX_ATTRIBUTION,
};

/** Esri World Imagery (the chosen source) when an API key is configured, EOX 2016 otherwise. */
export function imagerySource(apiKey: string | undefined): ImagerySource {
  const key = apiKey?.trim();
  return key ? esriImagery(key) : EOX_2016;
}

/** Terrain heights: the free AWS Terrain Tiles (Mapzen "terrarium" encoding). */
export const TERRAIN = {
  tiles: ["https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"],
  tileSize: 256,
  maxzoom: 15,
  encoding: "terrarium",
  attribution:
    '<a href="https://github.com/tilezen/joerd/blob/master/docs/attribution.md" target="_blank" rel="noopener">' +
    "Terrain: Mapzen / AWS Terrain Tiles</a>",
} as const;

/** Place names, borders and water outlines: OpenFreeMap (OpenStreetMap data, no key). */
export const VECTOR_TILES = {
  url: "https://tiles.openfreemap.org/planet",
  glyphs: "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf",
} as const;
