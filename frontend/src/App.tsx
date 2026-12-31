import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { fetchStories } from "./api/stories.ts";
import { CorrectionsPage } from "./components/CorrectionsPage.tsx";
import { fetchWeather, NoWeatherError } from "./api/weather.ts";
import { GlobeControls, type LocateState, type WeatherState } from "./components/GlobeControls.tsx";
import { HealthStatus } from "./components/HealthStatus.tsx";
import { LanguageSwitcher } from "./components/LanguageSwitcher.tsx";
import { type StoriesState, StoryList } from "./components/StoryList.tsx";
import { MilitaryControls } from "./components/MilitaryControls.tsx";
import { SatirePage } from "./components/SatirePage.tsx";
import { StoryPanel } from "./components/StoryPanel.tsx";
import { combineInsets, overlayInsets } from "./globe/camera.ts";
import { detectCapabilities } from "./globe/capabilities.ts";
import { Globe } from "./globe/Globe.tsx";
import { LocationError, requestLocation } from "./globe/geolocation.ts";
import { DEFAULT_REGION } from "./globe/regions.ts";
import { clampRelief, RELIEF } from "./globe/relief.ts";
import type { Bounds, GlobeOptions, GlobeView, MapUiStrings, RegionId } from "./globe/types.ts";
import { followLink, navigate, parseRoute, routePath, usePathname } from "./router.ts";
import { NO_WEATHER_LAYERS, type WeatherLayers } from "./globe/weather.ts";
import { storiesInView } from "./stories/inView.ts";
import { usePageMeta } from "./usePageMeta.ts";
import { useLanguage } from "./useLanguage.ts";

type Translate = ReturnType<typeof useTranslation>["t"];

// The admin area is only for the editor: its code loads when /admin is opened.
const AdminApp = lazy(() => import("./admin/AdminApp.tsx"));

/** Matches the stylesheet's phone breakpoint, where the panels stack below the map. */
const PHONE_LAYOUT = "(max-width: 640px)";

/** Labels for the map's own controls, from the locale files. */
function mapUiStrings(t: Translate): MapUiStrings {
  return {
    title: t("globe.label"),
    zoomIn: t("map.zoomIn"),
    zoomOut: t("map.zoomOut"),
    resetBearing: t("map.resetBearing"),
    toggleAttribution: t("map.toggleAttribution"),
  };
}

export function App() {
  const { t } = useTranslation();
  const route = parseRoute(usePathname());

  return (
    <div className="app">
      <a className="skip-link" href="#main">
        {t("nav.skip")}
      </a>
      <header className="topbar">
        <div className="brand">
          <h1>
            <a href="/" onClick={followLink}>
              {t("app.name")}
            </a>
          </h1>
          <p className="tagline">{t("app.tagline")}</p>
        </div>
        <nav className="site-nav" aria-label={t("nav.label")}>
          <a
            href={routePath({ page: "map", story: null })}
            onClick={followLink}
            aria-current={route.page === "map" ? "page" : undefined}
          >
            {t("nav.map")}
          </a>
          <a
            href={routePath({ page: "corrections" })}
            onClick={followLink}
            aria-current={route.page === "corrections" ? "page" : undefined}
          >
            {t("nav.corrections")}
          </a>
          <a
            href={routePath({ page: "satire" })}
            onClick={followLink}
            aria-current={route.page === "satire" ? "page" : undefined}
          >
            {t("nav.satire")}
          </a>
        </nav>
        <LanguageSwitcher />
      </header>

      {route.page === "corrections" && <CorrectionsPage />}
      {route.page === "satire" && <SatirePage />}
      {route.page === "map" && <MapPage selectedStory={route.story} />}
      {route.page === "admin" && (
        <Suspense fallback={<p className="muted">{t("admin.loading")}</p>}>
          <AdminApp view={route.view} id={route.id} />
        </Suspense>
      )}

      <footer className="statusbar">
        <span>{t("app.status")}</span>
        <details className="system-status">
          <summary>{t("health.title")}</summary>
          <HealthStatus />
        </details>
      </footer>
    </div>
  );
}

