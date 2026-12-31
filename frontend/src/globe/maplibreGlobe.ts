/**
 * The MapLibre GL JS implementation of GlobeView. Loaded lazily (with MapLibre itself), so the
 * page shell renders before the ~1 MB map library arrives.
 */
import "maplibre-gl/dist/maplibre-gl.css";
import {
  type ErrorEvent,
  type GeoJSONSource,
  MapLibreMap,
  type MapLayerMouseEvent,
  Marker,
  NavigationControl,
  setWorkerUrl,
} from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import type { MilitaryKind } from "../api/military.ts";
import { centerOffset, fitPadding, framePadding, freeSize, worldZoom } from "./camera.ts";
import { EOX_2016, type ImagerySource, imagerySource } from "./config.ts";
import {
  contactFeatures,
  ICON_PATHS,
  MILITARY_COLORS,
  MILITARY_KINDS,
  militaryIcon,
  militaryLayer,
  militaryRing,
  militarySource,
} from "./military.ts";
import { REGIONS } from "./regions.ts";
import { clampRelief, hillshadeFor } from "./relief.ts";
import { areaFeatures, pinFeatures } from "./storyFeatures.ts";
import {
  buildStyle,
  imageryLayer,
  LABEL_LAYERS,
  labelField,
  selectedFilter,
  STORY_AREA_SOURCE,
  STORY_CLUSTER_MAX_ZOOM,
  STORY_LAYERS,
  STORY_SOURCE,
  WEATHER_LAYERS,
  WEATHER_SOURCES,
} from "./style.ts";
import type {
  Bounds,
  CreateGlobeView,
  GlobeView,
  Insets,
  MapUiStrings,
  StoryPin,
} from "./types.ts";
import { createWaterImage, WATER_IMAGE_ID } from "./waterPattern.ts";
import {
  NO_WEATHER_LAYERS,
  stormCells,
  WAVE_STOPS,
  waveArrows,
  wavePoints,
  windField,
  type WeatherLayers,
} from "./weather.ts";
import { WindParticles } from "./windParticles.ts";

const EMPTY = { type: "FeatureCollection" as const, features: [] };
/** Particles on the far side of the globe aren't drawn. */
const VISIBLE_ANGLE = 80;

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

/** A plane, ship or diamond silhouette with a dark edge, drawn at twice its shown size. */
function drawIcon(path: string, color: string): ImageData {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = ICON_PX;
  const context = canvas.getContext("2d")!;
  context.scale(ICON_PX / 26, ICON_PX / 26);
  context.translate(1, 1);
  const shape = new Path2D(path);
  context.lineJoin = "round";
  context.lineWidth = 2;
  context.strokeStyle = "rgba(5, 12, 24, 0.9)";
  context.stroke(shape);
  context.fillStyle = color;
  context.fill(shape);
  return context.getImageData(0, 0, ICON_PX, ICON_PX);
}

