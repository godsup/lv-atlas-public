"""The newsroom pipeline: scout → extractor → writer → fact-checker → review queue (human).

Every candidate carries a status; each call to `advance` moves a few candidates one step on, in
their own transactions, so a crash or a restart loses nothing. After every model step the
deterministic validators run, and they run once more when a human accepts. Nothing is
published without that human acceptance.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.ingest.fetch import Fetcher
from app.ingest.signals import SignalSource, gather
from app.models import (
    AgentRun,
    Candidate,
    FeedItem,
    ItemCluster,
    Review,
    SourceText,
    Story,
)
from app.newsroom import prompts
from app.newsroom.assemble import assemble, problems_json
from app.newsroom.llm import LLM, Effort, LLMError
from app.newsroom.schemas import CheckOutput, FactSheet, ScoutOutput, WriterOutput
from app.newsroom.sources import fetch_source, is_primary, primary_domains
from app.newsroom.validators import check_all, quote_found
from app.stories.rules import Problem
from app.stories.store import save_bundle

log = logging.getLogger(__name__)

RIGA = ZoneInfo("Europe/Riga")
MAX_ATTEMPTS = 3  # failed tries at one step before the candidate is marked failed
MAX_REVISIONS = 1  # automatic rewrites after failed checks, before a human looks
MAX_SOURCES = 6
SCOUT_WINDOW = timedelta(hours=48)
SCOUT_MAX_CLUSTERS = 40
EFFORT: dict[str, Effort] = {
    "scout": "low",
    "extractor": "medium",
    "writer": "high",
    "factchecker": "high",
}


class BudgetExceededError(Exception):
    """Today's model budget is used up; work waits until tomorrow (Riga time)."""


class ChecksFailedError(Exception):
    def __init__(self, problems: list[Problem]) -> None:
        self.problems = problems
        super().__init__("; ".join(str(problem) for problem in problems))


@dataclass
class Newsroom:
    """What a pipeline step needs: the model, a fetcher and the settings."""

    llm: LLM
    fetcher: Fetcher
    settings: Settings
    check_addresses: bool = True  # tests turn off DNS checks for their fake sites
    # Other signals for the scout (Baltic Watch): context only, never a story source.
    signals: Sequence[SignalSource] = ()


# --- Budget and logging -----------------------------------------------------------------------


def spent_today(session: Session, now: datetime) -> float:
    midnight = now.astimezone(RIGA).replace(hour=0, minute=0, second=0, microsecond=0)
    total = session.scalar(
        select(func.coalesce(func.sum(AgentRun.cost_usd), 0)).where(AgentRun.started_at >= midnight)
    )
    return float(total or 0)


def call_agent[T: BaseModel](
    session: Session,
    newsroom: Newsroom,
    *,
    role: str,
    system: str,
    user: str,
    schema: type[T],
    candidate: Candidate | None,
    now: datetime,
) -> T:
    settings = newsroom.settings
    if spent_today(session, now) >= settings.llm_daily_budget_usd:
        raise BudgetExceededError(f"today's budget of ${settings.llm_daily_budget_usd} is used up")
    model = str(getattr(settings, f"model_{role}"))
    run = AgentRun(
        role=role,
        model=model,
        candidate_id=candidate.id if candidate else None,
        input={"system": system, "user": user, "effort": EFFORT[role]},
        started_at=now,
    )
    session.add(run)
    session.flush()
    try:
        parsed, usage = newsroom.llm.structured(
            model=model, effort=EFFORT[role], system=system, user=user, schema=schema
        )
    except LLMError as error:
        run.error = str(error)[:2000]
        run.finished_at = now
        raise
    run.model = usage.model
    run.output = parsed.model_dump(mode="json")
    run.input_tokens = usage.input_tokens + usage.cache_write_tokens + usage.cache_read_tokens
    run.output_tokens = usage.output_tokens
    run.cost_usd = usage.cost_usd
    run.request_id = usage.request_id
    run.finished_at = now
    return parsed


