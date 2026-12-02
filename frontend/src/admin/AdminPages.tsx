import { type FormEvent, useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  admin,
  type Dashboard,
  type Outlet,
  type PrimaryDomain,
  type PublishedStory,
  satireAdmin,
  UnauthorizedError,
} from "../api/admin.ts";
import { navigate, routePath } from "../router.ts";
import { formatDate, pick } from "../stories/localize.ts";
import { useLanguage } from "../useLanguage.ts";

type Props = { onSignedOut: () => void };

/** Loads something for an admin page, signing out on 401. `reload` fetches it again. */
function useAdminData<T>(load: () => Promise<T>, onSignedOut: () => void) {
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
  return { data, failed, reload };
}

export function SubmitPage({ onSignedOut }: Props) {
  const { t } = useTranslation();
  const [url, setUrl] = useState("");
  const [text, setText] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState(false);
  const [busy, setBusy] = useState(false);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(false);
    admin.submit(url.trim() || null, text.trim() || null, note.trim()).then(
      (created) => navigate(routePath({ page: "admin", view: "candidate", id: created.id })),
      (failure: unknown) => {
        setBusy(false);
        if (failure instanceof UnauthorizedError) onSignedOut();
        else setError(true);
      },
    );
  };

  return (
    <form className="admin-card" onSubmit={submit}>
      <h2>{t("admin.submit")}</h2>
      <p className="muted">{t("admin.submitNote")}</p>
      <label className="block">
        {t("admin.submitUrl")}
        <input type="url" value={url} onChange={(e) => setUrl(e.target.value)} />
      </label>
      <label className="block">
        {t("admin.submitText")}
        <textarea rows={6} value={text} onChange={(e) => setText(e.target.value)} />
      </label>
      <p className="muted">{t("admin.submitTextNote")}</p>
      <label className="block">
        {t("admin.submitWhy")}
        <textarea rows={2} required value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      {error && <p role="alert">{t("admin.submitFailed")}</p>}
      <button
        type="submit"
        className="primary"
        disabled={busy || !note.trim() || (!url.trim() && !text.trim())}
      >
        {t("admin.submitSend")}
      </button>
    </form>
  );
}

export function SourcesPage({ onSignedOut }: Props) {
  const { t } = useTranslation();
  const outlets = useAdminData(admin.outlets, onSignedOut);
  const domains = useAdminData(admin.domains, onSignedOut);
  const [domain, setDomain] = useState("");
  const [domainNote, setDomainNote] = useState("");

  const fail = (error: unknown) => {
    if (error instanceof UnauthorizedError) onSignedOut();
  };

  return (
    <>
      <section className="admin-card">
        <h2>{t("admin.sources")}</h2>
        <p className="muted">{t("admin.ownerNote")}</p>
        {outlets.failed && <p role="alert">{t("admin.failed")}</p>}
        {outlets.data && (
          <table className="admin-table">
            <thead>
              <tr>
                <th>{t("admin.outlet")}</th>
                <th>{t("admin.owner")}</th>
                <th>{t("admin.feeds")}</th>
              </tr>
            </thead>
            <tbody>
              {outlets.data.map((outlet) => (
                <OutletRow
                  key={outlet.id}
                  outlet={outlet}
                  onSaved={outlets.reload}
                  onError={fail}
                />
              ))}
            </tbody>
          </table>
        )}
      </section>
      <section className="admin-card">
        <h2>{t("admin.primaryDomains")}</h2>
        <p className="muted">{t("admin.primaryNote")}</p>
        <ul>
          {domains.data?.map((row: PrimaryDomain) => (
            <li key={row.domain}>
              <code>{row.domain}</code> <span className="muted">{row.note}</span>{" "}
              <button
                type="button"
                onClick={() => admin.removeDomain(row.domain).then(domains.reload, fail)}
              >
                {t("admin.remove")}
              </button>
            </li>
          ))}
        </ul>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            admin.addDomain(domain.trim().toLowerCase(), domainNote.trim()).then(() => {
              setDomain("");
              setDomainNote("");
              domains.reload();
            }, fail);
          }}
        >
          <label>
            {t("admin.domain")} <input value={domain} onChange={(e) => setDomain(e.target.value)} />
          </label>{" "}
          <label>
            {t("admin.domainNote")}{" "}
            <input value={domainNote} onChange={(e) => setDomainNote(e.target.value)} />
          </label>{" "}
          <button type="submit" disabled={!domain.trim()}>
            {t("admin.add")}
          </button>
        </form>
      </section>
    </>
  );
}

