import { type FormEvent, useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  admin,
  ApiError,
  type CandidateStatus,
  type CandidateSummary,
  UnauthorizedError,
} from "../api/admin.ts";
import { type AdminView, followLink, routePath } from "../router.ts";
import { formatDate, pick } from "../stories/localize.ts";
import { useLanguage } from "../useLanguage.ts";
import { usePageMeta } from "../usePageMeta.ts";
import { CandidatePage } from "./CandidatePage.tsx";
import { CaricaturePage, CaricaturesPage, CastPage } from "./SatireAdmin.tsx";
import { CorrectionsAdmin, DashboardPage, SourcesPage, SubmitPage } from "./AdminPages.tsx";

type Session = { kind: "checking" } | { kind: "signed-out" } | { kind: "signed-in"; user: string };

/** The admin area: sign-in, then the review queue and the tools around it. Loaded on demand. */
export default function AdminApp({ view, id }: { view: AdminView; id: number | null }) {
  const { t } = useTranslation();
  const [session, setSession] = useState<Session>({ kind: "checking" });
  usePageMeta(t("admin.nav"));

  useEffect(() => {
    let live = true;
    admin.me().then(
      (me) => live && setSession({ kind: "signed-in", user: me.username }),
      () => live && setSession({ kind: "signed-out" }),
    );
    return () => {
      live = false;
    };
  }, []);

  const signedOut = useCallback(() => setSession({ kind: "signed-out" }), []);

  if (session.kind === "checking")
    return (
      <main className="admin muted" id="main" tabIndex={-1}>
        {t("admin.loading")}
      </main>
    );
  if (session.kind === "signed-out") {
    return (
      <main className="admin" id="main" tabIndex={-1}>
        <LoginForm onSignedIn={(user) => setSession({ kind: "signed-in", user })} />
      </main>
    );
  }

  const link = (target: AdminView, label: string) => (
    <a
      href={routePath({ page: "admin", view: target, id: null })}
      onClick={followLink}
      aria-current={view === target ? "page" : undefined}
    >
      {label}
    </a>
  );

  return (
    <main className="admin" id="main" tabIndex={-1}>
      <nav className="admin-nav" aria-label={t("admin.nav")}>
        {link("queue", t("admin.queue"))}
        {link("submit", t("admin.submit"))}
        {link("sources", t("admin.sources"))}
        {link("corrections", t("admin.corrections"))}
        {link("caricatures", t("admin.caricatures"))}
        {link("cast", t("admin.cast"))}
        {link("dashboard", t("admin.dashboard"))}
        <span className="admin-user">
          {session.user}{" "}
          <button type="button" onClick={() => void admin.logout().finally(signedOut)}>
            {t("admin.logout")}
          </button>
        </span>
      </nav>
      {view === "queue" && <QueuePage onSignedOut={signedOut} />}
      {view === "candidate" && id !== null && (
        <CandidatePage key={id} id={id} onSignedOut={signedOut} />
      )}
      {view === "submit" && <SubmitPage onSignedOut={signedOut} />}
      {view === "sources" && <SourcesPage onSignedOut={signedOut} />}
      {view === "corrections" && <CorrectionsAdmin onSignedOut={signedOut} />}
      {view === "dashboard" && <DashboardPage onSignedOut={signedOut} />}
      {view === "cast" && <CastPage onSignedOut={signedOut} />}
      {view === "caricatures" && <CaricaturesPage onSignedOut={signedOut} />}
      {view === "caricature" && id !== null && (
        <CaricaturePage key={id} id={id} onSignedOut={signedOut} />
      )}
    </main>
  );
}

function LoginForm({ onSignedIn }: { onSignedIn: (user: string) => void }) {
  const { t } = useTranslation();
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    admin.login(username, password).then(
      (me) => onSignedIn(me.username),
      (failure: unknown) => {
        setBusy(false);
        if (failure instanceof ApiError && failure.status === 429) setError(t("admin.tooMany"));
        else if (failure instanceof UnauthorizedError) setError(t("admin.wrongLogin"));
        else setError(t("admin.failed"));
      },
    );
  };

  return (
    <form className="admin-card login" onSubmit={submit}>
      <h2>{t("admin.signIn")}</h2>
      <label>
        {t("admin.username")}
        <input
          value={username}
          autoComplete="username"
          onChange={(e) => setUsername(e.target.value)}
        />
      </label>
      <label>
        {t("admin.password")}
        <input
          type="password"
          value={password}
          autoComplete="current-password"
          onChange={(e) => setPassword(e.target.value)}
        />
      </label>
      {error && <p role="alert">{error}</p>}
      <button type="submit" disabled={busy || !password}>
        {t("admin.signIn")}
      </button>
    </form>
  );
}

const FILTERS: (CandidateStatus | "all")[] = [
  "review",
  "all",
  "extracting",
  "writing",
  "checking",
  "failed",
  "published",
  "declined",
];

function QueuePage({ onSignedOut }: { onSignedOut: () => void }) {
  const { t } = useTranslation();
  const language = useLanguage();
  const [filter, setFilter] = useState<CandidateStatus | "all">("review");
  const [rows, setRows] = useState<CandidateSummary[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    admin.candidates(filter === "all" ? undefined : filter).then(
      (list) => {
        if (!live) return;
        setRows(list);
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
  }, [filter, onSignedOut]);

  return (
    <section className="admin-card">
      <h2>{t("admin.queue")}</h2>
      <p className="muted">{t("admin.queueNote")}</p>
      <div className="admin-filters" role="group" aria-label={t("admin.filter")}>
        {FILTERS.map((name) => (
          <button
            key={name}
            type="button"
            aria-pressed={filter === name}
            onClick={() => setFilter(name)}
          >
            {t(`admin.status.${name}`)}
          </button>
        ))}
      </div>
      {failed && <p role="alert">{t("admin.failed")}</p>}
      {rows && rows.length === 0 && <p className="muted">{t("admin.empty")}</p>}
      {rows && rows.length > 0 && (
        <table className="admin-table">
          <thead>
            <tr>
              <th>{t("admin.candidate")}</th>
              <th>{t("admin.state")}</th>
              <th>{t("admin.checks")}</th>
              <th>{t("admin.cost")}</th>
              <th>{t("admin.updated")}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                <td>
                  <a
                    href={routePath({ page: "admin", view: "candidate", id: row.id })}
                    onClick={followLink}
                  >
                    {row.headline ? pick(row.headline, language) : row.pitch || `#${row.id}`}
                  </a>
                  <span className="muted">
                    {" · "}
                    {t(`admin.origin.${row.origin}`)}
                    {row.score !== null && <> · {t("admin.score", { score: row.score })}</>}
                  </span>
                  {row.error && <p className="admin-error">{row.error}</p>}
                </td>
                <td>
                  <span className={`tag tag-state-${row.status}`}>
                    {t(`admin.status.${row.status}`)}
                  </span>
                </td>
                <td>
                  {row.problems === 0
                    ? t("admin.noProblems")
                    : t("admin.problemCount", { count: row.problems })}
                </td>
                <td>${row.cost_usd.toFixed(3)}</td>
                <td>{formatDate(row.updated_at, language, true)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
