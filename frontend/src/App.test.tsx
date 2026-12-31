import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App.tsx";
import type { Health } from "./api/health.ts";
import type { Bounds } from "./globe/types.ts";
import i18n from "./i18n.ts";
import en from "./locales/en.json";
import lv from "./locales/lv.json";
import {
  weatherSnapshot,
  aircraftLayer,
  corrections,
  healthy,
  rigaDetail,
  rigaStory,
  tallinnDetail,
  tallinnStory,
} from "./test/fixtures.ts";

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
    setStories: vi.fn(),
    setWeather: vi.fn(),
    setWeatherLayers: vi.fn(),
    setSelectedStory: vi.fn(),
    focusStory: vi.fn(),
    onStoryClick: vi.fn(),
    setMilitary: vi.fn(),
    setSelectedMilitary: vi.fn(),
    onMilitaryClick: vi.fn(),
    destroy: vi.fn(),
  },
}));
const createGlobe = vi.hoisted(() => vi.fn(async () => mocks.view));

vi.mock("./globe/capabilities.ts", () => ({ detectCapabilities: () => mocks.capabilities }));
vi.mock("./globe/maplibreGlobe.ts", () => ({ createMaplibreGlobe: createGlobe }));

/** Latvia and around: Riga is in view, Tallinn isn't. */
const LATVIA_VIEW: Bounds = [
  [20.9, 55.6],
  [28.3, 58.1],
];

/** A stand-in API: health as given, plus the story fixtures. */
function respondWith(health: Health, healthStatus = 200) {
  const details = { [rigaStory.slug]: rigaDetail, [tallinnStory.slug]: tallinnDetail };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const path = new URL(String(input), "http://localhost").pathname;
      if (path === "/api/health") return Response.json(health, { status: healthStatus });
      if (path === "/api/stories") return Response.json([rigaStory, tallinnStory]);
      if (path === "/api/corrections") return Response.json(corrections);
      if (path === "/api/weather") return Response.json(weatherSnapshot);
      if (path === "/api/military/aircraft") return Response.json(aircraftLayer);
      const slug = /^\/api\/stories\/(.+)$/.exec(path)?.[1];
      const detail = slug ? details[decodeURIComponent(slug)] : undefined;
      return detail
        ? Response.json(detail)
        : Response.json({ detail: "not found" }, { status: 404 });
    }),
  );
}

