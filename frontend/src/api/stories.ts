import type { LngLat } from "../globe/types.ts";

/** Text in several languages: {"lv": "...", "en": "..."}. */
export type Localized = Record<string, string>;

export type ClaimStatus = "confirmed" | "claimed";

export interface GeoPolygon {
  type: "Polygon";
  coordinates: LngLat[][];
}

export interface StorySummary {
  slug: string;
  headline: Localized;
  place_name: Localized;
  /** A point, or a point inside the area. */
  pin: LngLat;
  area: GeoPolygon | null;
  published_at: string;
  updated_at: string;
  is_sample: boolean;
  corrected: boolean;
}

export interface Source {
  id: number;
  url: string;
  title: string;
  kind: "article" | "primary_document" | "statement";
  outlet: string | null;
  publisher: string | null;
  published_on: string | null;
}

export interface Claim {
  id: number;
  text: Localized;
  status: ClaimStatus;
  source_ids: number[];
}

export interface Sentence {
  text: Localized;
  claim_ids: number[];
  status: ClaimStatus;
}

export interface Quote {
  speaker: string;
  speaker_role: Localized | null;
  text: string;
  language: string;
  translation: Localized | null;
  source_id: number;
}

export interface PictureItem {
  kind: "criticism" | "response" | "documents";
  text: Localized;
  source_ids: number[];
}

export interface Coverage {
  outlet: string;
  framing: Localized;
  source_id: number;
}

export interface Correction {
  corrected_at: string;
  what_was_wrong: Localized;
  what_changed: Localized;
}

export interface StoryDetail extends StorySummary {
  sentences: Sentence[];
  claims: Claim[];
  quotes: Quote[];
  picture: PictureItem[];
  coverage: Coverage[];
  sources: Source[];
  corrections: Correction[];
}

export interface CorrectionEntry extends Correction {
  story_slug: string;
  story_headline: Localized;
}

export class NotFoundError extends Error {}

const TIMEOUT_MS = 10_000;

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch(path, {
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    headers: { Accept: "application/json" },
  });
  if (response.status === 404) throw new NotFoundError(path);
  if (!response.ok) throw new Error(`${path} failed with HTTP ${response.status}`);
  return (await response.json()) as T;
}

export function fetchStories(signal?: AbortSignal): Promise<StorySummary[]> {
  return getJson("/api/stories", signal);
}

export function fetchStory(slug: string, signal?: AbortSignal): Promise<StoryDetail> {
  return getJson(`/api/stories/${encodeURIComponent(slug)}`, signal);
}

export function fetchCorrections(signal?: AbortSignal): Promise<CorrectionEntry[]> {
  return getJson("/api/corrections", signal);
}
