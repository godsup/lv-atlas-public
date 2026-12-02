import { type FormEvent, useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  ApiError,
  type CaricatureDetail,
  type CaricatureSummary,
  type CastMember,
  type CastMemberIn,
  type Party,
  type Problem,
  type QuoteChoice,
  satireAdmin,
  UnauthorizedError,
} from "../api/admin.ts";
import { CaricatureCard } from "../components/CaricatureCard.tsx";
import { followLink, navigate, routePath } from "../router.ts";
import { formatDate } from "../stories/localize.ts";
import { useLanguage } from "../useLanguage.ts";

type Props = { onSignedOut: () => void };

function useLoad<T>(load: () => Promise<T>, onSignedOut: () => void) {
  const [data, setData] = useState<T | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    load().then(
      (value) => {
        if (!live) return;
        setData(value);
        setFailed(false);
      },
      (error: unknown) => {
        if (!live) return;
        if (error instanceof UnauthorizedError) onSignedOut();
        else setFailed(true);
      },
    );
    return () => {
      live = false;
    };
  }, [load, onSignedOut, attempt]);
  const reload = useCallback(() => setAttempt((n) => n + 1), []);
  return { data, failed, reload, setData };
}

function Problems({ problems }: { problems: Problem[] }) {
  const { t } = useTranslation();
  return (
    <ul className="admin-problems">
      {problems.map((problem, index) => (
        <li key={index}>
          <strong>
            {t(`admin.satireRule.${problem.rule}` as "admin.satireRule.blocked-animal", {
              defaultValue: problem.rule,
            })}
          </strong>{" "}
          <span className="muted">{problem.detail}</span>
        </li>
      ))}
    </ul>
  );
}

// --- The cast registry ------------------------------------------------------------------------

const EMPTY: CastMemberIn = {
  politician: "",
  party_id: null,
  animal: "",
  visual_hook: "",
  rationale: "",
  active: true,
};

