import { useTranslation } from "react-i18next";
import type { Localized } from "../api/stories.ts";
import { followLink, routePath } from "../router.ts";
import { formatDate } from "../stories/localize.ts";
import { useLanguage } from "../useLanguage.ts";
import { ExternalLink } from "./SourceLink.tsx";

export interface CaricatureView {
  imageUrl: string | null;
  aiGenerated: boolean;
  politician: string;
  animal: string;
  quote: string;
  quoteLanguage: string;
  translation: Localized | null;
  sourceUrl: string | null;
  sourceName: string | null;
  storySlug: string | null;
  publishedAt: string | null;
}

/** One caricature: the art, the real quote in a speech bubble drawn by the site (so no image
 * model can alter it), the source in the caption, and the labels SPEC §7 requires. */
export function CaricatureCard({ view }: { view: CaricatureView }) {
  const { t } = useTranslation();
  const language = useLanguage();
  const translation = view.quoteLanguage !== language ? view.translation?.[language] : undefined;

  return (
    <figure className="caricature">
      <p className="caricature-labels">
        <span className="tag tag-satire">{t("satire.label")}</span>
        {view.aiGenerated && <span className="tag tag-ai">{t("satire.aiImage")}</span>}
      </p>
      <div className="caricature-frame">
        {view.imageUrl ? (
          <img
            src={view.imageUrl}
            alt={t("satire.imageAlt", { politician: view.politician, animal: view.animal })}
          />
        ) : (
          <div className="caricature-placeholder">{t("satire.noImage")}</div>
        )}
        <blockquote className="speech-bubble" lang={view.quoteLanguage}>
          „{view.quote}”
        </blockquote>
      </div>
      <figcaption>
        {translation && (
          <p className="quote-translation">
            {t("story.translation")} {translation}
          </p>
        )}
        <p>
          {t("satire.caption", { politician: view.politician })}
          {view.publishedAt && <> · {formatDate(view.publishedAt, language)}</>}
        </p>
        <p className="muted">
          {t("satire.source")}{" "}
          {view.sourceUrl ? (
            <ExternalLink href={view.sourceUrl}>{view.sourceName ?? view.sourceUrl}</ExternalLink>
          ) : (
            "—"
          )}
          {view.storySlug && (
            <>
              {" · "}
              <a href={routePath({ page: "map", story: view.storySlug })} onClick={followLink}>
                {t("satire.story")}
              </a>
            </>
          )}
        </p>
      </figcaption>
    </figure>
  );
}