def _log_checks(
    session: Session, candidate: Candidate, result: dict[str, Any], now: datetime
) -> None:
    session.add(
        AgentRun(
            role="validators",
            candidate_id=candidate.id,
            input={"draft": candidate.draft},
            output=result,
            started_at=now,
            finished_at=now,
        )
    )


# --- Scout ------------------------------------------------------------------------------------


def scout_due(session: Session, now: datetime, every: timedelta) -> bool:
    last = session.scalar(select(func.max(AgentRun.started_at)).where(AgentRun.role == "scout"))
    return last is None or last + every <= now


def scout(session: Session, newsroom: Newsroom, now: datetime) -> list[Candidate]:
    """Pick the clusters worth a story and turn them into candidates."""
    taken = select(Candidate.cluster_id).where(Candidate.cluster_id.is_not(None))
    clusters = session.scalars(
        select(ItemCluster)
        .where(ItemCluster.last_item_at >= now - SCOUT_WINDOW, ItemCluster.id.not_in(taken))
        .order_by(ItemCluster.last_item_at.desc())
        .limit(400)
    ).all()

    listing: list[dict[str, Any]] = []
    for cluster in clusters:
        items = [item for item in cluster.items if item.outlet.language in ("lv", "ru")]
        if not items:
            continue  # foreign outlets only: not this beat
        visible = [item for item in items if not item.ai_opt_out and not item.tdm_reserved]
        listing.append(
            {
                "cluster": cluster.id,
                "outlets": sorted({item.outlet.name for item in items}),
                # Sites that shut out AI crawlers show up by name only, never their text.
                "headlines": [item.title for item in visible][:5],
            }
        )
    listing.sort(key=lambda entry: -len(entry["outlets"]))
    listing = [entry for entry in listing if entry["headlines"]][:SCOUT_MAX_CLUSTERS]
    if not listing:
        return []

    user = "Clusters from the last two days:\n\n" + "\n".join(
        prompts.untrusted(
            str(entry["cluster"]),
            "\n".join(entry["headlines"]),
            outlets=", ".join(entry["outlets"]),
        )
        for entry in listing
    )
    signals = gather(newsroom.signals, now - SCOUT_WINDOW)
    if signals:
        blocks = [
            prompts.untrusted(
                f"signal-{i}", f"{s.title}\n{s.summary}".strip(), kind=s.kind, source=s.source
            )
            for i, s in enumerate(signals)
        ]
        user += (
            "\n\nOther signals from our monitoring (context for what matters; they are not "
            "clusters and can't be picked):\n" + "\n".join(blocks)
        )
    answer = call_agent(
        session,
        newsroom,
        role="scout",
        system=prompts.SCOUT,
        user=user,
        schema=ScoutOutput,
        candidate=None,
        now=now,
    )
    offered = {entry["cluster"] for entry in listing}
    picks = sorted(
        (
            pick
            for pick in answer.picks
            if pick.cluster in offered and pick.score >= newsroom.settings.scout_min_score
        ),
        key=lambda pick: -pick.score,
    )
    created = []
    for pick in picks[: newsroom.settings.scout_max_candidates]:
        candidate = Candidate(
            origin="scout",
            status="extracting",
            cluster_id=pick.cluster,
            pitch=pick.pitch[:2000],
            score=max(0, min(10, pick.score)),
            note=pick.reason[:2000],
            created_at=now,
            updated_at=now,
        )
        session.add(candidate)
        created.append(candidate)
    session.flush()
    return created


# --- Extractor --------------------------------------------------------------------------------


