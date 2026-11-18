import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { fetchHealth, type Health } from "../api/health.ts";

type State = { kind: "loading" } | { kind: "ready"; health: Health } | { kind: "error" };

const REFRESH_MS = 15_000;

function StatusBadge({ ok }: { ok: boolean }) {
  const { t } = useTranslation();
  return (
    <span className={ok ? "badge badge-ok" : "badge badge-down"}>
      {ok ? t("health.ok") : t("health.down")}
    </span>
  );
}

export function HealthStatus() {
  const { t } = useTranslation();
  const [state, setState] = useState<State>({ kind: "loading" });
  // Bumped by "Check again": re-runs the effect, which fetches at once and restarts the timer.
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => {
      fetchHealth(controller.signal).then(
        (health) => setState({ kind: "ready", health }),
        () => {
          if (!controller.signal.aborted) setState({ kind: "error" });
        },
      );
    };
    refresh();
    const timer = window.setInterval(refresh, REFRESH_MS);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [refreshKey]);

  return (
    <section className="health" aria-labelledby="health-title" aria-busy={state.kind === "loading"}>
      <h2 id="health-title">{t("health.title")}</h2>

      {state.kind === "loading" && <p>{t("health.checking")}</p>}

      {state.kind === "error" && <p role="alert">{t("health.unreachable")}</p>}

      {state.kind === "ready" && (
        <dl>
          <dt>{t("health.api")}</dt>
          <dd>
            <StatusBadge ok />
          </dd>
          <dt>{t("health.database")}</dt>
          <dd>
            <StatusBadge ok={state.health.database === "ok"} />
          </dd>
          <dt>{t("health.postgis")}</dt>
          <dd>{state.health.postgis_version ?? "—"}</dd>
          <dt>{t("health.worker")}</dt>
          <dd>
            <StatusBadge ok={state.health.worker.alive} />
            <span className="worker-detail">
              {state.health.worker.seconds_ago === null
                ? t("health.workerNever")
                : t("health.workerSeen", { seconds: Math.round(state.health.worker.seconds_ago) })}
            </span>
          </dd>
        </dl>
      )}

      <button
        type="button"
        onClick={() => {
          setState({ kind: "loading" });
          setRefreshKey((key) => key + 1);
        }}
      >
        {t("health.refresh")}
      </button>
    </section>
  );
}
