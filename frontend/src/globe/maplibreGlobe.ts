/**
 * The MapLibre GL JS implementation of GlobeView. Loaded lazily (with MapLibre itself), so the
 * page shell renders before the ~1 MB map library arrives.
 */
import "maplibre-gl/dist/maplibre-gl.css";
import { type ErrorEvent, MapLibreMap, Marker, NavigationControl, setWorkerUrl } from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { fitPadding, worldZoom } from "./camera.ts";
import { EOX_2016, type ImagerySource, imagerySource } from "./config.ts";
import { REGIONS } from "./regions.ts";
import { clampRelief, hillshadeFor } from "./relief.ts";
import { buildStyle, imageryLayer, LABEL_LAYERS, labelField } from "./style.ts";
import type { Bounds, CreateGlobeView, GlobeView, Insets, MapUiStrings } from "./types.ts";
import { createWaterImage, WATER_IMAGE_ID } from "./waterPattern.ts";

// MapLibre finds its web worker by renaming its own file name, which breaks as soon as a bundler
// has moved that file (Vite's dev pre-bundling, the production build). Point it at the worker
// Vite builds instead. `?worker&url` (not plain `?url`) makes Vite treat the file as a worker
// entry: plain `?url` in dev injects Vite's page client into it, which crashes inside a worker.
setWorkerUrl(workerUrl);

/** MapLibre's own control labels, from our locale files (MapLibre reads these once, at start). */
function maplibreLocale(ui: MapUiStrings): Record<string, string> {
  return {
    "Map.Title": ui.title,
    "NavigationControl.ZoomIn": ui.zoomIn,
    "NavigationControl.ZoomOut": ui.zoomOut,
    "NavigationControl.ResetBearing": ui.resetBearing,
    "AttributionControl.ToggleAttribution": ui.toggleAttribution,
  };
}

/** MapLibre has no way to change its locale later, so relabel its controls in place. */
function relabelControls(root: HTMLElement, ui: MapUiStrings) {
  const label = (selector: string, text: string, asTitle = true) => {
    for (const element of root.querySelectorAll<HTMLElement>(selector)) {
      element.setAttribute("aria-label", text);
      if (asTitle) element.title = text;
    }
  };
  label(".maplibregl-ctrl-zoom-in", ui.zoomIn);
  label(".maplibregl-ctrl-zoom-out", ui.zoomOut);
  label(".maplibregl-ctrl-compass", ui.resetBearing);
  label(".maplibregl-ctrl-attrib-button", ui.toggleAttribution);
  label(
    ".maplibregl-canvas[aria-label], .maplibregl-canvas-container[aria-label]",
    ui.title,
    false,
  );
}

const FLIGHT_MS = 1800;
// Esri answers a missing, wrong or referrer-blocked key with one of these.
const KEY_REJECTED = new Set([401, 403, 498, 499]);