/** What the app registered with the globe, to play the map's side in tests. */
function globeListener<T>(method: "onViewChange" | "onStoryClick"): (value: T) => void {
  const calls = mocks.view[method].mock.calls as unknown[][];
  const listener = calls.at(-1)?.[0] as ((value: T) => void) | undefined;
  if (!listener) throw new Error(`the app never called ${method}`);
  return (value) => act(() => listener(value));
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
  window.history.pushState(null, "", "/");
  Object.assign(mocks.capabilities, { webgl2: true, lite: false, reducedMotion: false });
  mocks.view.getVisibleBounds.mockReturnValue(LATVIA_VIEW);
  mocks.view.onViewChange.mockReturnValue(() => {});
  mocks.view.onStoryClick.mockReturnValue(() => {});
  mocks.view.onMilitaryClick.mockReturnValue(() => {});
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

describe("stories on the map", () => {
  it("pins every story and lists the ones in view", async () => {
    await renderReady();

    expect(await screen.findByText("Rīgas ziņa")).toBeInTheDocument();
    expect(screen.queryByText("Tallinas ziņa")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Ziņas kartes skatā: 1 no 2" })).toBeInTheDocument();
    expect(mocks.view.setStories).toHaveBeenLastCalledWith([
      { id: rigaStory.slug, position: rigaStory.pin, area: null },
      { id: tallinnStory.slug, position: tallinnStory.pin, area: null },
    ]);
    expect(screen.getByText(lv.story.sample)).toBeInTheDocument();
    expect(screen.getByText(lv.story.correctedTag)).toBeInTheDocument();
  });

  it("updates the list when the map moves", async () => {
    await renderReady();
    await screen.findByText("Rīgas ziņa");

    globeListener<Bounds>("onViewChange")([
      [22, 58.5],
      [27, 60],
    ]);

    expect(screen.getByText("Tallinas ziņa")).toBeInTheDocument();
    expect(screen.queryByText("Rīgas ziņa")).not.toBeInTheDocument();
  });

  it("opens a story from the list, with the full picture of its sources", async () => {
    const user = userEvent.setup();
    await renderReady();

    await user.click(await screen.findByRole("link", { name: /Rīgas ziņa/ }));

    expect(window.location.pathname).toBe("/story/riga-story");
    const story = await screen.findByRole("article");
    expect(await within(story).findByRole("heading", { name: "Rīgas ziņa" })).toBeInTheDocument();
    expect(mocks.view.setSelectedStory).toHaveBeenLastCalledWith("riga-story");
    expect(mocks.view.focusStory).toHaveBeenLastCalledWith("riga-story");

    // A made-up sample says so, and doesn't claim the newsroom's label.
    expect(within(story).getByText(lv.story.sampleNote)).toBeInTheDocument();
    expect(within(story).queryByText(lv.story.aiLabel)).not.toBeInTheDocument();

    // Confirmed and claimed sentences look different.
    expect(within(story).getByText("Dome nolēma.", { selector: ".sentence" })).toHaveClass(
      "claim-confirmed",
    );
    expect(within(story).getByText("Vecāki iebilst.", { selector: ".sentence" })).toHaveClass(
      "claim-claimed",
    );

    // Quotes stay verbatim; coverage and sources are linked.
    expect(within(story).getByText("„Mēs to izdarīsim.”")).toBeInTheDocument();
    expect(within(story).getByText(/Budžeta skatpunkts\./)).toBeInTheDocument();
    expect(within(story).getByRole("link", { name: "Domes lēmums" })).toHaveAttribute(
      "href",
      "https://dome.example.org/lemums",
    );
    expect(within(story).getByRole("link", { name: lv.story.seeCorrections })).toHaveAttribute(
      "href",
      "/corrections",
    );
  });

  it("never turns a non-web address into a link", async () => {
    window.history.pushState(null, "", "/story/riga-story");
    await renderReady();
    const story = await screen.findByRole("article");
    await within(story).findByRole("heading", { name: "Rīgas ziņa" });

    expect(within(story).getByText("Paziņojums").closest("a")).toBeNull();
    for (const link of within(story).getAllByRole("link")) {
      expect(link.getAttribute("href")).not.toMatch(/^javascript:/i);
    }
  });

  it("opens a story when its pin is clicked, and goes back to the list", async () => {
    const user = userEvent.setup();
    await renderReady();
    await screen.findByText("Rīgas ziņa");

    globeListener<string>("onStoryClick")("tallinn-story");

    const story = await screen.findByRole("article");
    expect(
      await within(story).findByRole("heading", { name: "Tallinas ziņa" }),
    ).toBeInTheDocument();
    expect(within(story).getByText(lv.story.aiLabel)).toBeInTheDocument();

    await user.click(within(story).getByRole("link", { name: lv.story.back }));
    expect(window.location.pathname).toBe("/");
    expect(mocks.view.setSelectedStory).toHaveBeenLastCalledWith(null);
  });

  it("shows quote translations only when the UI is in another language", async () => {
    window.history.pushState(null, "", "/story/riga-story");
    await renderReady();
    await screen.findByText("„Mēs to izdarīsim.”");
    expect(screen.queryByText(/We will do it/)).not.toBeInTheDocument();

    await act(() => i18n.changeLanguage("en"));

    expect(await screen.findByText(`${en.story.translation} We will do it.`)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Riga story" })).toBeInTheDocument();
  });

  it("says when a story doesn't exist", async () => {
    window.history.pushState(null, "", "/story/nav-tada");
    await renderReady();

    expect(await screen.findByText(lv.story.missing)).toBeInTheDocument();
  });
});

describe("corrections page", () => {
  it("lists every correction with its story", async () => {
    const user = userEvent.setup();
    await renderReady();

    await user.click(screen.getByRole("link", { name: lv.nav.corrections }));

    expect(window.location.pathname).toBe("/corrections");
    expect(screen.getByRole("heading", { name: lv.corrections.title })).toBeInTheDocument();
    const row = (await screen.findByText("Nepareizs datums.")).closest("tr");
    if (!row) throw new Error("no table row");
    expect(within(row).getByText("Datums izlabots.")).toBeInTheDocument();
    expect(within(row).getByRole("link", { name: "Rīgas ziņa" })).toHaveAttribute(
      "href",
      "/story/riga-story",
    );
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

describe("weather layers", () => {
  beforeEach(() => respondWith(healthy));

  it("loads the weather only when a layer is first switched on, and credits the source", async () => {
    await renderReady();
    const fetchMock = vi.mocked(fetch);
    const weatherCalls = () =>
      fetchMock.mock.calls.filter(([input]) => String(input).includes("/api/weather")).length;
    expect(weatherCalls()).toBe(0);

    await userEvent.click(screen.getByRole("checkbox", { name: lv.weather.wind }));
    expect(await screen.findByRole("link", { name: lv.weather.attribution })).toHaveAttribute(
      "href",
      "https://open-meteo.com/",
    );
    expect(mocks.view.setWeather).toHaveBeenCalledWith(weatherSnapshot);
    expect(mocks.view.setWeatherLayers).toHaveBeenLastCalledWith({
      wind: true,
      waves: false,
      storms: false,
    });

    await userEvent.click(screen.getByRole("checkbox", { name: lv.weather.storms }));
    expect(screen.getByText(lv.weather.noStorms, { exact: false })).toBeVisible();
    expect(weatherCalls()).toBe(1); // cached in the page, not fetched again
  });
});

describe("military planes and ships", () => {
  const planes = () => screen.getByRole("checkbox", { name: lv.military.aircraft });

  it("fetches planes only once switched on, lists those in view, and credits the source", async () => {
    await renderReady();
    const asked = () =>
      vi.mocked(fetch).mock.calls.filter(([url]) => String(url).includes("/api/military")).length;
    expect(asked()).toBe(0);

    await userEvent.click(planes());

    expect(await screen.findByRole("button", { name: /LAF1/ })).toHaveAccessibleName(
      "LAF1 C-17 Globemaster III, Latvija",
    );
    expect(screen.queryByRole("button", { name: /FAR1/ })).not.toBeInTheDocument();
    expect(screen.getByText(/Kartes skatā: 1 no 2/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "adsb.lol" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "ODbL 1.0" })).toBeInTheDocument();
    expect(mocks.view.setMilitary).toHaveBeenLastCalledWith("aircraft", aircraftLayer.contacts);

    await userEvent.click(planes());
    expect(mocks.view.setMilitary).toHaveBeenLastCalledWith("aircraft", []);
    expect(screen.queryByRole("button", { name: /LAF1/ })).not.toBeInTheDocument();
  });

  it("opens the details of a plane clicked on the map", async () => {
    await renderReady();
    await userEvent.click(planes());
    const row = await screen.findByRole("button", { name: /LAF1/ });
    expect(row).toHaveAttribute("aria-expanded", "false");

    const click = mocks.view.onMilitaryClick.mock.calls.at(-1)?.[0] as (
      kind: string,
      id: string,
    ) => void;
    act(() => click("aircraft", "502c01"));

    expect(row).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("741 km/h")).toBeInTheDocument();
    expect(mocks.view.setSelectedMilitary).toHaveBeenLastCalledWith("502c01");
  });

  it("says so when there is no ship data yet", async () => {
    await renderReady();
    await userEvent.click(screen.getByRole("checkbox", { name: lv.military.ships }));
    expect(await screen.findByText(lv.military.missing)).toBeInTheDocument();
  });
});

describe("page titles and keyboard access", () => {
  beforeEach(() => respondWith(healthy));

  it("names each page in the tab title and describes the open story", async () => {
    window.history.pushState(null, "", "/story/riga-story");
    await renderReady();
    await screen.findByRole("heading", { name: rigaDetail.headline.lv });
    expect(document.title).toBe(`${rigaDetail.headline.lv} · ${lv.app.name}`);
    expect(document.querySelector('meta[name="description"]')).toHaveAttribute(
      "content",
      "Dome nolēma. Vecāki iebilst.",
    );
  });

  it("offers a skip link to the main content", async () => {
    await renderReady();
    const skip = screen.getByRole("link", { name: lv.nav.skip });
    expect(skip).toHaveAttribute("href", "#main");
    expect(document.getElementById("main")).not.toBeNull();
  });
});
