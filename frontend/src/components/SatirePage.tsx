import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { type Caricature, fetchCaricatures } from "../api/satire.ts";
import { usePageMeta } from "../usePageMeta.ts";
import { CaricatureCard } from "./CaricatureCard.tsx";

type State = { kind: "loading" } | { kind: "error" } | { kind: "ready"; list: Caricature[] };

/** "Satīra": the weekly caricatures, kept visibly apart from the news. */
export function SatirePage() {
  const { t } = useTranslation();
  const [state, setState] = useState<State>({ kind: "loading" });
  usePageMeta(t("satire.title"), t("satire.intro"));

  useEffect(() => {
    const controller = new AbortController();
    fetchCaricatures(controller.signal).then(
      (list) => setState({ kind: "ready", list }),
      () => {
        if (!controller.signal.aborted) setState({ kind: "error" });
      },
    );
    return () => controller.abort();
  }, []);

  return (
    <main className="page satire-page" id="main" tabIndex={-1}>
      <h2>{t("satire.title")}</h2>
      <p className="satire-intro">{t("satire.intro")}</p>
      {state.kind === "loading" && <p className="muted">{t("satire.loading")}</p>}
      {state.kind === "error" && <p role="alert">{t("satire.failed")}</p>}
      {state.kind === "ready" && state.list.length === 0 && (
        <p className="muted">{t("satire.empty")}</p>
      )}
      {state.kind === "ready" && (
        <div className="caricature-grid">
          {state.list.map((item) => (
            <CaricatureCard
              key={item.id}
              view={{
                imageUrl: item.image_url,
                aiGenerated: item.ai_generated,
                politician: item.politician,
                animal: item.animal,
                quote: item.quote,
                quoteLanguage: item.quote_language,
                translation: item.translation,
                sourceUrl: item.source_url,
                sourceName: item.source_outlet
                  ? `${item.source_outlet}: ${item.source_title}`
                  : item.source_title,
                storySlug: item.story_slug,
                publishedAt: item.published_at,
              }}
            />
          ))}
        </div>
      )}
    </main>
  );
}