function OutletRow({
  outlet,
  onSaved,
  onError,
}: {
  outlet: Outlet;
  onSaved: () => void;
  onError: (error: unknown) => void;
}) {
  const { t } = useTranslation();
  const [owner, setOwner] = useState(outlet.owner ?? "");
  return (
    <tr>
      <td>
        {outlet.name} <span className="muted">{outlet.language}</span>
      </td>
      <td>
        <input
          value={owner}
          aria-label={t("admin.ownerOf", { outlet: outlet.name })}
          onChange={(e) => setOwner(e.target.value)}
        />{" "}
        <button
          type="button"
          disabled={owner.trim() === (outlet.owner ?? "")}
          onClick={() => admin.setOwner(outlet.id, owner.trim() || null).then(onSaved, onError)}
        >
          {t("admin.save")}
        </button>
        {!outlet.owner && <p className="muted">{t("admin.ownerMissing")}</p>}
      </td>
      <td>
        {outlet.feeds.map((feed) => (
          <label key={feed.id} className="block">
            <input
              type="checkbox"
              checked={feed.enabled}
              onChange={(e) => admin.setFeed(feed.id, e.target.checked).then(onSaved, onError)}
            />{" "}
            <code>{feed.url}</code>{" "}
            <span className="muted">
              {feed.language} · {feed.last_status ?? "—"} ·{" "}
              {t("admin.items", { count: feed.items })}
            </span>
          </label>
        ))}
      </td>
    </tr>
  );
}

