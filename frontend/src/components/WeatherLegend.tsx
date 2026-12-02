import { useTranslation } from "react-i18next";
import { WAVE_STOPS, type WeatherLayers, windColor } from "../globe/weather.ts";
import { formatDate } from "../stories/localize.ts";
import { useLanguage } from "../useLanguage.ts";
import { ExternalLink } from "./SourceLink.tsx";
import type { WeatherState } from "./GlobeControls.tsx";

const WIND_BANDS = [2, 6, 11, 15.5, 20];
const WIND_LABELS = ["< 3", "3–8", "8–14", "14–17", "17+"];

/** Colour keys for the shown layers, the data's time, and the credit Open-Meteo requires. */
export function WeatherLegend({ layers, state }: { layers: WeatherLayers; state: WeatherState }) {
  const { t } = useTranslation();
  const language = useLanguage();

  if (state.kind === "loading") return <p className="hint">{t("weather.loading")}</p>;
  if (state.kind === "missing") return <p className="hint">{t("weather.missing")}</p>;
  if (state.kind === "error") return <p className="hint">{t("weather.failed")}</p>;
  if (state.kind !== "ready") return null;
  const { weather } = state;

  return (
    <div className="weather-legend">
      {layers.wind && (
        <p>
          <span className="legend-title">{t("weather.windUnit")}</span>
          {WIND_BANDS.map((speed, index) => (
            <span key={speed} className="legend-key">
              <span className="swatch" style={{ background: windColor(speed) }} />
              {WIND_LABELS[index]}
            </span>
          ))}
        </p>
      )}
      {layers.waves && (
        <p>
          <span className="legend-title">{t("weather.waveUnit")}</span>
          {WAVE_STOPS.map(([height, colour]) => (
            <span key={height} className="legend-key">
              <span className="swatch" style={{ background: colour }} />
              {height}
            </span>
          ))}
        </p>
      )}
      {layers.storms && (
        <p>
          <span className="swatch swatch-storm" /> {t("weather.stormMeaning")}{" "}
          {weather.storms.length === 0 && t("weather.noStorms")}
        </p>
      )}
      <p className="hint">
        {t("weather.validAt", { time: formatDate(weather.valid_at, language, true) })}
        {weather.stale && <> {t("weather.stale")}</>}
      </p>
      <p className="hint">
        <ExternalLink href={weather.attribution_url}>{t("weather.attribution")}</ExternalLink>{" "}
        {t("weather.coverage")}
      </p>
    </div>
  );
}