/** The front page: the globe, its controls, and the news panel beside it. */
function MapPage({ selectedStory }: { selectedStory: string | null }) {
  const { t } = useTranslation();
  const language = useLanguage();
  // The open story sets its own title (StoryPanel); without one, the site's.
  usePageMeta(null, undefined, selectedStory === null);

  const [capabilities] = useState(detectCapabilities);
  const [view, setView] = useState<GlobeView | null>(null);
  const [region, setRegion] = useState<RegionId>(DEFAULT_REGION);
  const [relief, setRelief] = useState<number>(RELIEF.default);
  const [water, setWater] = useState(!capabilities.lite && !capabilities.reducedMotion);
  const [locate, setLocate] = useState<LocateState>({ kind: "idle" });
  const [initialOptions] = useState<GlobeOptions>(() => ({
    language,
    ui: mapUiStrings(t),
    region,
    reliefExaggeration: relief,
    waterAnimation: water,
    lite: capabilities.lite,
    reducedMotion: capabilities.reducedMotion,
  }));

  // `t` changes identity with the language, so this runs on every switch.
  useEffect(() => {
    view?.setLanguage(language, mapUiStrings(t));
  }, [view, language, t]);

  // Stories: loaded once, pinned on the globe, listed by what's in view.
  const [stories, setStories] = useState<StoriesState>({ kind: "loading" });
  const [storiesAttempt, setStoriesAttempt] = useState(0);
  const [bounds, setBounds] = useState<Bounds | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    fetchStories(controller.signal).then(
      (list) => setStories({ kind: "ready", stories: list }),
      () => {
        if (!controller.signal.aborted) setStories({ kind: "error" });
      },
    );
    return () => controller.abort();
  }, [storiesAttempt]);
  const allStories = useMemo(() => (stories.kind === "ready" ? stories.stories : []), [stories]);
  // Until the map first moves, its starting view stands in for the reported bounds.
  const viewBounds = bounds ?? view?.getVisibleBounds() ?? null;
  const inView = useMemo(() => storiesInView(allStories, viewBounds), [allStories, viewBounds]);

  useEffect(() => {
    if (!view) return undefined;
    const stopView = view.onViewChange(setBounds);
    const stopClicks = view.onStoryClick((slug) =>
      navigate(routePath({ page: "map", story: slug })),
    );
    return () => {
      stopView();
      stopClicks();
    };
  }, [view]);
  useEffect(() => {
    view?.setStories(allStories.map((s) => ({ id: s.slug, position: s.pin, area: s.area })));
  }, [view, allStories]);

  const stageRef = useRef<HTMLElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const newsRef = useRef<HTMLElement>(null);

  // A newly opened story starts at its top. On phones the panel sits below the map, so scroll
  // the page down to it as well.
  useEffect(() => {
    const panel = newsRef.current;
    if (!panel) return;
    panel.scrollTo?.({ top: 0 });
    if (selectedStory && window.matchMedia?.(PHONE_LAYOUT).matches) {
      panel.scrollIntoView?.({ block: "start" });
    }
  }, [selectedStory]);

  // Keep the camera clear of the panels, and re-frame the starting region once their real size
  // is known (the globe's first frame couldn't account for them).
  const regionRef = useRef(region);
  const selectedRef = useRef(selectedStory);
  useEffect(() => {
    regionRef.current = region;
    selectedRef.current = selectedStory;
  }, [region, selectedStory]);
  useEffect(() => {
    const stage = stageRef.current;
    const panels = [panelRef.current, newsRef.current].filter((p) => p !== null);
    if (!view || !stage) return undefined;
    let framed = false;
    const update = () => {
      // Measure against the map itself: on phones the panels sit below it and cover nothing.
      const map = (stage.querySelector(".globe") ?? stage).getBoundingClientRect();
      view.setOverlayInsets(
        combineInsets(...panels.map((p) => overlayInsets(map, p.getBoundingClientRect()))),
      );
      // An address that opens a story frames that story instead (the effect below).
      if (!framed) {
        framed = true;
        if (!selectedRef.current) view.showRegion(regionRef.current, { animate: false });
      }
    };
    update();
    if (typeof ResizeObserver === "undefined") return undefined;
    const observer = new ResizeObserver(update);
    observer.observe(stage);
    for (const panel of panels) observer.observe(panel);
    return () => observer.disconnect();
  }, [view]);

  // The open story: highlighted, and its pin brought into sight if it isn't (opened from the
  // list, or from an address, when it may be off screen or inside a cluster).
  useEffect(() => {
    if (!view) return;
    view.setSelectedStory(selectedStory);
    if (selectedStory && allStories.some((s) => s.slug === selectedStory)) {
      view.focusStory(selectedStory);
    }
  }, [view, selectedStory, allStories]);

  const chooseRegion = (next: RegionId) => {
    setRegion(next);
    view?.showRegion(next);
  };
  const changeRelief = (factor: number) => {
    const value = clampRelief(factor);
    setRelief(value);
    view?.setReliefExaggeration(value);
  };
  const toggleWater = (enabled: boolean) => {
    setWater(enabled);
    view?.setWaterAnimation(enabled);
  };

  // Weather: fetched from our own cache the first time a layer is switched on, never sooner.
  const [weatherLayers, setWeatherLayers] = useState<WeatherLayers>(NO_WEATHER_LAYERS);
  const [weather, setWeather] = useState<WeatherState>({ kind: "idle" });
  const toggleWeather = (layer: keyof WeatherLayers, enabled: boolean) => {
    const next = { ...weatherLayers, [layer]: enabled };
    setWeatherLayers(next);
    view?.setWeatherLayers(next);
    if (!enabled || (weather.kind !== "idle" && weather.kind !== "error")) return;
    setWeather({ kind: "loading" });
    fetchWeather().then(
      (data) => {
        setWeather({ kind: "ready", weather: data });
        view?.setWeather(data);
      },
      (error: unknown) =>
        setWeather({ kind: error instanceof NoWeatherError ? "missing" : "error" }),
    );
  };
  const locateMe = () => {
    setLocate({ kind: "locating" });
    requestLocation().then(
      (position) => {
        view?.showUserLocation(position, t("globe.youAreHere"));
        setLocate({ kind: "found" });
      },
      (error: unknown) =>
        setLocate({
          kind: "failed",
          reason: error instanceof LocationError ? error.reason : "unavailable",
        }),
    );
  };
  const retryStories = useCallback(() => {
    setStories({ kind: "loading" });
    setStoriesAttempt((n) => n + 1);
  }, []);

  return (
    <main className="stage" id="main" tabIndex={-1} ref={stageRef}>
      {capabilities.webgl2 ? (
        <Globe options={initialOptions} onReady={setView} />
      ) : (
        <p className="globe-message" role="alert">
          {t("globe.unsupported")}
        </p>
      )}
      <div className="controls-overlay" ref={panelRef}>
        <GlobeControls
          disabled={view === null}
          region={region}
          onRegion={chooseRegion}
          relief={relief}
          onRelief={changeRelief}
          water={water}
          onWater={toggleWater}
          weatherLayers={weatherLayers}
          onWeather={toggleWeather}
          weather={weather}
          locate={locate}
          onLocate={locateMe}
        >
          <MilitaryControls view={view} bounds={viewBounds} />
        </GlobeControls>
      </div>
      <aside className="news-panel" ref={newsRef} aria-label={t("stories.panel")}>
        {selectedStory ? (
          <StoryPanel key={selectedStory} slug={selectedStory} />
        ) : (
          <StoryList state={stories} inView={inView} onRetry={retryStories} />
        )}
      </aside>
      <p className="relief-badge" title={t("globe.reliefNote")}>
        {t("globe.relief", { factor: relief })}
      </p>
    </main>
  );
}