const ICON_PX = 56;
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
  // Bottom left: the news panel takes the right side, the controls panel the top left.
  map.addControl(new NavigationControl({ visualizePitch: true }), "bottom-left");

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
  // The panels' insets go into each camera move (fitBounds padding, flight offsets), never into
  // the map's own padding: with padding set, MapLibre's globe fitBounds checks the fit against
  // the padded canvas but picks the zoom from the whole one, so regions overflowed under the
  // panels. Storing them also means a resizing panel never interrupts a flight.
  let insets: Insets = { top: 0, right: 0, bottom: 0, left: 0 };
  const duration = (animate = true) => (animate && !options.reducedMotion ? FLIGHT_MS : 0);
  const visibleBounds = (): Bounds => {
    const bounds = map.getBounds();
    return [
      [bounds.getWest(), bounds.getSouth()],
      [bounds.getEast(), bounds.getNorth()],
    ];
  };

  // Story pins: clusters zoom in when clicked, pins report their story.
  // Weather (M6): GeoJSON layers for waves and storms, under the story pins, hidden until asked
  // for; wind particles on a canvas, created the first time wind is switched on.
  for (const id of Object.values(WEATHER_SOURCES))
    map.addSource(id, { type: "geojson", data: EMPTY });
  const hidden = { visibility: "none" as const };
  map.addLayer(
    {
      id: WEATHER_LAYERS.waves,
      type: "circle",
      source: WEATHER_SOURCES.waves,
      layout: hidden,
      paint: {
        // A little over one grid step across at every zoom, blurred so neighbours blend.
        "circle-radius": ["interpolate", ["exponential", 2], ["zoom"], 2, 8, 10, 2100],
        "circle-blur": 1,
        "circle-opacity": 0.6,
        "circle-pitch-alignment": "map",
        "circle-color": [
          "interpolate",
          ["linear"],
          ["get", "height"],
          ...WAVE_STOPS.flatMap(([height, colour]) => [height, colour]),
        ],
      },
    },
    STORY_LAYERS.areaFill,
  );
  map.addLayer(
    {
      id: WEATHER_LAYERS.waveArrows,
      type: "line",
      source: WEATHER_SOURCES.waveArrows,
      layout: { ...hidden, "line-cap": "round" },
      paint: { "line-color": "#ffffff", "line-opacity": 0.75, "line-width": 1.5 },
    },
    STORY_LAYERS.areaFill,
  );
  map.addLayer(
    {
      id: WEATHER_LAYERS.stormFill,
      type: "fill",
      source: WEATHER_SOURCES.storms,
      layout: hidden,
      paint: { "fill-color": "#ff3b30", "fill-opacity": 0.28 },
    },
    STORY_LAYERS.areaFill,
  );
  map.addLayer(
    {
      id: WEATHER_LAYERS.stormLine,
      type: "line",
      source: WEATHER_SOURCES.storms,
      layout: hidden,
      paint: { "line-color": "#ff3b30", "line-width": 2, "line-dasharray": [2, 1] },
    },
    STORY_LAYERS.areaFill,
  );
  let weatherLayers: WeatherLayers = NO_WEATHER_LAYERS;
  let wind: ReturnType<typeof windField> | null = null;
  let particles: WindParticles | null = null;
  const RAD = Math.PI / 180;
  const onFarSide = ([lon, lat]: [number, number]) => {
    const center = map.getCenter();
    const cos =
      Math.sin(lat * RAD) * Math.sin(center.lat * RAD) +
      Math.cos(lat * RAD) * Math.cos(center.lat * RAD) * Math.cos((lon - center.lng) * RAD);
    return cos < Math.cos(VISIBLE_ANGLE * RAD);
  };
  const showWind = () => {
    if (weatherLayers.wind && !particles) {
      particles = new WindParticles(
        {
          container,
          project: (point) => (onFarSide(point) ? null : map.project(point)),
          zoom: () => map.getZoom(),
          onMove: (listener) => {
            map.on("move", listener);
            return () => {
              map.off("move", listener);
            };
          },
        },
        options.lite ? 400 : 1500,
      );
      particles.setField(wind);
    }
    particles?.setRunning(weatherLayers.wind && wind !== null);
  };

  // Military planes and ships: icons turned to their heading, above the weather and the story
  // areas but under the story pins.
  const militaryListeners = new Set<(kind: MilitaryKind, id: string) => void>();
  for (const kind of MILITARY_KINDS) {
    const color = MILITARY_COLORS[kind];
    const image = { pixelRatio: 2 };
    map.addImage(militaryIcon(kind, true), drawIcon(ICON_PATHS[kind], color), image);
    map.addImage(militaryIcon(kind, false), drawIcon(ICON_PATHS.still, color), image);
    map.addSource(militarySource(kind), { type: "geojson", data: EMPTY });
    map.addLayer(
      {
        id: militaryRing(kind),
        type: "circle",
        source: militarySource(kind),
        filter: selectedFilter(null),
        paint: {
          "circle-color": "rgba(0, 0, 0, 0)",
          "circle-radius": 18,
          "circle-stroke-color": "#ffffff",
          "circle-stroke-width": 2.5,
          "circle-pitch-alignment": "viewport",
        },
      },
      STORY_LAYERS.clusters,
    );
    map.addLayer(
      {
        id: militaryLayer(kind),
        type: "symbol",
        source: militarySource(kind),
        layout: {
          "icon-image": ["get", "icon"],
          "icon-size": ["interpolate", ["linear"], ["zoom"], 2, 0.7, 7, 1],
          "icon-rotate": ["get", "heading"],
          "icon-rotation-alignment": "map",
          "icon-allow-overlap": true,
          "icon-ignore-placement": true,
          "text-field": ["step", ["zoom"], "", 5, ["get", "label"]],
          "text-font": ["Noto Sans Bold"],
          "text-size": 11,
          "text-offset": [0, 1.5],
          "text-anchor": "top",
          "text-optional": true,
        },
        paint: {
          "text-color": color,
          "text-halo-color": "rgba(5, 12, 24, 0.9)",
          "text-halo-width": 1.4,
        },
      },
      STORY_LAYERS.clusters,
    );
    map.on("click", militaryLayer(kind), (event: MapLayerMouseEvent) => {
      // A story pin on top wins the click.
      const pinsHere = map.queryRenderedFeatures(event.point, {
        layers: [STORY_LAYERS.clusters, STORY_LAYERS.pins],
      });
      const id = event.features?.[0]?.properties.id as string | undefined;
      if (!id || pinsHere.length > 0) return;
      for (const listener of militaryListeners) listener(kind, id);
    });
  }

  let pins: StoryPin[] = [];
  const storyListeners = new Set<(id: string) => void>();
  const storySource = () => map.getSource<GeoJSONSource>(STORY_SOURCE);
  map.on("click", STORY_LAYERS.clusters, (event: MapLayerMouseEvent) => {
    const feature = event.features?.[0];
    const clusterId = feature?.properties.cluster_id as number | undefined;
    const source = storySource();
    if (!feature || clusterId === undefined || !source || feature.geometry.type !== "Point") return;
    const center = feature.geometry.coordinates as [number, number];
    void source.getClusterExpansionZoom(clusterId).then((zoom) => {
      map.easeTo({ center, zoom: zoom + 0.5, duration: duration() });
    });
  });
  map.on("click", STORY_LAYERS.pins, (event: MapLayerMouseEvent) => {
    const id = event.features?.[0]?.properties.id as string | undefined;
    if (id) for (const listener of storyListeners) listener(id);
  });
  const clickable = [
    STORY_LAYERS.clusters,
    STORY_LAYERS.pins,
    ...MILITARY_KINDS.map(militaryLayer),
  ];
  for (const layer of clickable) {
    map.on("mouseenter", layer, () => {
      map.getCanvas().style.cursor = "pointer";
    });
    map.on("mouseleave", layer, () => {
      map.getCanvas().style.cursor = "";
    });
  }

  const view: GlobeView = {
    showRegion(region, { animate = true } = {}) {
      const target = REGIONS[region];
      if ("bounds" in target) {
        map.fitBounds(target.bounds, {
          padding: framePadding(fitPadding(...size()), insets),
          pitch: target.pitch,
          bearing: 0,
          maxZoom: 9,
          duration: duration(animate),
        });
      } else {
        map.flyTo({
          center: target.center,
          zoom: worldZoom(...freeSize(...size(), insets)),
          offset: centerOffset(insets),
          pitch: 0,
          bearing: 0,
          duration: duration(animate),
        });
      }
    },
    setOverlayInsets(next) {
      insets = next;
    },
    showUserLocation(position, label) {
      marker?.remove();
      const element = document.createElement("div");
      element.className = "user-location";
      element.title = label;
      element.setAttribute("role", "img");
      element.setAttribute("aria-label", label);
      marker = new Marker({ element }).setLngLat(position).addTo(map);
      map.flyTo({
        center: position,
        zoom: 10,
        pitch: 45,
        offset: centerOffset(insets),
        duration: duration(),
      });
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
    setStories(next) {
      pins = next;
      storySource()?.setData(pinFeatures(next));
      map.getSource<GeoJSONSource>(STORY_AREA_SOURCE)?.setData(areaFeatures(next));
    },
    setSelectedStory(id) {
      const selected = selectedFilter(id);
      map.setFilter(STORY_LAYERS.selectedPin, ["all", ["!", ["has", "point_count"]], selected]);
      map.setPaintProperty(STORY_LAYERS.areaFill, "fill-opacity", ["case", selected, 0.22, 0.08]);
      map.setPaintProperty(STORY_LAYERS.areaLine, "line-width", ["case", selected, 2.5, 1.2]);
    },
    focusStory(id) {
      const pin = pins.find((candidate) => candidate.id === id);
      if (!pin) return;
      // Already in sight: drawn as its own pin (not in a cluster), and not under a panel.
      const drawn = map.queryRenderedFeatures({
        layers: [STORY_LAYERS.pins],
        filter: ["==", ["get", "id"], id],
      });
      const [width, height] = size();
      const at = map.project(pin.position);
      if (
        drawn.length > 0 &&
        at.x >= insets.left &&
        at.x <= width - insets.right &&
        at.y >= insets.top &&
        at.y <= height - insets.bottom
      ) {
        return;
      }
      map.flyTo({
        center: pin.position,
        zoom: Math.max(map.getZoom(), STORY_CLUSTER_MAX_ZOOM + 1),
        offset: centerOffset(insets),
        duration: duration(),
      });
    },
    setWeather(weather) {
      wind = weather ? windField(weather) : null;
      map
        .getSource<GeoJSONSource>(WEATHER_SOURCES.waves)
        ?.setData(weather ? wavePoints(weather) : EMPTY);
      map
        .getSource<GeoJSONSource>(WEATHER_SOURCES.waveArrows)
        ?.setData(weather ? waveArrows(weather) : EMPTY);
      map
        .getSource<GeoJSONSource>(WEATHER_SOURCES.storms)
        ?.setData(weather ? stormCells(weather) : EMPTY);
      particles?.setField(wind);
      showWind();
    },
    setWeatherLayers(layers) {
      weatherLayers = layers;
      const show = (id: string, on: boolean) =>
        map.setLayoutProperty(id, "visibility", on ? "visible" : "none");
      show(WEATHER_LAYERS.waves, layers.waves);
      show(WEATHER_LAYERS.waveArrows, layers.waves);
      show(WEATHER_LAYERS.stormFill, layers.storms);
      show(WEATHER_LAYERS.stormLine, layers.storms);
      showWind();
    },
    setMilitary(kind, contacts) {
      map.getSource<GeoJSONSource>(militarySource(kind))?.setData(contactFeatures(kind, contacts));
    },
    setSelectedMilitary(id) {
      for (const kind of MILITARY_KINDS) map.setFilter(militaryRing(kind), selectedFilter(id));
    },
    onMilitaryClick(listener) {
      militaryListeners.add(listener);
      return () => {
        militaryListeners.delete(listener);
      };
    },
    onStoryClick(listener) {
      storyListeners.add(listener);
      return () => {
        storyListeners.delete(listener);
      };
    },
    onViewChange(listener) {
      const handler = () => listener(visibleBounds());
      map.on("moveend", handler);
      return () => {
        map.off("moveend", handler);
      };
    },
    destroy() {
      storyListeners.clear();
      militaryListeners.clear();
      particles?.destroy();
      water.setEnabled(false);
      marker?.remove();
      map.remove();
    },
  };
  return view;
};
