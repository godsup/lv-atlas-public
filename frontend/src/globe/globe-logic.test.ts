import { afterEach, describe, expect, it, vi } from "vitest";
import { fitPadding, overlayInsets, worldZoom } from "./camera.ts";
import { detectCapabilities, type CapabilityProbe } from "./capabilities.ts";
import { EOX_2016, imagerySource } from "./config.ts";
import { LocationError, requestLocation } from "./geolocation.ts";
import { DEFAULT_REGION, REGION_ORDER, REGIONS } from "./regions.ts";
import { clampRelief, hillshadeFor, RELIEF } from "./relief.ts";
import { buildStyle, labelField } from "./style.ts";
import { createWaterImage, WATER_PATTERN_SIZE, waterFrame, waterLevel } from "./waterPattern.ts";

const RIGA: [number, number] = [24.106, 56.949];
const DAUGAVPILS: [number, number] = [26.536, 55.874];
const TALLINN: [number, number] = [24.745, 59.437];

function inside(
  [lng, lat]: [number, number],
  [[w, s], [e, n]]: [[number, number], [number, number]],
) {
  return lng >= w && lng <= e && lat >= s && lat <= n;
}

describe("regions", () => {
  it("offers every region once, starting with Latvia", () => {
    expect(REGION_ORDER).toEqual(["latvia", "baltics", "nordicBaltic", "europe", "world"]);
    expect(DEFAULT_REGION).toBe("latvia");
    expect(Object.keys(REGIONS).sort()).toEqual([...REGION_ORDER].sort());
  });

  it("has well-formed boxes", () => {
    for (const region of Object.values(REGIONS)) {
      if (!("bounds" in region)) continue;
      const [[w, s], [e, n]] = region.bounds;
      expect(w).toBeLessThan(e);
      expect(s).toBeLessThan(n);
      expect(
        Math.abs(w) <= 180 && Math.abs(e) <= 180 && Math.abs(s) <= 85 && Math.abs(n) <= 85,
      ).toBe(true);
    }
  });

  it("frames all of Latvia, and only Latvia, by default", () => {
    const latvia = REGIONS.latvia;
    if (!("bounds" in latvia)) throw new Error("Latvia must be a box");
    expect(inside(RIGA, latvia.bounds)).toBe(true);
    expect(inside(DAUGAVPILS, latvia.bounds)).toBe(true);
    expect(inside(TALLINN, latvia.bounds)).toBe(false);
  });
});

describe("relief", () => {
  it("keeps the factor between ×1 and ×100 in whole steps", () => {
    expect(RELIEF.default).toBe(50);
    expect(clampRelief(0)).toBe(1);
    expect(clampRelief(120)).toBe(100);
    expect(clampRelief(4.4)).toBe(4);
    expect(clampRelief(Number.NaN)).toBe(RELIEF.default);
  });

  it("strengthens the hillshade as the relief grows", () => {
    expect(hillshadeFor(1)).toBe(0.15);
    expect(hillshadeFor(1)).toBeLessThan(hillshadeFor(10));
    expect(hillshadeFor(10)).toBeLessThan(hillshadeFor(50));
    expect(hillshadeFor(100)).toBe(1);
  });
});

describe("camera", () => {
  it("fits the whole globe into the smaller screen side", () => {
    const diameter = (512 / Math.PI) * 2 ** worldZoom(800, 600);
    expect(diameter).toBeCloseTo(0.8 * 600, 5);
    expect(worldZoom(10, 10)).toBe(0); // never below the whole-planet zoom
  });

  it("pads more on bigger screens", () => {
    expect(fitPadding(1600, 900)).toBeGreaterThan(fitPadding(375, 700));
  });

  const rect = (left: number, top: number, width: number, height: number) => ({
    left,
    top,
    width,
    height,
    right: left + width,
    bottom: top + height,
  });

  it("keeps regions clear of a sidebar panel on desktop", () => {
    const stage = rect(0, 50, 1280, 700);
    expect(overlayInsets(stage, rect(16, 66, 336, 280))).toEqual({
      top: 0,
      right: 0,
      bottom: 0,
      left: 352,
    });
  });

  it("keeps regions clear of a sheet floating over the map", () => {
    const map = rect(0, 50, 390, 700);
    expect(overlayInsets(map, rect(8, 450, 374, 292))).toEqual({
      top: 0,
      right: 0,
      bottom: 300,
      left: 0,
    });
  });

  it("needs no inset when the panel sits below the map, as on phones", () => {
    const map = rect(0, 50, 375, 450);
    expect(overlayInsets(map, rect(0, 500, 375, 260))).toEqual({
      top: 0,
      right: 0,
      bottom: 0,
      left: 0,
    });
  });

  it("ignores a panel that isn't laid out", () => {
    expect(overlayInsets(rect(0, 0, 800, 600), rect(0, 0, 0, 0))).toEqual({
      top: 0,
      right: 0,
      bottom: 0,
      left: 0,
    });
  });
});

