import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  admin,
  ApiError,
  type CandidateDetail,
  type Place,
  type Problem,
  UnauthorizedError,
} from "../api/admin.ts";
import { StoryBody } from "../components/StoryPanel.tsx";
import { ExternalLink } from "../components/SourceLink.tsx";
import { followLink, routePath } from "../router.ts";
import { formatDate, pick } from "../stories/localize.ts";
import { safeUrl } from "../stories/sources.ts";
import { useLanguage } from "../useLanguage.ts";

type Decision = "accept" | "decline" | "send_back";

/** One candidate: the preview exactly as it would be published, the checks, the agents' log,
 * and the decision, which always needs a reason. */
export function CandidatePage({ id, onSignedOut }: { id: number; onSignedOut: () => void }) {
  const { t } = useTranslation();
  const language = useLanguage();
  const [candidate, setCandidate] = useState<CandidateDetail | null>(null);
  const [failed, setFailed] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<Problem[] | string | null>(null);

  const handle = useCallback(
    (error: unknown) => {
      if (error instanceof UnauthorizedError) onSignedOut();
      else setFailed(true);
    },
    [onSignedOut],
  );

  useEffect(() => {
    let live = true;
    admin.candidate(id).then(
      (detail) => live && setCandidate(detail),
      (error: unknown) => live && handle(error),
    );
    return () => {
      live = false;
    };
  }, [id, handle]);

  if (failed) return <p role="alert">{t("admin.failed")}</p>;
  if (!candidate) return <p className="muted">{t("admin.loading")}</p>;

  const decide = (decision: Decision) => {
    setBusy(true);
    setRefusal(null);
    admin.decide(id, decision, reason).then(
      (updated) => {
        setCandidate(updated);
        setReason("");
        setBusy(false);
      },
      (error: unknown) => {
        setBusy(false);
        if (error instanceof ApiError && error.status === 409) {
          const detail = error.detail as { problems?: Problem[] } | string | null;
          setRefusal(
            typeof detail === "object" && detail?.problems ? detail.problems : String(detail),
          );
        } else handle(error);
      },
    );
  };

  const problems = candidate.problems_now;
  const canAccept = candidate.status === "review" && problems.length === 0 && candidate.preview;

  return (
    <div className="candidate">
      <section className="admin-card">
        <a href={routePath({ page: "admin", view: "queue", id: null })} onClick={followLink}>
          {t("admin.backToQueue")}
        </a>
        <h2>{candidate.preview ? pick(candidate.preview.headline, language) : candidate.pitch}</h2>
        <p>
          <span className={`tag tag-state-${candidate.status}`}>
            {t(`admin.status.${candidate.status}`)}
          </span>{" "}
          <span className="muted">
            {t(`admin.origin.${candidate.origin}`)} · {t("admin.cost")} $
            {candidate.cost_usd.toFixed(4)}
          </span>
        </p>
        {candidate.pitch && (
          <p>
            <strong>{t("admin.pitch")}</strong> {candidate.pitch}
          </p>
        )}
        {candidate.note && candidate.note !== candidate.pitch && (
          <p>
            <strong>{t("admin.note")}</strong> {candidate.note}
          </p>
        )}
        {candidate.error && <p className="admin-error">{candidate.error}</p>}
        {candidate.story_slug && (
          <p>
            <a href={routePath({ page: "map", story: candidate.story_slug })} onClick={followLink}>
              {t("admin.openPublished")}
            </a>
          </p>
        )}
      </section>

      <section className="admin-card" aria-labelledby="checks">
        <h3 id="checks">{t("admin.checks")}</h3>
        {!candidate.preview && <p className="muted">{t("admin.noDraftYet")}</p>}
        {candidate.preview && problems.length === 0 && (
          <p className="check-ok">{t("admin.allChecksPass")}</p>
        )}
        {problems.length > 0 && <ProblemList problems={problems} />}
        {candidate.checks?.factchecker && (
          <p className="muted">
            {t("admin.factchecker", { verdict: candidate.checks.factchecker.verdict })}
            {candidate.checks.cuts.length > 0 &&
              ` ${t("admin.cuts", { count: candidate.checks.cuts.length })}`}
          </p>
        )}
      </section>

      {!["published", "declined"].includes(candidate.status) && (
        <section className="admin-card" aria-labelledby="decide">
          <h3 id="decide">{t("admin.decision")}</h3>
          <label className="block">
            {t("admin.reason")}
            <textarea
              value={reason}
              rows={3}
              required
              onChange={(e) => setReason(e.target.value)}
            />
          </label>
          <p className="muted">{t("admin.reasonNote")}</p>
          <div className="admin-actions">
            <button
              type="button"
              className="primary"
              disabled={busy || !reason.trim() || !canAccept}
              onClick={() => decide("accept")}
            >
              {t("admin.accept")}
            </button>
            <button
              type="button"
              disabled={busy || !reason.trim() || !["review", "failed"].includes(candidate.status)}
              onClick={() => decide("send_back")}
            >
              {t("admin.sendBack")}
            </button>
            <button
              type="button"
              disabled={busy || !reason.trim()}
              onClick={() => decide("decline")}
            >
              {t("admin.decline")}
            </button>
          </div>
          {!canAccept && candidate.status === "review" && (
            <p className="muted">{t("admin.acceptBlocked")}</p>
          )}
          {refusal && (
            <div role="alert">
              <p>{t("admin.refused")}</p>
              {typeof refusal === "string" ? <p>{refusal}</p> : <ProblemList problems={refusal} />}
            </div>
          )}
        </section>
      )}

      {candidate.preview && candidate.status !== "published" && (
        <PinEditor candidate={candidate} onChange={setCandidate} onError={handle} />
      )}

      {candidate.preview && (
        <section className="admin-card" aria-labelledby="preview">
          <h3 id="preview">{t("admin.preview")}</h3>
          <article className="story story-preview">
            <StoryBody story={candidate.preview} />
          </article>
        </section>
      )}

      {candidate.facts && (
        <section className="admin-card" aria-labelledby="facts">
          <h3 id="facts">{t("admin.facts")}</h3>
          <p>{candidate.facts.summary}</p>
          <ul>
            {candidate.facts.facts.map((fact) => (
              <li key={fact.id}>
                <code>{fact.id}</code> {fact.text}{" "}
                <span className="muted">
                  ({fact.kind}; {fact.sources.join(", ")})
                </span>
              </li>
            ))}
          </ul>
          {candidate.facts.dropped_quotes && candidate.facts.dropped_quotes.length > 0 && (
            <>
              <h4>{t("admin.droppedQuotes")}</h4>
              <ul>
                {candidate.facts.dropped_quotes.map((dropped, index) => (
                  <li key={index}>
                    {dropped.quote.speaker}: „{dropped.quote.text}”
                  </li>
                ))}
              </ul>
            </>
          )}
          {candidate.facts.notes && (
            <p>
              <strong>{t("admin.extractorNotes")}</strong> {candidate.facts.notes}
            </p>
          )}
        </section>
      )}

      <section className="admin-card" aria-labelledby="fetched">
        <h3 id="fetched">{t("admin.fetched")}</h3>
        <ul className="admin-sources">
          {candidate.sources.map((source) => (
            <li key={source.id}>
              <code>{`S${source.id}`}</code>{" "}
              {safeUrl(source.url) ? (
                <ExternalLink href={source.url}>{source.title || source.url}</ExternalLink>
              ) : (
                <span>{source.title || source.url}</span>
              )}{" "}
              <span className="muted">
                {source.outlet ?? t(`admin.kind.${source.kind}`)} ·{" "}
                {t(`admin.fetchStatus.${source.status}`)}
                {source.ai_opt_out && <> · {t("admin.aiOptOut")}</>}
              </span>
            </li>
          ))}
        </ul>
      </section>

      <section className="admin-card" aria-labelledby="log">
        <h3 id="log">{t("admin.log")}</h3>
        {candidate.runs.map((run) => (
          <details key={run.id} className="admin-run">
            <summary>
              {t(`admin.role.${run.role}`)} · {run.model ?? "—"} · {run.input_tokens}+
              {run.output_tokens} · ${run.cost_usd.toFixed(4)} ·{" "}
              {formatDate(run.started_at, language, true)}
              {run.error && <span className="admin-error"> · {run.error}</span>}
            </summary>
            <h4>{t("admin.input")}</h4>
            <pre>{JSON.stringify(run.input, null, 1)}</pre>
            <h4>{t("admin.output")}</h4>
            <pre>{JSON.stringify(run.output, null, 1)}</pre>
          </details>
        ))}
        {candidate.reviews.length > 0 && (
          <>
            <h4>{t("admin.history")}</h4>
            <ul>
              {candidate.reviews.map((review, index) => (
                <li key={index}>
                  {t(`admin.decided.${review.decision}`)} · {review.reviewer} ·{" "}
                  {formatDate(review.decided_at, language, true)}: {review.reason}
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
    </div>
  );
}

function ProblemList({ problems }: { problems: Problem[] }) {
  const { t } = useTranslation();
  return (
    <ul className="admin-problems">
      {problems.map((problem, index) => (
        <li key={index}>
          <strong>{t(`admin.rule.${problem.rule}`, { defaultValue: problem.rule })}</strong>{" "}
          <span className="muted">
            {problem.where}: {problem.detail}
          </span>
        </li>
      ))}
    </ul>
  );
}

function PinEditor({
  candidate,
  onChange,
  onError,
}: {
  candidate: CandidateDetail;
  onChange: (detail: CandidateDetail) => void;
  onError: (error: unknown) => void;
}) {
  const { t } = useTranslation();
  const language = useLanguage();
  const [places, setPlaces] = useState<Place[]>([]);
  const [placeId, setPlaceId] = useState("");

  useEffect(() => {
    let live = true;
    admin.places().then((list) => live && setPlaces(list), onError);
    return () => {
      live = false;
    };
  }, [onError]);

  const [lon, lat] = candidate.preview?.pin ?? [0, 0];
  return (
    <section className="admin-card" aria-labelledby="pin">
      <h3 id="pin">{t("admin.pin")}</h3>
      <p className="muted">
        {candidate.preview && pick(candidate.preview.place_name, language)} ({lat.toFixed(3)},{" "}
        {lon.toFixed(3)}) {candidate.pin ? t("admin.pinSet") : t("admin.pinProposed")}
      </p>
      <label>
        {t("admin.pinPlace")}{" "}
        <select value={placeId} onChange={(e) => setPlaceId(e.target.value)}>
          <option value="">—</option>
          {places.map((place) => (
            <option key={place.id} value={place.id}>
              {pick(place.name, language)}
            </option>
          ))}
        </select>
      </label>{" "}
      <button
        type="button"
        disabled={!placeId}
        onClick={() => admin.setPin(candidate.id, placeId).then(onChange, onError)}
      >
        {t("admin.pinApply")}
      </button>
    </section>
  );
}