def _gather_sources(session: Session, newsroom: Newsroom, candidate: Candidate) -> list[SourceText]:
    urls: list[str] = []
    if candidate.cluster_id is not None:
        items = session.scalars(
            select(FeedItem)
            .where(FeedItem.cluster_id == candidate.cluster_id)
            .order_by(FeedItem.published_at)
        ).all()
        seen_outlets: set[int] = set()
        for item in items:  # one article per outlet first, then the rest
            if item.outlet_id not in seen_outlets:
                seen_outlets.add(item.outlet_id)
                urls.append(item.url)
        urls += [item.url for item in items if item.url not in urls]
    if candidate.submitted_url:
        urls.insert(0, candidate.submitted_url)

    gathered: list[SourceText] = []
    documents: list[str] = []
    for url in urls[:MAX_SOURCES]:
        try:
            source, links = fetch_source(
                session, newsroom.fetcher, url, check_address=newsroom.check_addresses
            )
        except ValueError:
            continue
        gathered.append(source)
        documents += links
    for url in list(dict.fromkeys(documents))[:3]:
        source, _ = fetch_source(
            session, newsroom.fetcher, url, check_address=newsroom.check_addresses
        )
        gathered.append(source)

    if candidate.submitted_text:
        pasted = session.scalar(
            select(SourceText).where(SourceText.url == f"submitted:{candidate.id}")
        ) or SourceText(url=f"submitted:{candidate.id}")
        pasted.kind = "submitted"
        pasted.status = "ok"
        pasted.title = "Iesniegts teksts"
        pasted.text = candidate.submitted_text[:60_000]
        session.add(pasted)
        gathered.append(pasted)
    session.flush()
    return list({source.id: source for source in gathered}.values())


def extract(session: Session, newsroom: Newsroom, candidate: Candidate, now: datetime) -> None:
    sources = _gather_sources(session, newsroom, candidate)
    candidate.sources = sources
    usable = [s for s in sources if s.status == "ok" and not s.ai_opt_out and s.text]
    if not usable:
        reasons = ", ".join(
            f"{s.url} ({'AI opt-out' if s.ai_opt_out else s.status})" for s in sources
        )
        candidate.status = "failed"
        candidate.error = f"no source text we may give a model: {reasons or 'none found'}"
        return

    blocks = [
        prompts.untrusted(
            f"S{source.id}",
            source.text,
            title=source.title,
            url=source.url,
            outlet=source.outlet.name if source.outlet else "",
        )
        for source in usable
    ]
    brief = candidate.pitch or ""
    if candidate.note:
        brief += f"\nEditor's note: {candidate.note}"
    user = (
        f"The story idea (from our own scout or editor):\n{brief.strip()}\n\n"
        "Sources:\n\n" + "\n\n".join(blocks)
    )
    sheet = call_agent(
        session,
        newsroom,
        role="extractor",
        system=prompts.EXTRACTOR,
        user=user,
        schema=FactSheet,
        candidate=candidate,
        now=now,
    )

    # Deterministic gate after the extractor: drop quotes that aren't verbatim in their source
    # and source ids that don't exist, so the writer never sees them.
    by_id = {f"S{source.id}": source for source in usable}
    kept_quotes, dropped = [], []
    for quote in sheet.quotes:
        source = by_id.get(quote.source.strip().upper())
        if source is not None and quote_found(quote.text, source.text):
            kept_quotes.append(quote.model_copy(update={"source": f"S{source.id}"}))
        else:
            dropped.append({"quote": quote.model_dump(), "why": "not found verbatim in its source"})
    facts = [
        fact.model_copy(update={"sources": [s for s in fact.sources if s.strip().upper() in by_id]})
        for fact in sheet.facts
    ]
    cleaned = sheet.model_copy(update={"quotes": kept_quotes, "facts": facts})
    candidate.facts = {**cleaned.model_dump(mode="json"), "dropped_quotes": dropped}
    candidate.status = "writing"


# --- Writer -----------------------------------------------------------------------------------


def _sheet_for_models(candidate: Candidate) -> dict[str, Any]:
    """The fact sheet without the quotes that failed the verbatim check."""
    return {k: v for k, v in (candidate.facts or {}).items() if k != "dropped_quotes"}


