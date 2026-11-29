import type { Language } from "../i18n.ts";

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
  /** Keep framed regions clear of the controls panel (left on desktop, bottom on phones). */
  setOverlayInsets(insets: Insets): void;
  showUserLocation(position: LngLat, label: string): void;
  setReliefExaggeration(factor: number): void;
  setWaterAnimation(enabled: boolean): void;
  setLanguage(language: Language, ui: MapUiStrings): void;
  /** What is visible right now. M2 filters the story list by it. */
  getVisibleBounds(): Bounds;
  onViewChange(listener: (bounds: Bounds) => void): () => void;
  destroy(): void;
}

export type CreateGlobeView = (container: HTMLElement, options: GlobeOptions) => Promise<GlobeView>;
