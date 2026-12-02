/** The cached weather snapshot (backend app/api/weather.py). */

export interface WeatherGrid {
  lon0: number;
  lat0: number;
  dlon: number;
  dlat: number;
  nx: number;
  ny: number;
}

export interface StormCell {
  lon: number;
  lat: number;
  reasons: ("wind" | "gusts" | "waves")[];
}

export interface Weather {
  source: string;
  attribution: string;
  attribution_url: string;
  fetched_at: string;
  valid_at: string;
  stale: boolean;
  grid: WeatherGrid;
  wind: { speed: (number | null)[]; direction: (number | null)[]; gusts: (number | null)[] };
  waves: { height: (number | null)[]; direction: (number | null)[]; period: (number | null)[] };
  storms: StormCell[];
}

export class NoWeatherError extends Error {}

export async function fetchWeather(signal?: AbortSignal): Promise<Weather> {
  const timeout = AbortSignal.timeout(10_000);
  const response = await fetch("/api/weather", {
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    headers: { Accept: "application/json" },
  });
  if (response.status === 404) throw new NoWeatherError("no weather yet");
  if (!response.ok) throw new Error(`/api/weather failed with HTTP ${response.status}`);
  return (await response.json()) as Weather;
}