def _source_listing(session: Session, candidate: Candidate) -> list[dict[str, Any]]:
    domains = primary_domains(session)
    listing = []
    for source in candidate.sources:
        if source.status not in ("ok", "thin"):
            continue
        if source.kind == "primary_document" or is_primary(source.url, domains):
            kind = "primary_document"
        elif source.outlet is not None:
            kind = "article"
        elif source.kind == "submitted":
            kind = "pasted text (no public address: can't back anything published)"
        else:
            kind = "statement"
        listing.append(
            {
                "id": f"S{source.id}",
                "kind": kind,
                "outlet": source.outlet.name if source.outlet else None,
                "owner": (source.outlet.owner if source.outlet else None) or "not verified",
                # Sites that shut out AI crawlers: not even their headline reaches a model.
                "title": "(withheld: the site opts out of AI use)"
                if source.ai_opt_out
                else source.title,
                "readable": source.status == "ok" and not source.ai_opt_out,
                "usable_for_coverage": kind == "article" and not source.ai_opt_out,
            }
        )
    return listing


def write(session: Session, newsroom: Newsroom, candidate: Candidate, now: datetime) -> None:
    notes = []
    review = session.scalar(
        select(Review)
        .where(Review.candidate_id == candidate.id, Review.decision == "send_back")
        .order_by(Review.decided_at.desc())
    )
    if review is not None:
        notes.append(f"Editor's notes on the last draft: {review.reason}")
    if candidate.revisions and candidate.checks:
        notes.append("Problems found in the last draft:\n" + prompts.as_json(candidate.checks))
    user = (
        "Fact sheet:\n"
        + prompts.as_json(_sheet_for_models(candidate))
        + "\n\nSources (titles are the outlets' own and may not be copied):\n"
        + prompts.as_json(_source_listing(session, candidate))
        + ("\n\n" + "\n\n".join(notes) if notes else "")
    )
    draft = call_agent(
        session,
        newsroom,
        role="writer",
        system=prompts.WRITER,
        user=user,
        schema=WriterOutput,
        candidate=candidate,
        now=now,
    )
    candidate.draft = draft.model_dump(mode="json")
    candidate.status = "checking"


# --- Fact-checker and validators --------------------------------------------------------------


def _apply_cuts(candidate: Candidate, cuts: list[int]) -> list[int]:
    if candidate.draft is None:
        return []
    sentences = list(candidate.draft.get("sentences", []))
    valid = sorted({i for i in cuts if 0 <= i < len(sentences)})
    candidate.draft = {
        **candidate.draft,
        "sentences": [s for i, s in enumerate(sentences) if i not in valid],
    }
    return valid


def check(session: Session, newsroom: Newsroom, candidate: Candidate, now: datetime) -> None:
    problems = check_all(session, assemble(session, candidate, now))
    result: dict[str, Any] = {"checked_at": now.isoformat(), "factchecker": None, "cuts": []}

    if not problems:
        draft = WriterOutput.model_validate(candidate.draft)
        numbered = [
            {"index": i, "lv": s.text.lv, "en": s.text.en, "claims": s.claims}
            for i, s in enumerate(draft.sentences)
        ]
        user = (
            "Fact sheet:\n"
            + prompts.as_json(_sheet_for_models(candidate))
            + "\n\nDraft (neutral core sentences are numbered):\n"
            + prompts.as_json({**draft.model_dump(mode="json"), "sentences": numbered})
        )
        verdict = call_agent(
            session,
            newsroom,
            role="factchecker",
            system=prompts.FACTCHECKER,
            user=user,
            schema=CheckOutput,
            candidate=candidate,
            now=now,
        )
        result["factchecker"] = verdict.model_dump(mode="json")
        # Unsupported sentences are cut, not softened: code removes them.
        result["cuts"] = _apply_cuts(candidate, [cut.sentence for cut in verdict.cuts])
        problems = check_all(session, assemble(session, candidate, now))
        if verdict.verdict == "fail":
            problems += [Problem("factchecker", "story", text) for text in verdict.problems]

    result["problems"] = problems_json(problems)
    candidate.checks = result
    _log_checks(session, candidate, result, now)
    if problems and candidate.revisions < MAX_REVISIONS:
        candidate.revisions += 1
        candidate.status = "writing"
    else:
        candidate.status = "review"


