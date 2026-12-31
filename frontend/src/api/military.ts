/** The latest military planes or ships (backend app/api/military.py). */

export type MilitaryKind = "aircraft" | "ships";

/** One plane or ship, as it last reported itself. */
export interface Contact {
  id: string;
  /** A plane's flight callsign, a ship's name. */
  name: string | null;
  /** A plane's registration, a ship's radio callsign. */
  registration: string | null;
  /** ICAO aircraft type code, e.g. "C17". */
  type: string | null;
  /** ISO 3166-1 code of the state the transponder is registered to. */
  country: string | null;
  lon: number;
  lat: number;
  altitude_m: number | null;
  on_ground: boolean;
  speed_kn: number | null;
  heading: number | null;
  seen_at: string;
}

export interface MilitaryLayer {
  kind: MilitaryKind;
  source: string;
  source_url: string;
  license: string;
  license_url: string;
  fetched_at: string;
  /** The feed has been silent for too long; the API then sends no positions. */
  stale: boolean;
  contacts: Contact[];
}

export class NoPositionsError extends Error {}

export async function fetchMilitary(
  kind: MilitaryKind,
  signal: AbortSignal,
): Promise<MilitaryLayer> {
  const response = await fetch(`/api/military/${kind}`, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(10_000)]),
    headers: { Accept: "application/json" },
  });
  if (response.status === 404) throw new NoPositionsError("no positions yet");
  if (!response.ok) throw new Error(`/api/military/${kind} failed with HTTP ${response.status}`);
  return (await response.json()) as MilitaryLayer;
}
