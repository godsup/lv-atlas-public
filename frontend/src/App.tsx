import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { GlobeControls, type LocateState } from "./components/GlobeControls.tsx";
import { HealthStatus } from "./components/HealthStatus.tsx";
import { LanguageSwitcher } from "./components/LanguageSwitcher.tsx";
import { overlayInsets } from "./globe/camera.ts";
import { detectCapabilities } from "./globe/capabilities.ts";
import { Globe } from "./globe/Globe.tsx";
import { LocationError, requestLocation } from "./globe/geolocation.ts";
import { DEFAULT_REGION } from "./globe/regions.ts";
import { clampRelief, RELIEF } from "./globe/relief.ts";
import type { GlobeOptions, GlobeView, MapUiStrings, RegionId } from "./globe/types.ts";
import { DEFAULT_LANGUAGE, isLanguage } from "./i18n.ts";

type Translate = ReturnType<typeof useTranslation>["t"];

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
  const { t, i18n } = useTranslation();
  const language = isLanguage(i18n.resolvedLanguage) ? i18n.resolvedLanguage : DEFAULT_LANGUAGE;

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

  useEffect(() => {
    document.title = t("app.name");
  }, [t]);

  // `t` changes identity with the language, so this runs on every switch.
  useEffect(() => {
    view?.setLanguage(language, mapUiStrings(t));
  }, [view, language, t]);

  // Keep the camera clear of the controls panel, and re-frame the starting region once the
  // panel's real size is known (the globe's first frame couldn't account for it).
  const stageRef = useRef<HTMLElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const regionRef = useRef(region);
  useEffect(() => {
    regionRef.current = region;
  }, [region]);
  useEffect(() => {
    const stage = stageRef.current;
    const panel = panelRef.current;
    if (!view || !stage || !panel) return undefined;
    let framed = false;
    const update = () => {
      // Measure against the map itself: on phones the panel sits below it and covers nothing.
      const map = stage.querySelector(".globe") ?? stage;
      view.setOverlayInsets(
        overlayInsets(map.getBoundingClientRect(), panel.getBoundingClientRect()),
      );
      if (!framed) {
        framed = true;
        view.showRegion(regionRef.current, { animate: false });
      }
    };
    update();
    if (typeof ResizeObserver === "undefined") return undefined;
    const observer = new ResizeObserver(update);
    observer.observe(stage);
    observer.observe(panel);
    return () => observer.disconnect();
  }, [view]);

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

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <h1>{t("app.name")}</h1>
          <p className="tagline">{t("app.tagline")}</p>
        </div>
        <LanguageSwitcher />
      </header>

      <main className="stage" ref={stageRef}>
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
            locate={locate}
            onLocate={locateMe}
          />
        </div>
        <p className="relief-badge" title={t("globe.reliefNote")}>
          {t("globe.relief", { factor: relief })}
        </p>
      </main>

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
