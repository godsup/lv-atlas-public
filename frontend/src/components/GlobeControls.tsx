import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { Weather } from "../api/weather.ts";
import type { WeatherLayers } from "../globe/weather.ts";
import { WeatherLegend } from "./WeatherLegend.tsx";
import type { LocationFailure } from "../globe/geolocation.ts";
import { REGION_ORDER } from "../globe/regions.ts";
import { RELIEF } from "../globe/relief.ts";
import type { RegionId } from "../globe/types.ts";

export type WeatherState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "missing" }
  | { kind: "error" }
  | { kind: "ready"; weather: Weather };

export type LocateState =
  | { kind: "idle" }
  | { kind: "locating" }
  | { kind: "found" }
  | { kind: "failed"; reason: LocationFailure };

interface GlobeControlsProps {
  disabled: boolean;
  region: RegionId;
  onRegion: (region: RegionId) => void;
  relief: number;
  onRelief: (factor: number) => void;
  water: boolean;
  onWater: (enabled: boolean) => void;
  locate: LocateState;
  onLocate: () => void;
  weatherLayers: WeatherLayers;
  onWeather: (layer: keyof WeatherLayers, enabled: boolean) => void;
  weather: WeatherState;
  /** More layer switches, under the weather's. */
  children?: ReactNode;
}

export function GlobeControls(props: GlobeControlsProps) {
  const { t } = useTranslation();
  const { disabled, region, relief, water, locate } = props;

  const locateMessage = {
    idle: "",
    locating: "",
    found: t("globe.located"),
    failed:
      locate.kind === "failed"
        ? {
            denied: t("globe.locateDenied"),
            unavailable: t("globe.locateUnavailable"),
            unsupported: t("globe.locateUnsupported"),
          }[locate.reason]
        : "",
  }[locate.kind];

  return (
    <section className="globe-controls" aria-label={t("globe.controls")}>
      <div className="region-picker" role="group" aria-label={t("globe.regions")}>
        {REGION_ORDER.map((id) => (
          <button
            key={id}
            type="button"
            aria-pressed={region === id}
            disabled={disabled}
            onClick={() => props.onRegion(id)}
          >
            {t(`globe.region.${id}`)}
          </button>
        ))}
      </div>

      <label className="relief-control">
        <span>{t("globe.reliefSlider")}</span>
        <input
          type="range"
          min={RELIEF.min}
          max={RELIEF.max}
          step={RELIEF.step}
          value={relief}
          disabled={disabled}
          aria-valuetext={t("globe.relief", { factor: relief })}
          onChange={(event) => props.onRelief(Number(event.target.value))}
        />
      </label>

      <label className="toggle">
        <input
          type="checkbox"
          checked={water}
          disabled={disabled}
          onChange={(event) => props.onWater(event.target.checked)}
        />
        <span>{t("globe.water")}</span>
      </label>

      <fieldset className="weather-layers">
        <legend>{t("weather.title")}</legend>
        {(["wind", "waves", "storms"] as const).map((layer) => (
          <label key={layer} className="toggle">
            <input
              type="checkbox"
              checked={props.weatherLayers[layer]}
              disabled={disabled}
              onChange={(event) => props.onWeather(layer, event.target.checked)}
            />
            <span>{t(`weather.${layer}`)}</span>
          </label>
        ))}
        {Object.values(props.weatherLayers).some(Boolean) && (
          <WeatherLegend layers={props.weatherLayers} state={props.weather} />
        )}
      </fieldset>

      {props.children}

      <div className="locate">
        <button
          type="button"
          disabled={disabled || locate.kind === "locating"}
          onClick={props.onLocate}
        >
          {locate.kind === "locating" ? t("globe.locating") : t("globe.locate")}
        </button>
        <p className="hint">{t("globe.locatePrivacy")}</p>
        <p className="locate-status" role="status">
          {locateMessage}
        </p>
      </div>
    </section>
  );
}