describe("capabilities", () => {
  const probe = (overrides: Partial<CapabilityProbe> = {}): CapabilityProbe => ({
    hasWebGL2: () => true,
    matches: () => false,
    viewportWidth: 1280,
    ...overrides,
  });

  it("treats a desktop with WebGL 2 as fully capable", () => {
    expect(detectCapabilities(probe())).toEqual({
      webgl2: true,
      lite: false,
      reducedMotion: false,
    });
  });

  it("uses lite mode on phones and weak devices", () => {
    const phone = probe({ matches: (q) => q === "(pointer: coarse)", viewportWidth: 390 });
    expect(detectCapabilities(phone).lite).toBe(true);
    expect(detectCapabilities(probe({ deviceMemory: 2 })).lite).toBe(true);
    expect(detectCapabilities(probe({ saveData: true })).lite).toBe(true);
    // A touch laptop with a big screen is not a phone.
    expect(detectCapabilities(probe({ matches: (q) => q === "(pointer: coarse)" })).lite).toBe(
      false,
    );
  });

  it("notices reduced motion and missing WebGL 2", () => {
    const reduced = probe({ matches: (q) => q === "(prefers-reduced-motion: reduce)" });
    expect(detectCapabilities(reduced).reducedMotion).toBe(true);
    expect(detectCapabilities(probe({ hasWebGL2: () => false })).webgl2).toBe(false);
  });
});

describe("imagery source", () => {
  it("uses Esri World Imagery when a key is configured", () => {
    const source = imagerySource("abc/123+key");
    expect(source.id).toBe("esri-world-imagery");
    expect(source.tiles[0]).toContain("ibasemaps-api.arcgis.com");
    expect(source.tiles[0]).toContain("token=abc%2F123%2Bkey");
    expect(source.attribution).toContain("Powered by");
    expect(source.attribution).toContain("Esri, Vantor, Earthstar Geographics");
  });

  it("falls back to EOX 2016 without a key", () => {
    expect(imagerySource(undefined)).toBe(EOX_2016);
    expect(imagerySource("   ")).toBe(EOX_2016);
  });
});

describe("map style", () => {
  const style = buildStyle({
    imagery: EOX_2016,
    language: "lv",
    reliefExaggeration: 3,
    waterAnimation: false,
  });
  const layer = (id: string) => style.layers.find((l) => l.id === id);

  it("is a globe with exaggerated terrain and an atmosphere", () => {
    expect(style.projection).toEqual({ type: "globe" });
    expect(style.terrain).toEqual({ source: "terrain", exaggeration: 3 });
    expect(style.sky?.["atmosphere-blend"]).toBeDefined();
  });

  it("draws imagery first and credits every source", () => {
    expect(style.layers[0]?.id).toBe("imagery");
    const imagery = style.sources.imagery;
    const terrain = style.sources.terrain;
    expect(imagery?.type === "raster" && imagery.attribution).toContain("EOX");
    expect(terrain?.type === "raster-dem" && terrain.attribution).toContain("Terrain");
  });

  it("hides the water animation when it is off", () => {
    const water = layer("water-shimmer");
    expect(water?.type === "fill" && water.layout?.visibility).toBe("none");
  });

  it("labels places in the UI language", () => {
    expect(JSON.stringify(labelField("lv"))).toContain("name:lv");
    expect(JSON.stringify(labelField("en"))).toContain("name:en");
    const labels = layer("labels-places");
    expect(labels?.type === "symbol" && labels.layout?.["text-field"]).toEqual(labelField("lv"));
  });
});

