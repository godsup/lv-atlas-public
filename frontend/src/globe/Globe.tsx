import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { GlobeOptions, GlobeView } from "./types.ts";

type Status = "loading" | "ready" | "failed";

interface GlobeProps {
  /** Read once, when the globe is created; later changes go through the GlobeView. */
  options: GlobeOptions;
  onReady: (view: GlobeView) => void;
}

export function Globe({ options, onReady }: GlobeProps) {
  const { t } = useTranslation();
  const containerRef = useRef<HTMLDivElement>(null);
  const initialOptions = useRef(options);
  const onReadyRef = useRef(onReady);
  const [status, setStatus] = useState<Status>("loading");

  useEffect(() => {
    onReadyRef.current = onReady;
  });

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return undefined;
    let cancelled = false;
    let view: GlobeView | undefined;
    // Each globe gets its own element. When an earlier instance is torn down late (React's
    // dev-mode double mount), its cleanup can't strip classes from the one that replaced it.
    const host = document.createElement("div");
    host.className = "globe-map";
    container.appendChild(host);

    // MapLibre is only downloaded once the page shell is on screen.
    import("./maplibreGlobe.ts")
      .then(({ createMaplibreGlobe }) => createMaplibreGlobe(host, initialOptions.current))
      .then(
        (created) => {
          if (cancelled) {
            created.destroy();
            return;
          }
          view = created;
          performance.mark("globe-ready");
          setStatus("ready");
          onReadyRef.current(created);
        },
        (error: unknown) => {
          console.error("The globe failed to load", error);
          if (!cancelled) setStatus("failed");
        },
      );

    return () => {
      cancelled = true;
      view?.destroy();
      host.remove();
    };
  }, []);

  return (
    <div className="globe" aria-busy={status === "loading"}>
      <div
        ref={containerRef}
        className="globe-canvas"
        role="region"
        aria-label={t("globe.label")}
      />
      {status === "loading" && <p className="globe-message">{t("globe.loading")}</p>}
      {status === "failed" && (
        <p className="globe-message" role="alert">
          {t("globe.failed")}
        </p>
      )}
    </div>
  );
}