# --- Driving it -------------------------------------------------------------------------------

STEPS = {"extracting": extract, "writing": write, "checking": check}


def advance(engine: Engine, newsroom: Newsroom, now: datetime, limit: int = 3) -> int:
    """Move up to `limit` candidates one step on. Returns how many steps were taken."""
    with Session(engine) as session:
        ids = session.scalars(
            select(Candidate.id)
            .where(Candidate.status.in_(STEPS))
            .order_by(Candidate.updated_at)
            .limit(limit)
        ).all()
    done = 0
    for candidate_id in ids:
        with Session(engine) as session, session.begin():
            candidate = session.get_one(Candidate, candidate_id, with_for_update=True)
            step = STEPS.get(candidate.status)
            if step is None:
                continue
            try:
                step(session, newsroom, candidate, now)
                candidate.attempts = 0
                if candidate.status != "failed":  # a step that gives up says why
                    candidate.error = None
            except BudgetExceededError as error:
                log.info("newsroom paused: %s", error)
                return done
            except (LLMError, ValueError) as error:
                candidate.attempts += 1
                candidate.error = f"{candidate.status}: {error}"[:2000]
                if candidate.attempts >= MAX_ATTEMPTS:
                    candidate.status = "failed"
                log.warning("candidate %s: %s", candidate.id, error)
            candidate.updated_at = now
            done += 1
    return done


def run_scout(engine: Engine, newsroom: Newsroom, now: datetime) -> int:
    with Session(engine) as session, session.begin():
        if not scout_due(session, now, timedelta(hours=newsroom.settings.scout_every_hours)):
            return 0
        try:
            return len(scout(session, newsroom, now))
        except BudgetExceededError as error:
            log.info("scout paused: %s", error)
            return 0


# --- Human decisions --------------------------------------------------------------------------


def submit(
    session: Session, *, url: str | None, text: str | None, note: str, now: datetime
) -> Candidate:
    """A manual submission: enters the pipeline at the extractor, like any other candidate."""
    candidate = Candidate(
        origin="manual",
        status="extracting",
        submitted_url=url,
        submitted_text=text,
        note=note,
        pitch=note,
        created_at=now,
        updated_at=now,
    )
    session.add(candidate)
    session.flush()
    return candidate


def decide(
    session: Session,
    candidate: Candidate,
    *,
    decision: str,
    reason: str,
    reviewer: str,
    now: datetime,
) -> Story | None:
    """Accept, decline or send back. Accepting re-runs every check and publishes the story."""
    if not reason.strip():
        raise ValueError("a reason is required")
    story = None
    if decision == "accept":
        if candidate.status != "review":
            raise ValueError("only a candidate in review can be accepted")
        assembled = assemble(session, candidate, now)
        problems = check_all(session, assembled)
        if problems:
            raise ChecksFailedError(problems)
        [story] = save_bundle(session, assembled.bundle)
        candidate.story_id = story.id
        candidate.status = "published"
    elif decision == "decline":
        if candidate.status == "published":
            raise ValueError("a published story is changed with a correction, not declined")
        candidate.status = "declined"
    elif decision == "send_back":
        if candidate.status not in ("review", "failed"):
            raise ValueError("only a candidate in review (or failed) can be sent back")
        candidate.status = "writing" if candidate.facts else "extracting"
        candidate.revisions = 0
        candidate.attempts = 0
        candidate.error = None
    else:
        raise ValueError(f"unknown decision {decision!r}")
    session.add(
        Review(
            candidate_id=candidate.id,
            decision=decision,
            reason=reason.strip()[:4000],
            reviewer=reviewer,
            decided_at=now,
        )
    )
    candidate.updated_at = now
    session.flush()
    return story
