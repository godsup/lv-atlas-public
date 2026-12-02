import type { Localized } from "./stories.ts";

/** A published caricature (backend app/api/satire.py). */
export interface Caricature {
  id: number;
  published_at: string;
  image_url: string;
  ai_generated: boolean;
  politician: string;
  party: string | null;
  animal: string;
  quote: string;
  quote_language: string;
  translation: Localized | null;
  speaker_role: Localized | null;
  source_url: string;
  source_title: string;
  source_outlet: string | null;
  story_slug: string;
  story_headline: Localized;
}

export async function fetchCaricatures(signal?: AbortSignal): Promise<Caricature[]> {
  const timeout = AbortSignal.timeout(10_000);
  const response = await fetch("/api/caricatures", {
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    headers: { Accept: "application/json" },
  });
  if (!response.ok) throw new Error(`/api/caricatures failed with HTTP ${response.status}`);
  return (await response.json()) as Caricature[];
}
