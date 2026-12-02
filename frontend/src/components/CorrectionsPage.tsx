import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { type CorrectionEntry, fetchCorrections } from "../api/stories.ts";
import { followLink, routePath } from "../router.ts";
import { formatDate, pick } from "../stories/localize.ts";
import { useLanguage } from "../useLanguage.ts";
import { usePageMeta } from "../usePageMeta.ts";

type State =
  { kind: "loading" } | { kind: "error" } | { kind: "ready"; entries: CorrectionEntry[] };

/** The public corrections page: every correction, newest first (SPEC §4). */
export function CorrectionsPage() {
  const { t } = useTranslation();
  const language = useLanguage();
  const [state, setState] = useState<State>({ kind: "loading" });
  usePageMeta(t("corrections.title"));
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    fetchCorrections(controller.signal).then(
      (entries) => setState({ kind: "ready", entries }),
      () => {
        if (!controller.signal.aborted) setState({ kind: "error" });
      },
    );
    return () => controller.abort();
  }, [attempt]);

  return (
    <main
      className="page corrections-page"
      id="main"
      tabIndex={-1}
      aria-busy={state.kind === "loading"}
    >
      <h2>{t("corrections.title")}</h2>
      <p className="muted">{t("corrections.intro")}</p>

      {state.kind === "loading" && <p className="muted">{t("corrections.loading")}</p>}
      {state.kind === "error" && (
        <p role="alert">
          {t("corrections.failed")}{" "}
          <button
            type="button"
            onClick={() => {
              setState({ kind: "loading" });
              setAttempt((n) => n + 1);
            }}
          >
            {t("stories.retry")}
          </button>
        </p>
      )}
      {state.kind === "ready" && state.entries.length === 0 && <p>{t("corrections.none")}</p>}
      {state.kind === "ready" && state.entries.length > 0 && (
        <table className="corrections-table">
          <thead>
            <tr>
              <th scope="col">{t("corrections.date")}</th>
              <th scope="col">{t("corrections.story")}</th>
              <th scope="col">{t("corrections.wrongColumn")}</th>
              <th scope="col">{t("corrections.changedColumn")}</th>
            </tr>
          </thead>
          <tbody>
            {state.entries.map((entry, index) => (
              <tr key={`${entry.story_slug}-${index}`}>
                <td>
                  <time dateTime={entry.corrected_at}>
                    {formatDate(entry.corrected_at, language, true)}
                  </time>
                </td>
                <td>
                  <a
                    href={routePath({ page: "map", story: entry.story_slug })}
                    onClick={followLink}
                  >
                    {pick(entry.story_headline, language)}
                  </a>
                </td>
                <td>{pick(entry.what_was_wrong, language)}</td>
                <td>{pick(entry.what_changed, language)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </main>
  );
}
