import type { Contact, MilitaryKind } from "../api/military.ts";
import type { Weather } from "../api/weather.ts";
import type { Language } from "../i18n.ts";
import type { WeatherLayers } from "./weather.ts";

/** [longitude, latitude] in degrees. */
export type LngLat = [number, number];
/** [[west, south], [east, north]] in degrees. */
export type Bounds = [LngLat, LngLat];

export type RegionId = "latvia" | "baltics" | "nordicBaltic" | "europe" | "world";

/** Labels of the map's own controls (screen readers and tooltips), in the UI language. */
export interface MapUiStrings {
  title: string;
  zoomIn: string;
  zoomOut: string;
  resetBearing: string;
  toggleAttribution: string;
}

export interface GlobeOptions {
  language: Language;
  ui: MapUiStrings;
  region: RegionId;
  reliefExaggeration: number;
  waterAnimation: boolean;
  /** Cheaper rendering for phones and weak devices. */
  lite: boolean;
  /** The user asked for less motion: no camera flights. */
  reducedMotion: boolean;
}

/** A story on the map: a pin, and an outline when the story is about an area. */
export interface StoryPin {
  id: string;
  position: LngLat;
  area: { type: "Polygon"; coordinates: LngLat[][] } | null;
}

/** Screen space (px) covered by the page's own panels, which the camera should avoid. */
export interface Insets {
  top: number;
  right: number;
  bottom: number;
  left: number;
}

/**
 * The map behind a thin interface (docs/decisions.md): the app only talks to this, so the
 * renderer (MapLibre today) can be swapped without touching the UI.
 */
export interface GlobeView {
  showRegion(region: RegionId, options?: { animate?: boolean }): void;
  /** Keep framed regions and flight targets clear of the page's panels over the map. */
  setOverlayInsets(insets: Insets): void;
  showUserLocation(position: LngLat, label: string): void;
  setReliefExaggeration(factor: number): void;
  setWaterAnimation(enabled: boolean): void;
  setLanguage(language: Language, ui: MapUiStrings): void;
  /** What is visible right now; the story list is filtered by it. */
  getVisibleBounds(): Bounds;
  /** Replace the story pins (clustered when zoomed out). */
  setStories(pins: StoryPin[]): void;
  /** Highlight one story's pin and area, or none. */
  setSelectedStory(id: string | null): void;
  /**
   * Bring a story's pin into sight, close enough that it isn't in a cluster. Does nothing if
   * the pin is already drawn on its own and clear of the panels.
   */
  focusStory(id: string): void;
  onStoryClick(listener: (id: string) => void): () => void;
  /** The cached weather snapshot the layers draw from (null: none yet). */
  setWeather(weather: Weather | null): void;
  /** Which weather layers show: wind particles, waves, storm areas. All off by default. */
  setWeatherLayers(layers: WeatherLayers): void;
  /** The military planes or ships to draw; an empty list hides them. */
  setMilitary(kind: MilitaryKind, contacts: Contact[]): void;
  /** Ring one plane or ship, or none. */
  setSelectedMilitary(id: string | null): void;
  onMilitaryClick(listener: (kind: MilitaryKind, id: string) => void): () => void;
  onViewChange(listener: (bounds: Bounds) => void): () => void;
  destroy(): void;
}

export type CreateGlobeView = (container: HTMLElement, options: GlobeOptions) => Promise<GlobeView>;
