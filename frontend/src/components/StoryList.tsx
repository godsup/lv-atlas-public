import { useTranslation } from "react-i18next";
import type { StorySummary } from "../api/stories.ts";
import { followLink, routePath } from "../router.ts";
import { formatDate, pick } from "../stories/localize.ts";
import { useLanguage } from "../useLanguage.ts";

export type StoriesState =
  { kind: "loading" } | { kind: "error" } | { kind: "ready"; stories: StorySummary[] };

interface StoryListProps {
  state: StoriesState;
  /** The stories inside the current map view (only used once loaded). */
  inView: StorySummary[];
  onRetry: () => void;
}

/** The side news panel: the stories in the part of the map you're looking at. */
export function StoryList({ state, inView, onRetry }: StoryListProps) {
  const { t } = useTranslation();
  const language = useLanguage();

  return (
    <section className="story-list" aria-labelledby="story-list-title" aria-live="polite">
      <h2 id="story-list-title">
        {state.kind === "ready"
          ? t("stories.inView", { shown: inView.length, total: state.stories.length })
          : t("stories.title")}
      </h2>

      {state.kind === "loading" && <p className="muted">{t("stories.loading")}</p>}
      {state.kind === "error" && (
        <p role="alert">
          {t("stories.failed")}{" "}
          <button type="button" onClick={onRetry}>
            {t("stories.retry")}
          </button>
        </p>
      )}
      {state.kind === "ready" && state.stories.length === 0 && (
        <p className="muted">{t("stories.none")}</p>
      )}
      {state.kind === "ready" && state.stories.length > 0 && inView.length === 0 && (
        <p className="muted">{t("stories.noneInView")}</p>
      )}

      {state.kind === "ready" && inView.length > 0 && (
        <ul>
          {inView.map((story) => (
            <li key={story.slug}>
              <a
                className="story-card"
                href={routePath({ page: "map", story: story.slug })}
                onClick={followLink}
              >
                <span className="story-card-headline">{pick(story.headline, language)}</span>
                <span className="story-card-meta">
                  {pick(story.place_name, language)} ·{" "}
                  <time dateTime={story.published_at}>
                    {formatDate(story.published_at, language)}
                  </time>
                </span>
                <span className="story-card-tags">
                  {story.is_sample && <span className="tag tag-sample">{t("story.sample")}</span>}
                  {story.corrected && (
                    <span className="tag tag-corrected">{t("story.correctedTag")}</span>
                  )}
                </span>
              </a>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
