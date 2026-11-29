import type { LngLat } from "./types.ts";

export type LocationFailure = "unsupported" | "denied" | "unavailable";

export class LocationError extends Error {
  readonly reason: LocationFailure;

  constructor(reason: LocationFailure) {
    super(`Location ${reason}`);
    this.reason = reason;
  }
}

/**
 * Ask the browser for the user's position. Only ever called from a button press: location is
 * opt-in, never requested on page load, and never sent to the server.
 */
export function requestLocation(geolocation: Geolocation | undefined = navigator.geolocation) {
  return new Promise<LngLat>((resolve, reject) => {
    if (!geolocation) {
      reject(new LocationError("unsupported"));
      return;
    }
    geolocation.getCurrentPosition(
      (position) => resolve([position.coords.longitude, position.coords.latitude]),
      (error) =>
        reject(
          new LocationError(error.code === error.PERMISSION_DENIED ? "denied" : "unavailable"),
        ),
      { enableHighAccuracy: false, timeout: 10_000, maximumAge: 300_000 },
    );
  });
}