export function CorrectionsAdmin({ onSignedOut }: Props) {
  const { t } = useTranslation();
  const language = useLanguage();
  const stories = useAdminData(admin.stories, onSignedOut);
  const [open, setOpen] = useState<string | null>(null);

  return (
    <section className="admin-card">
      <h2>{t("admin.corrections")}</h2>
      <p className="muted">{t("admin.correctionsNote")}</p>
      {stories.failed && <p role="alert">{t("admin.failed")}</p>}
      {stories.data?.length === 0 && <p className="muted">{t("admin.noStories")}</p>}
      <ul className="admin-stories">
        {stories.data?.map((story: PublishedStory) => (
          <li key={story.slug}>
            {pick(story.headline, language)}{" "}
            <span className="muted">
              {story.published_at && formatDate(story.published_at, language)} ·{" "}
              {t("admin.correctionCount", { count: story.corrections })}
            </span>{" "}
            <button type="button" onClick={() => setOpen(open === story.slug ? null : story.slug)}>
              {t("admin.addCorrection")}
            </button>
            {open === story.slug && (
              <CorrectionForm
                slug={story.slug}
                onDone={() => {
                  setOpen(null);
                  stories.reload();
                }}
                onSignedOut={onSignedOut}
              />
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

function CorrectionForm({
  slug,
  onDone,
  onSignedOut,
}: {
  slug: string;
  onDone: () => void;
  onSignedOut: () => void;
}) {
  const { t } = useTranslation();
  const [fields, setFields] = useState({ wrongLv: "", wrongEn: "", changedLv: "", changedEn: "" });
  const [error, setError] = useState(false);
  const set = (key: keyof typeof fields) => (value: string) =>
    setFields((current) => ({ ...current, [key]: value }));
  const complete = Object.values(fields).every((value) => value.trim());

  return (
    <form
      className="correction-form"
      onSubmit={(event) => {
        event.preventDefault();
        admin
          .addCorrection(
            slug,
            { lv: fields.wrongLv, en: fields.wrongEn },
            { lv: fields.changedLv, en: fields.changedEn },
          )
          .then(onDone, (failure: unknown) => {
            if (failure instanceof UnauthorizedError) onSignedOut();
            else setError(true);
          });
      }}
    >
      {(
        [
          ["wrongLv", "admin.wrongLv"],
          ["wrongEn", "admin.wrongEn"],
          ["changedLv", "admin.changedLv"],
          ["changedEn", "admin.changedEn"],
        ] as const
      ).map(([key, label]) => (
        <label key={key} className="block">
          {t(label)}
          <textarea rows={2} value={fields[key]} onChange={(e) => set(key)(e.target.value)} />
        </label>
      ))}
      <p className="muted">{t("admin.correctionPublic")}</p>
      {error && <p role="alert">{t("admin.failed")}</p>}
      <button type="submit" className="primary" disabled={!complete}>
        {t("admin.publishCorrection")}
      </button>
    </form>
  );
}

export function DashboardPage({ onSignedOut }: Props) {
  const { t } = useTranslation();
  const language = useLanguage();
  const { data, failed } = useAdminData<Dashboard>(admin.dashboard, onSignedOut);
  const parties = useAdminData(satireAdmin.parties, onSignedOut);
  if (failed) return <p role="alert">{t("admin.failed")}</p>;
  if (!data) return <p className="muted">{t("admin.loading")}</p>;
  const most = Math.max(1, ...data.weeks.map((week) => week.published));

  return (
    <>
      <section className="admin-card">
        <h2>{t("admin.dashboard")}</h2>
        <dl className="admin-stats">
          <div>
            <dt>{t("admin.spentToday")}</dt>
            <dd>
              ${data.spent_today_usd.toFixed(3)} / ${data.budget_usd.toFixed(2)}
            </dd>
          </div>
          <div>
            <dt>{t("admin.newsroom")}</dt>
            <dd>{data.newsroom_on ? t("admin.on") : t("admin.off")}</dd>
          </div>
          <div>
            <dt>{t("admin.acceptRate")}</dt>
            <dd>
              {data.accept_rate === null ? "—" : `${Math.round(data.accept_rate * 100)}%`}{" "}
              <span className="muted">
                ({data.accepted}/{data.accepted + data.declined})
              </span>
            </dd>
          </div>
          <div>
            <dt>{t("admin.costPerStory")}</dt>
            <dd>
              {data.cost_per_published_usd === null
                ? "—"
                : `$${data.cost_per_published_usd.toFixed(3)}`}
            </dd>
          </div>
          <div>
            <dt>{t("admin.totalCost")}</dt>
            <dd>${data.total_cost_usd.toFixed(3)}</dd>
          </div>
        </dl>
        {!data.newsroom_on && <p className="muted">{t("admin.newsroomOffNote")}</p>}
      </section>
      <section className="admin-card">
        <h3>{t("admin.perWeek")}</h3>
        <ul className="admin-bars">
          {data.weeks.map((week) => (
            <li key={week.week}>
              <span className="admin-bar-label">{week.week}</span>
              <span
                className="admin-bar"
                style={{ width: `${(week.published / most) * 100}%` }}
                aria-hidden="true"
              />
              <span>{week.published}</span>
            </li>
          ))}
        </ul>
        <h3>{t("admin.pipeline")}</h3>
        <ul>
          {Object.entries(data.pipeline).map(([state, count]) => (
            <li key={state}>
              {t(`admin.status.${state as "review"}`)}: {count}
            </li>
          ))}
        </ul>
        <h3>{t("admin.balance")}</h3>
        {parties.data?.length === 0 && <p className="muted">{t("admin.none")}</p>}
        <ul>
          {parties.data?.map((party) => (
            <li key={party.id}>
              {party.name}: {party.caricatures}{" "}
              <span className="muted">
                ({t("admin.castMembers")}: {party.cast_members})
              </span>
            </li>
          ))}
        </ul>
        <h3>{t("admin.declineReasons")}</h3>
        {data.recent_declines.length === 0 && <p className="muted">{t("admin.none")}</p>}
        <ul>
          {data.recent_declines.map((decline) => (
            <li key={`${decline.candidate_id}-${decline.decided_at}`}>
              <a
                href={routePath({ page: "admin", view: "candidate", id: decline.candidate_id })}
                onClick={(event) => {
                  event.preventDefault();
                  navigate(event.currentTarget.pathname);
                }}
              >
                #{decline.candidate_id}
              </a>{" "}
              {formatDate(decline.decided_at, language)}: {decline.reason}
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