describe("water pattern", () => {
  it("repeats seamlessly across tile edges", () => {
    for (const [x, y] of [
      [0, 0],
      [5, 17],
      [63, 31],
    ]) {
      expect(waterLevel(x + 64, y, 1.7, 64)).toBeCloseTo(waterLevel(x, y, 1.7, 64), 9);
      expect(waterLevel(x, y + 64, 1.7, 64)).toBeCloseTo(waterLevel(x, y, 1.7, 64), 9);
    }
  });

  it("is faint, soft light over the imagery", () => {
    const size = WATER_PATTERN_SIZE;
    const frame = waterFrame(0);
    expect(frame).toHaveLength(size * size * 4);
    const alpha = (x: number, y: number) => frame[(y * size + x) * 4 + 3] ?? 0;
    const alphas = frame.filter((_, i) => i % 4 === 3);
    const mean = alphas.reduce((sum, a) => sum + a, 0) / alphas.length;
    expect(Math.max(...alphas)).toBeGreaterThan(40); // visible swells…
    expect(mean).toBeLessThan(40); // …that stay faint
    // No sparkles: neighbouring pixels differ only a little.
    let steepest = 0;
    for (let y = 0; y < size; y += 1) {
      for (let x = 1; x < size; x += 1)
        steepest = Math.max(steepest, Math.abs(alpha(x, y) - alpha(x - 1, y)));
    }
    expect(steepest).toBeLessThanOrEqual(3);
  });

  it("drifts slowly", () => {
    const a = waterFrame(0);
    const b = waterFrame(0.1); // one frame later
    let biggest = 0;
    for (let i = 3; i < a.length; i += 4)
      biggest = Math.max(biggest, Math.abs((a[i] ?? 0) - (b[i] ?? 0)));
    expect(biggest).toBeGreaterThan(0);
    expect(biggest).toBeLessThanOrEqual(4);
  });

  describe("animated image", () => {
    afterEach(() => {
      vi.useRealTimers();
    });

    it("only asks for frames while enabled", () => {
      vi.useFakeTimers();
      let now = 0;
      const requestFrame = vi.fn();
      const image = createWaterImage(requestFrame, () => now);

      expect(image.render()).toBe(false);
      vi.advanceTimersByTime(1000);
      expect(requestFrame).not.toHaveBeenCalled();

      image.setEnabled(true);
      vi.advanceTimersByTime(1000);
      expect(requestFrame).toHaveBeenCalled();
      now = 500;
      const before = image.data;
      expect(image.render()).toBe(true);
      expect(image.data).not.toBe(before);
      expect(image.render()).toBe(false); // throttled: same moment, no new frame

      image.setEnabled(false);
      requestFrame.mockClear();
      vi.advanceTimersByTime(1000);
      expect(requestFrame).not.toHaveBeenCalled();
    });
  });
});

describe("geolocation", () => {
  const geolocation = (outcome: "ok" | "denied" | "timeout"): Geolocation =>
    ({
      getCurrentPosition: (success: PositionCallback, failure?: PositionErrorCallback | null) => {
        if (outcome === "ok") {
          success({ coords: { longitude: 24.1, latitude: 56.9 } } as GeolocationPosition);
        } else {
          const code = outcome === "denied" ? 1 : 3;
          failure?.({ code, PERMISSION_DENIED: 1 } as GeolocationPositionError);
        }
      },
    }) as unknown as Geolocation;

  it("resolves to [longitude, latitude]", async () => {
    await expect(requestLocation(geolocation("ok"))).resolves.toEqual([24.1, 56.9]);
  });

  it("says why it failed", async () => {
    await expect(requestLocation(geolocation("denied"))).rejects.toMatchObject({
      reason: "denied",
    });
    await expect(requestLocation(geolocation("timeout"))).rejects.toMatchObject({
      reason: "unavailable",
    });
    await expect(requestLocation(undefined)).rejects.toBeInstanceOf(LocationError);
  });
});
