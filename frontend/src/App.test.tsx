import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App.tsx";
import type { Health } from "./api/health.ts";
import i18n from "./i18n.ts";
import en from "./locales/en.json";
import lv from "./locales/lv.json";

// The real globe needs WebGL, which jsdom lacks: the tests drive a stand-in GlobeView.
const mocks = vi.hoisted(() => ({
  capabilities: { webgl2: true, lite: false, reducedMotion: false },
  view: {
    showRegion: vi.fn(),
    setOverlayInsets: vi.fn(),
    showUserLocation: vi.fn(),
    setReliefExaggeration: vi.fn(),
    setWaterAnimation: vi.fn(),
    setLanguage: vi.fn(),
    getVisibleBounds: vi.fn(),
    onViewChange: vi.fn(),
    destroy: vi.fn(),
  },
}));
const createGlobe = vi.hoisted(() => vi.fn(async () => mocks.view));

vi.mock("./globe/capabilities.ts", () => ({ detectCapabilities: () => mocks.capabilities }));
vi.mock("./globe/maplibreGlobe.ts", () => ({ createMaplibreGlobe: createGlobe }));

const healthy: Health = {
  status: "ok",
  version: "0.1.0",
  database: "ok",
  postgis_version: "3.7.0",
  worker: { alive: true, last_seen: "2026-11-30T10:00:00Z", seconds_ago: 4.2 },
};

function respondWith(body: Health, status = 200) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json(body, { status })),
  );
}

async function renderReady() {
  render(<App />);
  const latvia = screen.getByRole("button", { name: lv.globe.region.latvia });
  await waitFor(() => expect(latvia).toBeEnabled()); // the globe has loaded
}

function stubGeolocation(getCurrentPosition: Geolocation["getCurrentPosition"]) {
  Object.defineProperty(navigator, "geolocation", {
    configurable: true,
    value: { getCurrentPosition },
  });
}

beforeEach(async () => {
  await i18n.changeLanguage("lv");
  Object.assign(mocks.capabilities, { webgl2: true, lite: false, reducedMotion: false });
  respondWith(healthy);
});

afterEach(() => {
  Reflect.deleteProperty(navigator, "geolocation");
});

describe("globe page", () => {
  it("opens on Latvia, with the relief factor always visible", async () => {
    await renderReady();

    expect(screen.getByRole("button", { name: lv.globe.region.latvia })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByText("Reljefs ×50")).toBeInTheDocument();
    expect(createGlobe).toHaveBeenCalledWith(
      expect.any(HTMLElement),
      expect.objectContaining({
        region: "latvia",
        reliefExaggeration: 50,
        language: "lv",
        ui: expect.objectContaining({ zoomIn: lv.map.zoomIn }),
      }),
    );
  });

  it("moves to a chosen region", async () => {
    const user = userEvent.setup();
    await renderReady();

    await user.click(screen.getByRole("button", { name: lv.globe.region.baltics }));

    expect(mocks.view.showRegion).toHaveBeenCalledWith("baltics");
    expect(screen.getByRole("button", { name: lv.globe.region.baltics })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("changes the relief and keeps its label in step", async () => {
    await renderReady();

    fireEvent.change(screen.getByRole("slider", { name: lv.globe.reliefSlider }), {
      target: { value: "7" },
    });

    expect(screen.getByText("Reljefs ×7")).toBeInTheDocument();
    expect(mocks.view.setReliefExaggeration).toHaveBeenCalledWith(7);
  });

  it("switches to English, map labels included", async () => {
    const user = userEvent.setup();
    await renderReady();

    await user.click(screen.getByRole("button", { name: en.language.en }));

    expect(await screen.findByText("Relief ×50")).toBeInTheDocument();
    expect(mocks.view.setLanguage).toHaveBeenLastCalledWith(
      "en",
      expect.objectContaining({ zoomIn: en.map.zoomIn, title: en.globe.label }),
    );
  });

  it("lets the water animation be turned off", async () => {
    const user = userEvent.setup();
    await renderReady();
    const water = screen.getByRole("checkbox", { name: lv.globe.water });
    expect(water).toBeChecked();

    await user.click(water);

    expect(mocks.view.setWaterAnimation).toHaveBeenCalledWith(false);
  });

  it("starts without water animation on phones", async () => {
    mocks.capabilities.lite = true;
    await renderReady();

    expect(screen.getByRole("checkbox", { name: lv.globe.water })).not.toBeChecked();
    expect(createGlobe).toHaveBeenCalledWith(
      expect.any(HTMLElement),
      expect.objectContaining({ waterAnimation: false, lite: true }),
    );
  });

  it("asks for the location only when the button is pressed", async () => {
    const getCurrentPosition = vi.fn((success: PositionCallback) =>
      success({ coords: { longitude: 24.1, latitude: 56.95 } } as GeolocationPosition),
    );
    stubGeolocation(getCurrentPosition);
    const user = userEvent.setup();
    await renderReady();
    expect(getCurrentPosition).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: lv.globe.locate }));

    expect(mocks.view.showUserLocation).toHaveBeenCalledWith([24.1, 56.95], lv.globe.youAreHere);
    expect(await screen.findByText(lv.globe.located)).toBeInTheDocument();
  });

  it("explains a refused location request", async () => {
    stubGeolocation((_success, failure) =>
      failure?.({ code: 1, PERMISSION_DENIED: 1 } as GeolocationPositionError),
    );
    const user = userEvent.setup();
    await renderReady();

    await user.click(screen.getByRole("button", { name: lv.globe.locate }));

    expect(await screen.findByText(lv.globe.locateDenied)).toBeInTheDocument();
    expect(mocks.view.showUserLocation).not.toHaveBeenCalled();
  });

  it("shows a fallback instead of the globe without WebGL 2", () => {
    mocks.capabilities.webgl2 = false;
    render(<App />);

    expect(screen.getByRole("alert")).toHaveTextContent(lv.globe.unsupported);
    expect(createGlobe).not.toHaveBeenCalled();
  });
});

describe("system status", () => {
  it("is still available from the status bar", async () => {
    await renderReady();

    expect(screen.getByText(lv.health.title, { selector: "summary" })).toBeInTheDocument();
    expect(await screen.findByText("3.7.0")).toBeInTheDocument();
    expect(screen.getByText(lv.health.workerSeen.replace("{{seconds}}", "4"))).toBeInTheDocument();
  });

  it("shows the database as down when the API reports it", async () => {
    respondWith(
      {
        ...healthy,
        status: "unavailable",
        database: "unavailable",
        postgis_version: null,
        worker: { alive: false, last_seen: null, seconds_ago: null },
      },
      503,
    );
    await renderReady();

    expect(await screen.findByText(lv.health.workerNever)).toBeInTheDocument();
    expect(screen.getAllByText(lv.health.down)).toHaveLength(2); // database + worker
  });

  it("says so when the API can't be reached", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    );
    await renderReady();

    expect(await screen.findByText(lv.health.unreachable)).toBeInTheDocument();
  });
});
