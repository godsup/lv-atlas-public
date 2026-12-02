import { useEffect, useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { fetchStory, NotFoundError, type Source, type StoryDetail } from "../api/stories.ts";
import { followLink, routePath } from "../router.ts";
import { formatDate, pick } from "../stories/localize.ts";
import { useLanguage } from "../useLanguage.ts";
import { usePageMeta } from "../usePageMeta.ts";
import { sourceName } from "../stories/sources.ts";
import { ExternalLink, SourceLinks } from "./SourceLink.tsx";

type State =
  | { kind: "loading" }
  | { kind: "missing" }
  | { kind: "error" }
  | { kind: "ready"; story: StoryDetail };

/** One story in the "full picture" format (SPEC §4), loaded by its address. */
export function StoryPanel({ slug }: { slug: string }) {
  const { t } = useTranslation();
  const [state, setState] = useState<State>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);
  const language = useLanguage();
  const ready = state.kind === "ready" ? state.story : null;
  usePageMeta(
    ready ? pick(ready.headline, language) : null,
    ready ? ready.sentences.map((s) => pick(s.text, language)).join(" ") : undefined,
    ready !== null,
  );

  useEffect(() => {
    const controller = new AbortController();
    fetchStory(slug, controller.signal).then(
      (story) => setState({ kind: "ready", story }),
      (error: unknown) => {
        if (controller.signal.aborted) return;
        setState({ kind: error instanceof NotFoundError ? "missing" : "error" });
      },
    );
    return () => controller.abort();
  }, [slug, attempt]);

  return (
    <article className="story" aria-busy={state.kind === "loading"}>
      <a className="back-link" href={routePath({ page: "map", story: null })} onClick={followLink}>
        {t("story.back")}
      </a>
      {state.kind === "loading" && <p className="muted">{t("story.loading")}</p>}
      {state.kind === "missing" && <p role="alert">{t("story.missing")}</p>}
      {state.kind === "error" && (
        <p role="alert">
          {t("story.failed")}{" "}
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
      {state.kind === "ready" && <StoryBody story={state.story} />}
    </article>
  );
}

/** The story itself; the admin preview renders drafts with it, exactly as published. */
export function StoryBody({ story }: { story: StoryDetail }) {
  const { t } = useTranslation();
  const language = useLanguage();
  const sources = new Map(story.sources.map((source) => [source.id, source]));
  const claims = new Map(story.claims.map((claim) => [claim.id, claim]));
  const part = (kind: "criticism" | "response" | "documents") =>
    story.picture.filter((item) => item.kind === kind);

  return (
    <>
      <header className="story-header">
        {story.is_sample && (
          <p className="sample-banner" role="note">
            {t("story.sampleNote")}
          </p>
        )}
        <h2>{pick(story.headline, language)}</h2>
        <p className="story-meta">
          <span>{pick(story.place_name, language)}</span>
          <span>
            {t("story.published")}{" "}
            <time dateTime={story.published_at}>{formatDate(story.published_at, language)}</time>
          </span>
          {story.updated_at !== story.published_at && (
            <span>
              {t("story.updated")}{" "}
              <time dateTime={story.updated_at}>
                {formatDate(story.updated_at, language, true)}
              </time>
            </span>
          )}
        </p>
        {/* Hand-written samples weren't made by the newsroom, so they don't claim its label. */}
        {!story.is_sample && <p className="tag tag-ai">{t("story.aiLabel")}</p>}
        {story.corrected && (
          <p className="correction-note" role="note">
            {t("story.correctedNote")}{" "}
            <a href={routePath({ page: "corrections" })} onClick={followLink}>
              {t("story.seeCorrections")}
            </a>
          </p>
        )}
      </header>

      <section aria-labelledby="story-core">
        <h3 id="story-core">{t("story.core")}</h3>
        <p className="story-core">
          {story.sentences.map((sentence, index) => (
            <span key={index}>
              {index > 0 && " "}
              <SentenceText
                text={pick(sentence.text, language)}
                status={sentence.status}
                sourceIds={[
                  ...new Set(sentence.claim_ids.flatMap((id) => claims.get(id)?.source_ids ?? [])),
                ]}
                sources={sources}
              />
            </span>
          ))}
        </p>
        <p className="claim-legend">
          <span className="claim-confirmed">{t("story.confirmed")}</span>
          {" — "}
          {t("story.confirmedMeans")}
          <br />
          <span className="claim-claimed">{t("story.claimed")}</span>
          {" — "}
          {t("story.claimedMeans")}
        </p>
      </section>

      <section aria-labelledby="story-claims">
        <h3 id="story-claims">{t("story.claims")}</h3>
        <ul className="claims">
          {story.claims.map((claim) => (
            <li key={claim.id}>
              <span className={`tag tag-${claim.status}`}>{t(`story.${claim.status}`)}</span>{" "}
              {pick(claim.text, language)}{" "}
              <span className="muted">
                ({t("story.sourcesLabel")} <SourceLinks ids={claim.source_ids} sources={sources} />)
              </span>
            </li>
          ))}
        </ul>
      </section>

      {story.quotes.length > 0 && (
        <section aria-labelledby="story-quotes">
          <h3 id="story-quotes">{t("story.quotes")}</h3>
          {story.quotes.map((quote, index) => {
            const translation =
              quote.language !== language ? quote.translation?.[language] : undefined;
            const source = sources.get(quote.source_id);
            return (
              <figure className="quote" key={index}>
                <blockquote lang={quote.language}>„{quote.text}”</blockquote>
                {translation && (
                  <p className="quote-translation">
                    {t("story.translation")} {translation}
                  </p>
                )}
                <figcaption>
                  {quote.speaker}
                  {quote.speaker_role && <>, {pick(quote.speaker_role, language)}</>}
                  {source && (
                    <>
                      {" · "}
                      <ExternalLink href={source.url}>{sourceName(source)}</ExternalLink>
                    </>
                  )}
                </figcaption>
              </figure>
            );
          })}
        </section>
      )}

      {story.picture.length > 0 && (
        <section aria-labelledby="story-picture">
          <h3 id="story-picture">{t("story.picture")}</h3>
          {(["criticism", "response", "documents"] as const).map((kind) => (
            <div className="picture-part" key={kind}>
              <h4>{t(`story.picture_${kind}`)}</h4>
              {part(kind).map((item, index) => (
                <p key={index}>
                  {pick(item.text, language)}{" "}
                  <span className="muted">
                    ({t("story.sourcesLabel")}{" "}
                    <SourceLinks ids={item.source_ids} sources={sources} />)
                  </span>
                </p>
              ))}
            </div>
          ))}
        </section>
      )}

      <section aria-labelledby="story-coverage">
        <h3 id="story-coverage">{t("story.coverage")}</h3>
        <p className="muted">{t("story.coverageNote")}</p>
        <ul className="coverage">
          {story.coverage.map((item) => {
            const source = sources.get(item.source_id);
            return (
              <li key={item.source_id}>
                <strong>{item.outlet}</strong>: {pick(item.framing, language)}{" "}
                {source && <ExternalLink href={source.url}>{t("story.readArticle")}</ExternalLink>}
              </li>
            );
          })}
        </ul>
      </section>

      <section aria-labelledby="story-sources">
        <h3 id="story-sources">{t("story.sources")}</h3>
        <ol className="sources">
          {story.sources.map((source) => (
            <li key={source.id}>
              <ExternalLink href={source.url}>{source.title}</ExternalLink>
              <span className="muted">
                {" · "}
                {sourceName(source)} · {t(`story.kind_${source.kind}`)}
                {source.published_on && <> · {formatDate(source.published_on, language)}</>}
              </span>
            </li>
          ))}
        </ol>
      </section>

      {story.corrections.length > 0 && (
        <section aria-labelledby="story-corrections">
          <h3 id="story-corrections">{t("story.corrections")}</h3>
          {story.corrections.map((correction, index) => (
            <div className="correction" key={index}>
              <p className="muted">
                <time dateTime={correction.corrected_at}>
                  {formatDate(correction.corrected_at, language, true)}
                </time>
              </p>
              <p>
                <strong>{t("corrections.wrong")}</strong>{" "}
                {pick(correction.what_was_wrong, language)}
              </p>
              <p>
                <strong>{t("corrections.changed")}</strong>{" "}
                {pick(correction.what_changed, language)}
              </p>
            </div>
          ))}
        </section>
      )}
    </>
  );
}

interface SentenceTextProps {
  text: string;
  status: "confirmed" | "claimed";
  sourceIds: number[];
  sources: Map<number, Source>;
}

/**
 * A sentence of the neutral core: solid underline when confirmed, dashed when only claimed.
 * Hovering or focusing it shows its status and sources.
 */
function SentenceText({ text, status, sourceIds, sources }: SentenceTextProps) {
  const { t } = useTranslation();
  const tipId = useId();
  return (
    <span
      className={`sentence claim-${status}`}
      // Focusable so keyboard and touch users can open the source note too.
      // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
      tabIndex={0}
      aria-describedby={tipId}
    >
      {text}
      <span className="sentence-tip" role="tooltip" id={tipId}>
        <strong>{t(`story.${status}`)}</strong> · {t("story.sourcesLabel")}{" "}
        <SourceLinks ids={sourceIds} sources={sources} />
      </span>
    </span>
  );
}
