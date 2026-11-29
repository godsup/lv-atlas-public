/** What this device can and should render. */
export interface Capabilities {
  /** MapLibre GL JS 6 needs WebGL 2; without it the page shows a fallback instead of the globe. */
  webgl2: boolean;
  /** Phones and weak devices: lower resolution, no water animation by default. */
  lite: boolean;
  reducedMotion: boolean;
}

export interface CapabilityProbe {
  hasWebGL2(): boolean;
  matches(mediaQuery: string): boolean;
  viewportWidth: number;
  /** navigator.deviceMemory in GB, where the browser exposes it. */
  deviceMemory?: number;
  /** navigator.connection.saveData, where the browser exposes it. */
  saveData?: boolean;
}

export function detectCapabilities(probe: CapabilityProbe = browserProbe()): Capabilities {
  const phone = probe.matches("(pointer: coarse)") && probe.viewportWidth < 768;
  const weak =
    (probe.deviceMemory !== undefined && probe.deviceMemory < 4) || probe.saveData === true;
  return {
    webgl2: probe.hasWebGL2(),
    lite: phone || weak,
    reducedMotion: probe.matches("(prefers-reduced-motion: reduce)"),
  };
}

interface NavigatorHints {
  deviceMemory?: number;
  connection?: { saveData?: boolean };
}

function browserProbe(): CapabilityProbe {
  const hints = navigator as Navigator & NavigatorHints;
  return {
    hasWebGL2: () => {
      try {
        return document.createElement("canvas").getContext("webgl2") !== null;
      } catch {
        return false;
      }
    },
    matches: (query) => window.matchMedia?.(query).matches ?? false,
    viewportWidth: window.innerWidth,
    deviceMemory: hints.deviceMemory,
    saveData: hints.connection?.saveData,
  };
}
