export interface WorkerStatus {
  alive: boolean;
  last_seen: string | null;
  seconds_ago: number | null;
}

export interface Health {
  status: "ok" | "unavailable";
  version: string;
  database: "ok" | "unavailable";
  postgis_version: string | null;
  worker: WorkerStatus;
}

// Past this, treat the API as unreachable instead of waiting on a hung request.
const TIMEOUT_MS = 10_000;

export async function fetchHealth(signal?: AbortSignal): Promise<Health> {
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const response = await fetch("/api/health", {
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    headers: { Accept: "application/json" },
  });
  // A 503 still carries a health report: the API answered, the database didn't.
  if (!response.ok && response.status !== 503) {
    throw new Error(`Health check failed with HTTP ${response.status}`);
  }
  return (await response.json()) as Health;
}