export const createMaplibreGlobe: CreateGlobeView = async (container, options) => {
  const imagery = imagerySource(import.meta.env.VITE_ESRI_API_KEY);
  const relief = clampRelief(options.reliefExaggeration);
  const start = REGIONS[options.region];
  const size = () => [container.clientWidth, container.clientHeight] as const;

  const map = new MapLibreMap({
    container,
    style: buildStyle({
      imagery,
      language: options.language,
      reliefExaggeration: relief,
      waterAnimation: options.waterAnimation,
    }),
    ...("bounds" in start
      ? {
          bounds: start.bounds,
          fitBoundsOptions: { padding: fitPadding(...size()), pitch: start.pitch },
        }
      : { center: start.center, zoom: worldZoom(...size()) }),
    maxPitch: 80,
    pixelRatio: options.lite ? Math.min(window.devicePixelRatio, 1.5) : window.devicePixelRatio,
    canvasContextAttributes: { antialias: !options.lite },
    attributionControl: { compact: true },
    locale: maplibreLocale(options.ui),
  });
  map.addControl(new NavigationControl({ visualizePitch: true }), "top-right");

  // Registered through the resolver (not the styleimagemissing event) so MapLibre has the image
  // before it lays out the first tiles; otherwise early tiles are drawn without the water.
  const water = createWaterImage(() => map.triggerRepaint());
  map.setMissingStyleImageResolver((id) => {
    if (id === WATER_IMAGE_ID && !map.hasImage(id)) map.addImage(id, water);
  });

  let activeImagery: ImagerySource = imagery;
  map.on("error", (event: ErrorEvent & { sourceId?: string }) => {
    const status = (event.error as Error & { status?: number }).status;
    if (
      activeImagery.id !== "esri-world-imagery" ||
      event.sourceId !== "imagery" ||
      status === undefined ||
      !KEY_REJECTED.has(status)
    ) {
      return;
    }
    // A broken key must not blank the globe: fall back to the imagery that needs no key.
    activeImagery = EOX_2016;
    console.warn(`Esri World Imagery rejected the API key (HTTP ${status}); showing EOX 2016.`);
    map.removeLayer("imagery");
    map.removeSource("imagery");
    map.addSource("imagery", { type: "raster", ...EOX_2016 });
    map.addLayer(imageryLayer(), "hillshade");
  });

  // Ready once the style is parsed, not after every tile of the first view has arrived ("load"):
  // the controls work immediately and the imagery streams in as it comes.
  await map.once("style.load");
  water.setEnabled(options.waterAnimation);

  let marker: Marker | undefined;
  let pendingInsets: Insets | undefined;
  const applyInsets = () => {
    const next = pendingInsets;
    pendingInsets = undefined;
    if (!next) return;
    const now = map.getPadding();
    const same = (["top", "right", "bottom", "left"] as const).every((k) => now[k] === next[k]);
    if (!same) map.setPadding(next);
  };
  map.on("moveend", applyInsets);
  const duration = (animate = true) => (animate && !options.reducedMotion ? FLIGHT_MS : 0);
  const visibleBounds = (): Bounds => {
    const bounds = map.getBounds();
    return [
      [bounds.getWest(), bounds.getSouth()],
      [bounds.getEast(), bounds.getNorth()],
    ];
  };

  const view: GlobeView = {
    showRegion(region, { animate = true } = {}) {
      const target = REGIONS[region];
      if ("bounds" in target) {
        map.fitBounds(target.bounds, {
          padding: fitPadding(...size()),
          pitch: target.pitch,
          bearing: 0,
          maxZoom: 9,
          duration: duration(animate),
        });
      } else {
        map.flyTo({
          center: target.center,
          zoom: worldZoom(...size()),
          pitch: 0,
          bearing: 0,
          duration: duration(animate),
        });
      }
    },
    setOverlayInsets(insets) {
      // Changing the padding is a camera move, which would cancel a flight in progress (e.g.
      // when a status line makes the panel taller). Skip no-op changes; defer real ones.
      pendingInsets = insets;
      if (map.isMoving()) return;
      applyInsets();
    },
    showUserLocation(position, label) {
      marker?.remove();
      const element = document.createElement("div");
      element.className = "user-location";
      element.title = label;
      element.setAttribute("role", "img");
      element.setAttribute("aria-label", label);
      marker = new Marker({ element }).setLngLat(position).addTo(map);
      map.flyTo({ center: position, zoom: 10, pitch: 45, duration: duration() });
    },
    setReliefExaggeration(factor) {
      const value = clampRelief(factor);
      map.setTerrain({ source: "terrain", exaggeration: value });
      map.setPaintProperty("hillshade", "hillshade-exaggeration", hillshadeFor(value));
    },
    setWaterAnimation(enabled) {
      water.setEnabled(enabled);
      map.setLayoutProperty("water-shimmer", "visibility", enabled ? "visible" : "none");
    },
    setLanguage(language, ui) {
      for (const id of LABEL_LAYERS) map.setLayoutProperty(id, "text-field", labelField(language));
      relabelControls(container, ui);
    },
    getVisibleBounds: visibleBounds,
    onViewChange(listener) {
      const handler = () => listener(visibleBounds());
      map.on("moveend", handler);
      return () => {
        map.off("moveend", handler);
      };
    },
    destroy() {
      water.setEnabled(false);
      marker?.remove();
      map.remove();
    },
  };
  return view;
};