export function CastPage({ onSignedOut }: Props) {
  const { t } = useTranslation();
  const parties = useLoad(satireAdmin.parties, onSignedOut);
  const cast = useLoad(satireAdmin.cast, onSignedOut);
  const [partyName, setPartyName] = useState("");
  const [editing, setEditing] = useState<{ id: number | null; member: CastMemberIn } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const fail = (failure: unknown) => {
    if (failure instanceof UnauthorizedError) onSignedOut();
    else if (failure instanceof ApiError && failure.status === 422) {
      const detail = failure.detail as { groups?: string[] } | string | null;
      setError(
        typeof detail === "object" && detail?.groups
          ? t("admin.blockedAnimal", { groups: detail.groups.join(", ") })
          : t("admin.failed"),
      );
    } else setError(t("admin.failed"));
  };

  const save = (event: FormEvent) => {
    event.preventDefault();
    if (!editing) return;
    setError(null);
    const request =
      editing.id === null
        ? satireAdmin.addCast(editing.member)
        : satireAdmin.updateCast(editing.id, editing.member);
    request.then(() => {
      setEditing(null);
      cast.reload();
      parties.reload();
    }, fail);
  };

  const field = (key: "politician" | "animal" | "visual_hook") => (value: string) =>
    setEditing((current) => current && { ...current, member: { ...current.member, [key]: value } });
  const missing = parties.data?.filter((party) => party.active && party.cast_members === 0) ?? [];

  return (
    <>
      <section className="admin-card">
        <h2>{t("admin.cast")}</h2>
        <p className="muted">{t("admin.castNote")}</p>
        {cast.failed && <p role="alert">{t("admin.failed")}</p>}
        <table className="admin-table">
          <thead>
            <tr>
              <th>{t("admin.politician")}</th>
              <th>{t("admin.animal")}</th>
              <th>{t("admin.rationale")}</th>
              <th>{t("admin.drawn")}</th>
            </tr>
          </thead>
          <tbody>
            {cast.data?.map((member: CastMember) => (
              <tr key={member.id}>
                <td>
                  {member.politician}
                  <span className="muted"> · {member.party ?? t("admin.noParty")}</span>
                  {!member.active && <span className="muted"> · {t("admin.inactive")}</span>}
                </td>
                <td>
                  {member.animal}
                  {member.visual_hook && <span className="muted"> · {member.visual_hook}</span>}
                </td>
                <td>
                  {member.rationale || <span className="muted">—</span>}
                  {member.problems.length > 0 && <Problems problems={member.problems} />}
                </td>
                <td>
                  {member.caricatures}{" "}
                  <button
                    type="button"
                    onClick={() =>
                      setEditing({
                        id: member.id,
                        member: {
                          politician: member.politician,
                          party_id: member.party_id,
                          animal: member.animal,
                          visual_hook: member.visual_hook,
                          rationale: member.rationale,
                          active: member.active,
                        },
                      })
                    }
                  >
                    {t("admin.edit")}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <p>
          <button type="button" onClick={() => setEditing({ id: null, member: EMPTY })}>
            {t("admin.addCast")}
          </button>
        </p>
        {editing && (
          <form className="cast-form" onSubmit={save}>
            <label className="block">
              {t("admin.politician")}
              <input
                required
                value={editing.member.politician}
                onChange={(e) => field("politician")(e.target.value)}
              />
            </label>
            <label className="block">
              {t("admin.party")}
              <select
                value={editing.member.party_id ?? ""}
                onChange={(e) =>
                  setEditing({
                    ...editing,
                    member: {
                      ...editing.member,
                      party_id: e.target.value ? Number(e.target.value) : null,
                    },
                  })
                }
              >
                <option value="">—</option>
                {parties.data?.map((party) => (
                  <option key={party.id} value={party.id}>
                    {party.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="block">
              {t("admin.animal")}
              <input
                required
                value={editing.member.animal}
                onChange={(e) => field("animal")(e.target.value)}
              />
            </label>
            <label className="block">
              {t("admin.visualHook")}
              <input
                value={editing.member.visual_hook}
                onChange={(e) => field("visual_hook")(e.target.value)}
              />
            </label>
            <label className="block">
              {t("admin.rationale")}
              <textarea
                rows={3}
                value={editing.member.rationale}
                onChange={(e) =>
                  setEditing({
                    ...editing,
                    member: { ...editing.member, rationale: e.target.value },
                  })
                }
              />
            </label>
            <p className="muted">{t("admin.rationaleNote")}</p>
            <label>
              <input
                type="checkbox"
                checked={editing.member.active}
                onChange={(e) =>
                  setEditing({
                    ...editing,
                    member: { ...editing.member, active: e.target.checked },
                  })
                }
              />{" "}
              {t("admin.activeMember")}
            </label>
            {error && <p role="alert">{error}</p>}
            <div className="admin-actions">
              <button type="submit" className="primary">
                {t("admin.save")}
              </button>
              <button type="button" onClick={() => setEditing(null)}>
                {t("admin.cancel")}
              </button>
            </div>
          </form>
        )}
      </section>

      <section className="admin-card">
        <h2>{t("admin.parties")}</h2>
        <p className="muted">{t("admin.partiesNote")}</p>
        {missing.length > 0 && (
          <p role="note" className="admin-error">
            {t("admin.partiesWithoutCast", { parties: missing.map((p) => p.name).join(", ") })}
          </p>
        )}
        <table className="admin-table">
          <thead>
            <tr>
              <th>{t("admin.party")}</th>
              <th>{t("admin.castMembers")}</th>
              <th>{t("admin.drawn")}</th>
            </tr>
          </thead>
          <tbody>
            {parties.data?.map((party: Party) => (
              <tr key={party.id}>
                <td>
                  {party.name}
                  {!party.active && <span className="muted"> · {t("admin.inactive")}</span>}
                </td>
                <td>{party.cast_members}</td>
                <td>{party.caricatures}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            satireAdmin.addParty(partyName.trim()).then(() => {
              setPartyName("");
              parties.reload();
            }, fail);
          }}
        >
          <label>
            {t("admin.party")}{" "}
            <input value={partyName} onChange={(e) => setPartyName(e.target.value)} />
          </label>{" "}
          <button type="submit" disabled={!partyName.trim()}>
            {t("admin.add")}
          </button>
        </form>
      </section>
    </>
  );
}

// --- The caricature queue ---------------------------------------------------------------------

export function CaricaturesPage({ onSignedOut }: Props) {
  const { t } = useTranslation();
  const language = useLanguage();
  const list = useLoad(satireAdmin.caricatures, onSignedOut);
  const quotes = useLoad(satireAdmin.quotes, onSignedOut);
  const [quote, setQuote] = useState<QuoteChoice | null>(null);
  const [scene, setScene] = useState("");
  const [error, setError] = useState(false);

  const open = (detail: CaricatureDetail) =>
    navigate(routePath({ page: "admin", view: "caricature", id: detail.id }));
  const fail = (failure: unknown) => {
    if (failure instanceof UnauthorizedError) onSignedOut();
    else setError(true);
  };

  return (
    <>
      <section className="admin-card">
        <h2>{t("admin.caricatures")}</h2>
        <p className="muted">{t("admin.caricaturesNote")}</p>
        <button type="button" onClick={() => satireAdmin.request().then(open, fail)}>
          {t("admin.askAgent")}
        </button>
        {error && <p role="alert">{t("admin.failed")}</p>}
        {list.data?.length === 0 && <p className="muted">{t("admin.empty")}</p>}
        <ul className="admin-stories">
          {list.data?.map((item: CaricatureSummary) => (
            <li key={item.id}>
              <a
                href={routePath({ page: "admin", view: "caricature", id: item.id })}
                onClick={followLink}
              >
                {item.politician ?? `#${item.id}`}
              </a>{" "}
              <span className={`tag tag-state-${item.status}`}>
                {t(`admin.caricatureStatus.${item.status}`)}
              </span>{" "}
              <span className="muted">
                {item.quote && <>„{item.quote}” · </>}
                {formatDate(item.updated_at, language, true)}
              </span>
              {item.error && <p className="admin-error">{item.error}</p>}
            </li>
          ))}
        </ul>
      </section>

      <form
        className="admin-card"
        onSubmit={(event) => {
          event.preventDefault();
          if (quote) satireAdmin.create(quote.id, quote.cast_member_id, scene).then(open, fail);
        }}
      >
        <h2>{t("admin.newCaricature")}</h2>
        <p className="muted">{t("admin.newCaricatureNote")}</p>
        {quotes.data?.length === 0 && <p className="muted">{t("admin.noCastQuotes")}</p>}
        {quotes.data?.map((choice) => (
          <label key={choice.id} className="block quote-choice">
            <span>
              <input
                type="radio"
                name="quote"
                checked={quote?.id === choice.id}
                onChange={() => setQuote(choice)}
              />{" "}
              <strong>{choice.speaker}</strong> ({choice.animal}):{" "}
              <q lang={choice.language}>{choice.text}</q>
            </span>
          </label>
        ))}
        <label className="block">
          {t("admin.scene")}
          <textarea rows={4} value={scene} onChange={(e) => setScene(e.target.value)} />
        </label>
        <p className="muted">{t("admin.sceneNote")}</p>
        <button type="submit" className="primary" disabled={!quote || !scene.trim()}>
          {t("admin.createCaricature")}
        </button>
      </form>
    </>
  );
}

export function CaricaturePage({ id, onSignedOut }: { id: number } & Props) {
  const { t } = useTranslation();
  const language = useLanguage();
  const load = useCallback(() => satireAdmin.caricature(id), [id]);
  const { data, failed, setData } = useLoad(load, onSignedOut);
  const [imageUrl, setImageUrl] = useState<string | null>(null);
  const [scene, setScene] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [problem, setProblem] = useState<string | null>(null);

  const hasImage = data?.has_image ?? false;
  const stamp = data?.updated_at;
  useEffect(() => {
    if (!hasImage) return undefined;
    let url: string | null = null;
    let live = true;
    satireAdmin.image(id).then(
      (blob) => {
        if (!live) return;
        url = URL.createObjectURL(blob);
        setImageUrl(url);
      },
      () => undefined,
    );
    return () => {
      live = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [id, hasImage, stamp]);

  if (failed) return <p role="alert">{t("admin.failed")}</p>;
  if (!data) return <p className="muted">{t("admin.loading")}</p>;

  const fail = (failure: unknown) => {
    if (failure instanceof UnauthorizedError) onSignedOut();
    else if (failure instanceof ApiError) {
      const detail = failure.detail as { problems?: Problem[] } | string | null;
      setProblem(
        typeof detail === "string"
          ? detail
          : (detail?.problems?.map((p) => p.rule).join(", ") ?? t("admin.failed")),
      );
    } else setProblem(t("admin.failed"));
  };
  const updated = (detail: CaricatureDetail) => {
    setProblem(null);
    setData(detail);
  };
  const editable = data.status === "needs_art" || data.status === "review";
  const art = data.checks?.art_check;

  return (
    <div className="candidate">
      <section className="admin-card">
        <a href={routePath({ page: "admin", view: "caricatures", id: null })} onClick={followLink}>
          {t("admin.backToCaricatures")}
        </a>
        <h2>{data.politician ?? `#${data.id}`}</h2>
        <p>
          <span className={`tag tag-state-${data.status}`}>
            {t(`admin.caricatureStatus.${data.status}`)}
          </span>
        </p>
        {data.error && <p className="admin-error">{data.error}</p>}
        {data.checks?.reason && (
          <p>
            <strong>{t("admin.agentReason")}</strong> {data.checks.reason}
          </p>
        )}
      </section>

      {data.quote && (
        <section className="admin-card">
          <h3>{t("admin.preview")}</h3>
          <div className="satire-page satire-preview">
            <CaricatureCard
              view={{
                imageUrl,
                aiGenerated: data.image_origin === "generated",
                politician: data.politician ?? "",
                animal: data.animal ?? "",
                quote: data.quote,
                quoteLanguage: data.quote_language ?? "lv",
                translation: null,
                sourceUrl: data.source_url,
                sourceName: data.source_url,
                storySlug: null,
                publishedAt: null,
              }}
            />
          </div>
        </section>
      )}

      <section className="admin-card">
        <h3>{t("admin.checks")}</h3>
        {data.problems.length === 0 && data.status !== "requested" && (
          <p className="check-ok">{t("admin.allChecksPass")}</p>
        )}
        <Problems problems={data.problems} />
        {art && (
          <p className="muted">
            {t("admin.artCheck", {
              verdict: art.photorealistic ? t("admin.artPhoto") : t("admin.artDrawing"),
            })}
          </p>
        )}
      </section>

      {editable && (
        <section className="admin-card">
          <h3>{t("admin.scene")}</h3>
          <textarea
            className="wide"
            rows={4}
            aria-label={t("admin.scene")}
            value={scene ?? data.scene}
            onChange={(e) => setScene(e.target.value)}
          />
          <p className="muted">{t("admin.sceneNote")}</p>
          <button
            type="button"
            disabled={scene === null || !scene.trim() || scene === data.scene}
            onClick={() =>
              satireAdmin.setScene(id, scene ?? "").then((detail) => {
                setScene(null);
                updated(detail);
              }, fail)
            }
          >
            {t("admin.save")}
          </button>
          {data.image_prompt && (
            <details>
              <summary>{t("admin.imagePrompt")}</summary>
              <pre className="admin-prompt">{data.image_prompt}</pre>
            </details>
          )}
          <h3>{t("admin.art")}</h3>
          <p className="muted">{t("admin.artNote")}</p>
          <input
            type="file"
            accept="image/png,image/jpeg,image/webp"
            aria-label={t("admin.uploadArt")}
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) satireAdmin.upload(id, file).then(updated, fail);
            }}
          />
        </section>
      )}

      {editable && (
        <section className="admin-card">
          <h3>{t("admin.decision")}</h3>
          <label className="block">
            {t("admin.reason")}
            <textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
          </label>
          <div className="admin-actions">
            <button
              type="button"
              className="primary"
              disabled={!reason.trim() || data.status !== "review" || data.problems.length > 0}
              onClick={() => satireAdmin.decide(id, "accept", reason).then(updated, fail)}
            >
              {t("admin.publishCaricature")}
            </button>
            <button
              type="button"
              disabled={!reason.trim()}
              onClick={() => satireAdmin.decide(id, "decline", reason).then(updated, fail)}
            >
              {t("admin.decline")}
            </button>
          </div>
          {problem && <p role="alert">{problem}</p>}
        </section>
      )}

      {(data.runs.length > 0 || data.reviews.length > 0) && (
        <section className="admin-card">
          <h3>{t("admin.log")}</h3>
          {data.runs.map((run) => (
            <details key={run.id} className="admin-run">
              <summary>
                {t(`admin.role.${run.role}`)} · {run.model ?? "—"} · ${run.cost_usd.toFixed(4)}
                {run.error && <span className="admin-error"> · {run.error}</span>}
              </summary>
              <pre>{JSON.stringify(run.output ?? run.input, null, 1)}</pre>
            </details>
          ))}
          <ul>
            {data.reviews.map((review, index) => (
              <li key={index}>
                {t(`admin.decided.${review.decision}`)} · {review.reviewer} ·{" "}
                {formatDate(review.decided_at, language, true)}: {review.reason}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
