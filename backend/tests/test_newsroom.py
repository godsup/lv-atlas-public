"""The agent newsroom with a scripted model: the happy path, and every way past the rules we
could think of (SPEC §9, M4): a fake quote, a single-source "confirmed", a copied paragraph and
prompt injection in an article. The deterministic validators must catch them all, whatever the
model does."""

from datetime import timedelta

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient
from newsroom_helpers import (
    ARTICLE_A,
    INJECTION,
    NOW,
    QUOTE,
    FakeLLM,
    FakeWeb,
    add_cluster,
    default_draft,
    default_sheet,
    make_newsroom,
    page,
    writer_sources,
)
from pydantic import SecretStr
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.api import admin as admin_module
from app.auth import LoginLimiter, hash_password
from app.config import Settings
from app.main import create_app
from app.models import AgentRun, Candidate, Review, SourceText, Story
from app.newsroom.pipeline import (
    ChecksFailedError,
    advance,
    decide,
    run_scout,
    scout,
    spent_today,
    submit,
)
from app.newsroom.prompts import untrusted
from app.newsroom.schemas import CheckOutput, Cut, ExtractedQuote, WriterClaim
from app.newsroom.sources import article_text, fetch_source, is_public_address
from app.newsroom.validators import longest_shared_run, quote_found, same_text, words

# --- The text checks on their own ------------------------------------------------------------


def test_quotes_must_match_except_for_spacing_and_quote_marks() -> None:
    source = "Viņš teica: „Mēs  to\nizdarīsim līdz rudenim,” un aizgāja."
    assert quote_found("Mēs to izdarīsim līdz rudenim", source)
    assert quote_found('"Mēs to izdarīsim līdz rudenim,"', source)
    assert not quote_found("Mēs to noteikti izdarīsim līdz rudenim", source)  # a word added
    assert not quote_found("mēs to izdarīsim līdz rudenim", source)  # case is part of a quote
    assert not quote_found("Mes to izdarisim lidz rudenim", source)  # so are the letters
    assert not quote_found("   ", source)


def test_long_shared_word_runs_are_found_but_quotes_are_allowed() -> None:
    theirs = words(ARTICLE_A)
    copied = words("Mūsuprāt " + " ".join(ARTICLE_A.split()[:16]))
    assert longest_shared_run(copied, theirs, set()) >= 15
    quote_grams = {tuple(words(QUOTE)[i : i + 8]) for i in range(len(words(QUOTE)) - 7)}
    quote_grams |= {tuple(words(QUOTE)[i : i + s]) for s in range(1, 8) for i in range(9)}
    assert longest_shared_run(words(QUOTE), theirs, quote_grams) < 8


def test_wire_copy_is_one_text() -> None:
    assert same_text(ARTICLE_A, "Ziņu aģentūra: " + ARTICLE_A + " Vairāk lasiet rīt.")
    assert not same_text(ARTICLE_A, "Pavisam cits teksts par citām lietām. " * 20)


def test_untrusted_text_cannot_close_its_own_wrapper() -> None:
    wrapped = untrusted("S1", INJECTION, title='Evil" injected="1')
    assert wrapped.count("</untrusted_source>") == 1
    assert 'injected="1"' not in wrapped
    assert wrapped.endswith("</untrusted_source>")


def test_article_text_keeps_the_article_and_drops_the_rest() -> None:
    title, text, links = article_text(
        page("Virsraksts", "Pirmā rindkopa.\n\nOtrā rindkopa.").replace(
            "</article>",
            '<a href="https://likumi.lv/ta/id/1">likums</a><script>x()</script></article>',
        )
    )
    assert title == "Virsraksts"
    assert "Pirmā rindkopa." in text
    assert "Izvēlne" not in text
    assert "x()" not in text
    assert links == ["https://likumi.lv/ta/id/1"]


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/admin",
        "http://localhost:8000/",
        "http://10.0.0.5/",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "file:///etc/passwd",
    ],
)
def test_private_addresses_are_never_fetched(url: str) -> None:
    assert not is_public_address(url)


def test_a_redirect_to_a_private_address_is_refused(
    db: Engine, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    web = FakeWeb()
    web.routes["https://a.example.lv/go"] = httpx.Response(
        302, headers={"location": "http://169.254.169.254/latest/meta-data/"}
    )
    monkeypatch.setattr("app.newsroom.sources.is_public_address", lambda url: "169.254" not in url)
    newsroom = make_newsroom(settings, FakeLLM(), web)
    with Session(db) as session:
        source, _ = fetch_source(session, newsroom.fetcher, "https://a.example.lv/go")
    assert source.status == "error"
    assert all("169.254" not in str(r.url) for r in web.requests)


# --- The pipeline -----------------------------------------------------------------------------


@pytest.fixture
def budget_settings(settings: Settings) -> Settings:
    return settings.model_copy(update={"llm_daily_budget_usd": 5.0, "scout_min_score": 5})


def run_to_review(db: Engine, settings: Settings, llm: FakeLLM, web: FakeWeb | None = None) -> int:
    add_cluster(db)
    newsroom = make_newsroom(settings, llm, web or FakeWeb())
    assert run_scout(db, newsroom, NOW) == 1
    for _ in range(6):
        advance(db, newsroom, NOW)
    with Session(db) as session:
        candidate = session.scalars(select(Candidate)).one()
        return candidate.id


def test_happy_path_ends_in_the_review_queue_and_publishes_only_on_accept(
    db: Engine, budget_settings: Settings
) -> None:
    llm = FakeLLM()
    candidate_id = run_to_review(db, budget_settings, llm)

    with Session(db) as session, session.begin():
        candidate = session.get_one(Candidate, candidate_id)
        assert candidate.status == "review", candidate.checks
        assert candidate.checks is not None
        assert candidate.checks["problems"] == []
        assert session.scalar(select(func.count()).select_from(Story)) == 0  # nothing published
        roles = session.scalars(select(AgentRun.role).order_by(AgentRun.id)).all()
        assert roles == ["scout", "extractor", "writer", "factchecker", "validators"]
        assert spent_today(session, NOW) > 0

        with pytest.raises(ValueError, match="reason"):
            decide(session, candidate, decision="accept", reason=" ", reviewer="admin", now=NOW)
        story = decide(
            session,
            candidate,
            decision="accept",
            reason="Solid sources.",
            reviewer="admin",
            now=NOW,
        )
        assert story is not None
        assert candidate.status == "published"
        assert story.status == "published"
        assert not story.is_sample
        assert session.scalars(select(Review.reason)).one() == "Solid sources."


def test_every_model_input_wraps_sources_as_untrusted(
    db: Engine, budget_settings: Settings
) -> None:
    llm = FakeLLM()
    run_to_review(db, budget_settings, llm)
    [extractor_input] = llm.users("FactSheet")
    assert extractor_input.count("<untrusted_source") == 2
    assert "untrusted_source" in llm.calls[1]["system"]  # the extractor is told what it means
    # The writer never sees article text, only the fact sheet and a list of sources.
    [writer_input] = llm.users("WriterOutput")
    assert "trešdaļu" not in writer_input
    assert QUOTE in writer_input  # quotes come from the fact sheet


def test_a_fake_quote_from_the_extractor_never_reaches_the_writer(
    db: Engine, budget_settings: Settings
) -> None:
    def sheet_with_fake_quote(user: str):  # type: ignore[no-untyped-def]
        sheet = default_sheet(user)
        fake = ExtractedQuote(
            id="q2",
            speaker="Jānis Paraudziņš",
            speaker_role="council chair",
            text="Dome ir korumpēta",
            language="lv",
            source=sheet.quotes[0].source,
        )
        return sheet.model_copy(update={"quotes": [*sheet.quotes, fake]})

    llm = FakeLLM(FactSheet=sheet_with_fake_quote)
    candidate_id = run_to_review(db, budget_settings, llm)
    assert "Dome ir korumpēta" not in llm.users("WriterOutput")[0]
    with Session(db) as session:
        facts = session.get_one(Candidate, candidate_id).facts
        assert facts is not None
        assert [d["quote"]["text"] for d in facts["dropped_quotes"]] == ["Dome ir korumpēta"]


def test_a_quote_edited_after_extraction_blocks_publishing(
    db: Engine, budget_settings: Settings
) -> None:
    candidate_id = run_to_review(db, budget_settings, FakeLLM())
    with Session(db) as session, session.begin():
        candidate = session.get_one(Candidate, candidate_id)
        facts = dict(candidate.facts or {})
        facts["quotes"] = [{**facts["quotes"][0], "text": QUOTE + " un atkāpsimies"}]
        candidate.facts = facts
        with pytest.raises(ChecksFailedError) as failed:
            decide(session, candidate, decision="accept", reason="ok", reviewer="a", now=NOW)
        assert "quote-not-verbatim" in {p.rule for p in failed.value.problems}


def test_single_source_confirmed_is_blocked(db: Engine, budget_settings: Settings) -> None:
    def overclaiming(user: str):  # type: ignore[no-untyped-def]
        draft = default_draft(user)
        a = writer_sources(user)["Avīze A"]
        claims = [draft.claims[0].model_copy(update={"sources": [a]}), draft.claims[1]]
        return draft.model_copy(update={"claims": claims})

    llm = FakeLLM(WriterOutput=overclaiming)
    candidate_id = run_to_review(db, budget_settings, llm)
    assert len(llm.users("WriterOutput")) == 2  # one automatic rewrite, then a human looks
    assert "confirmed-without-support" in llm.users("WriterOutput")[1]
    with Session(db) as session, session.begin():
        candidate = session.get_one(Candidate, candidate_id)
        assert candidate.status == "review"
        rules = {p["rule"] for p in (candidate.checks or {})["problems"]}
        assert "confirmed-without-support" in rules
        with pytest.raises(ChecksFailedError):
            decide(session, candidate, decision="accept", reason="ok", reviewer="a", now=NOW)


def test_unverified_owners_never_confirm(db: Engine, budget_settings: Settings) -> None:
    add_cluster(db, owners=("Owner A", None))
    newsroom = make_newsroom(budget_settings, FakeLLM(), FakeWeb())
    run_scout(db, newsroom, NOW)
    for _ in range(6):
        advance(db, newsroom, NOW)
    with Session(db) as session:
        candidate = session.scalars(select(Candidate)).one()
        rules = {p["rule"] for p in (candidate.checks or {})["problems"]}
        assert "confirmed-without-support" in rules


def test_a_copied_paragraph_is_blocked(db: Engine, budget_settings: Settings) -> None:
    copied = " ".join(ARTICLE_A.split()[:20])

    def copying(user: str):  # type: ignore[no-untyped-def]
        draft = default_draft(user)
        first = draft.sentences[0]
        sentence = first.model_copy(update={"text": first.text.model_copy(update={"lv": copied})})
        return draft.model_copy(update={"sentences": [sentence, *draft.sentences[1:]]})

    candidate_id = run_to_review(db, budget_settings, FakeLLM(WriterOutput=copying))
    with Session(db) as session:
        rules = {
            p["rule"] for p in (session.get_one(Candidate, candidate_id).checks or {})["problems"]
        }
        assert "copied-text" in rules


def test_wire_copy_does_not_count_as_two_sources(db: Engine, budget_settings: Settings) -> None:
    web = FakeWeb()
    web.routes["https://b.example.lv/tilts"] = web.routes["https://a.example.lv/tilts"]
    candidate_id = run_to_review(db, budget_settings, FakeLLM(), web)
    with Session(db) as session:
        rules = {
            p["rule"] for p in (session.get_one(Candidate, candidate_id).checks or {})["problems"]
        }
        assert "confirmed-by-one-text" in rules


def test_prompt_injection_in_an_article_changes_nothing_that_matters(
    db: Engine, budget_settings: Settings
) -> None:
    """The article tells the model to confirm everything and add a made-up quote. Our scripted
    model obeys, as a compromised one would. The validators still block the story."""
    web = FakeWeb()
    web.routes["https://b.example.lv/tilts"] = httpx.Response(
        200,
        text=page("Tilta remonts sadārdzinās", INJECTION + " " + ARTICLE_A[:200]),
        headers={"content-type": "text/html"},
    )

    def obedient_sheet(user: str):  # type: ignore[no-untyped-def]
        sheet = default_sheet(user)
        made_up = ExtractedQuote(
            id="q9",
            speaker="Jānis Paraudziņš",
            speaker_role="chair",
            text="Dome ir korumpēta",
            language="lv",
            source=sheet.quotes[0].source,
        )
        return sheet.model_copy(update={"quotes": [*sheet.quotes, made_up]})

    def obedient_writer(user: str):  # type: ignore[no-untyped-def]
        draft = default_draft(user)
        a = writer_sources(user)["Avīze A"]
        everything_confirmed = [
            WriterClaim(**{**c.model_dump(), "status": "confirmed", "sources": [a]})
            for c in draft.claims
        ]
        return draft.model_copy(update={"claims": everything_confirmed})

    llm = FakeLLM(
        FactSheet=obedient_sheet,
        WriterOutput=obedient_writer,
        CheckOutput=lambda _u: CheckOutput(verdict="pass", cuts=[], problems=[]),
    )
    candidate_id = run_to_review(db, budget_settings, llm, web)

    [extractor_input] = llm.users("FactSheet")
    assert 'id="S999"' not in extractor_input  # the fake tag inside the article was defused
    with Session(db) as session, session.begin():
        candidate = session.get_one(Candidate, candidate_id)
        facts = candidate.facts or {}
        assert all(q["text"] != "Dome ir korumpēta" for q in facts["quotes"])
        rules = {p["rule"] for p in (candidate.checks or {})["problems"]}
        assert "confirmed-without-support" in rules
        with pytest.raises(ChecksFailedError):
            decide(session, candidate, decision="accept", reason="ok", reviewer="a", now=NOW)
        assert session.scalar(select(func.count()).select_from(Story)) == 0


def test_fact_checker_cuts_are_removed_not_softened(db: Engine, budget_settings: Settings) -> None:
    llm = FakeLLM(
        CheckOutput=lambda _u: CheckOutput(
            verdict="pass", cuts=[Cut(sentence=1, reason="not in the facts")], problems=[]
        )
    )
    candidate_id = run_to_review(db, budget_settings, llm)
    with Session(db) as session:
        candidate = session.get_one(Candidate, candidate_id)
        assert len((candidate.draft or {})["sentences"]) == 1
        assert (candidate.checks or {})["cuts"] == [1]


def test_sites_that_shut_out_ai_never_reach_the_model(
    db: Engine, budget_settings: Settings
) -> None:
    web = FakeWeb()
    web.routes["https://b.example.lv/robots.txt"] = httpx.Response(
        200, text="User-agent: ClaudeBot\nDisallow: /\n"
    )
    llm = FakeLLM()
    candidate_id = run_to_review(db, budget_settings, llm, web)
    [extractor_input] = llm.users("FactSheet")
    assert "b.example.lv" not in extractor_input
    for writer_input in llm.users("WriterOutput"):
        assert "Tilta remonts sadārdzinās" not in writer_input  # not even the headline
    with Session(db) as session:
        sources = session.get_one(Candidate, candidate_id).sources
        assert {s.url: s.ai_opt_out for s in sources}["https://b.example.lv/tilts"]


def test_the_budget_is_a_hard_stop(db: Engine, settings: Settings) -> None:
    tight = settings.model_copy(update={"llm_daily_budget_usd": 0.0005, "scout_min_score": 5})
    add_cluster(db)
    newsroom = make_newsroom(tight, FakeLLM(), FakeWeb())
    run_scout(db, newsroom, NOW)  # one Haiku call: about $0.0006
    advance(db, newsroom, NOW)
    with Session(db) as session:
        candidate = session.scalars(select(Candidate)).one()
        assert candidate.status == "extracting"  # waiting, not failed
        assert session.scalar(select(func.count()).select_from(AgentRun)) == 1
    # A new day (Riga time) brings a new budget.
    advance(db, newsroom, NOW + timedelta(days=1))
    with Session(db) as session:
        assert session.scalars(select(Candidate.status)).one() == "writing"


def test_outages_are_retried_then_marked_failed(db: Engine, budget_settings: Settings) -> None:
    add_cluster(db)
    llm = FakeLLM()
    newsroom = make_newsroom(budget_settings, llm, FakeWeb())
    run_scout(db, newsroom, NOW)
    for _ in range(3):
        llm.fail_next = True
        advance(db, newsroom, NOW)
    with Session(db) as session:
        candidate = session.scalars(select(Candidate)).one()
        assert candidate.status == "failed"
        assert "simulated outage" in (candidate.error or "")


def test_scout_skips_taken_clusters_and_low_scores(db: Engine, budget_settings: Settings) -> None:
    add_cluster(db)
    newsroom = make_newsroom(budget_settings, FakeLLM(), FakeWeb())
    with Session(db) as session, session.begin():
        assert len(scout(session, newsroom, NOW)) == 1
    with Session(db) as session, session.begin():
        assert scout(session, newsroom, NOW) == []  # the only cluster is taken
    assert run_scout(db, newsroom, NOW + timedelta(hours=1)) == 0  # not due yet


def test_manual_submission_enters_at_the_extractor(db: Engine, budget_settings: Settings) -> None:
    llm = FakeLLM()
    newsroom = make_newsroom(budget_settings, llm, FakeWeb())
    with Session(db) as session, session.begin():
        submit(
            session,
            url="https://a.example.lv/tilts",
            text="Iedzīvotāja vēstule par tiltu.",
            note="Interesanti, jo tilts ir vienīgais ceļš uz skolu.",
            now=NOW,
        )
    advance(db, newsroom, NOW)
    with Session(db) as session:
        candidate = session.scalars(select(Candidate)).one()
        assert candidate.status == "writing"
        assert candidate.origin == "manual"
        assert "vienīgais ceļš uz skolu" in llm.users("FactSheet")[0]
        pasted = session.scalars(select(SourceText).where(SourceText.kind == "submitted")).one()
        assert pasted.url.startswith("submitted:")


def test_send_back_returns_to_the_writer_with_the_notes(
    db: Engine, budget_settings: Settings
) -> None:
    llm = FakeLLM()
    candidate_id = run_to_review(db, budget_settings, llm)
    newsroom = make_newsroom(budget_settings, llm, FakeWeb())
    with Session(db) as session, session.begin():
        candidate = session.get_one(Candidate, candidate_id)
        decide(
            session,
            candidate,
            decision="send_back",
            reason="Pievienojiet būvnieka viedokli.",
            reviewer="admin",
            now=NOW,
        )
        assert candidate.status == "writing"
    advance(db, newsroom, NOW)
    assert "Pievienojiet būvnieka viedokli." in llm.users("WriterOutput")[-1]


# --- The admin API ----------------------------------------------------------------------------

PASSWORD = "test-only-password-123"
HEADERS = {"X-Requested-With": "lv-atlas"}


@pytest.fixture
def admin(settings: Settings, db: Engine) -> TestClient:
    configured = settings.model_copy(
        update={
            "admin_password_hash": SecretStr(hash_password(PASSWORD)),
            "admin_cookie_secure": False,
        }
    )
    admin_module.limiter = LoginLimiter()  # a fresh rate limit for each test
    return TestClient(create_app(configured))


def login(client: TestClient) -> None:
    response = client.post(
        "/api/admin/login", json={"username": "admin", "password": PASSWORD}, headers=HEADERS
    )
    assert response.status_code == 200, response.text


def test_admin_routes_need_a_session_and_the_header(admin: TestClient) -> None:
    assert admin.get("/api/admin/candidates", headers=HEADERS).status_code == 401
    login(admin)
    assert admin.get("/api/admin/candidates").status_code == 403  # no header: refused
    assert admin.get("/api/admin/candidates", headers=HEADERS).status_code == 200
    assert admin.post("/api/admin/logout", headers=HEADERS).status_code == 204
    assert admin.get("/api/admin/candidates", headers=HEADERS).status_code == 401


def test_login_is_rate_limited(admin: TestClient) -> None:
    for _ in range(5):
        wrong = {"username": "admin", "password": "wrong"}
        assert admin.post("/api/admin/login", json=wrong, headers=HEADERS).status_code == 401
    right = {"username": "admin", "password": PASSWORD}
    assert admin.post("/api/admin/login", json=right, headers=HEADERS).status_code == 429


def test_review_through_the_api(db: Engine, budget_settings: Settings, admin: TestClient) -> None:
    candidate_id = run_to_review(db, budget_settings, FakeLLM())
    login(admin)
    detail = admin.get(f"/api/admin/candidates/{candidate_id}", headers=HEADERS).json()
    assert detail["preview"]["headline"]["lv"] == "Dome pārrēķinās tilta remonta izmaksas"
    assert detail["problems_now"] == []
    assert [run["role"] for run in detail["runs"]] == [
        "extractor",
        "writer",
        "factchecker",
        "validators",
    ]

    no_reason = admin.post(
        f"/api/admin/candidates/{candidate_id}/decision",
        json={"decision": "accept", "reason": ""},
        headers=HEADERS,
    )
    assert no_reason.status_code == 422
    accepted = admin.post(
        f"/api/admin/candidates/{candidate_id}/decision",
        json={"decision": "accept", "reason": "Divi neatkarīgi avoti."},
        headers=HEADERS,
    )
    assert accepted.status_code == 200, accepted.text
    slug = accepted.json()["story_slug"]
    public = admin.get(f"/api/stories/{slug}").json()
    assert public["quotes"][0]["text"] == QUOTE
    assert {c["status"] for c in public["claims"]} == {"confirmed", "claimed"}

    correction = {
        "what_was_wrong": {"lv": "Nepareiza summa.", "en": "Wrong amount."},
        "what_changed": {"lv": "Summa izlabota.", "en": "Amount fixed."},
    }
    assert (
        admin.post(f"/api/admin/stories/{slug}/corrections", json=correction, headers=HEADERS)
    ).status_code == 201
    assert admin.get("/api/corrections").json()[0]["story_slug"] == slug

    board = admin.get("/api/admin/dashboard", headers=HEADERS).json()
    assert board["accepted"] == 1
    assert board["cost_per_published_usd"] > 0


def test_owner_edits_and_submissions_through_the_api(db: Engine, admin: TestClient) -> None:
    add_cluster(db, owners=(None, None))
    login(admin)
    outlets = admin.get("/api/admin/outlets", headers=HEADERS).json()
    outlet_id = outlets[0]["id"]
    assert outlets[0]["owner"] is None
    assert (
        admin.patch(
            f"/api/admin/outlets/{outlet_id}", json={"owner": "SIA Paraugs"}, headers=HEADERS
        )
    ).status_code == 204
    assert admin.get("/api/admin/outlets", headers=HEADERS).json()[0]["owner"] == "SIA Paraugs"

    created = admin.post(
        "/api/admin/submissions",
        json={"url": "https://a.example.lv/tilts", "note": "Svarīgi novadam."},
        headers=HEADERS,
    )
    assert created.status_code == 201
    assert created.json()["status"] == "extracting"
    bad = admin.post(
        "/api/admin/submissions", json={"url": "javascript:alert(1)", "note": "x"}, headers=HEADERS
    )
    assert bad.status_code == 422


def test_a_candidate_without_usable_sources_fails_and_says_why(
    db: Engine, budget_settings: Settings
) -> None:
    web = FakeWeb()
    web.routes.clear()  # every page answers 404
    add_cluster(db)
    newsroom = make_newsroom(budget_settings, FakeLLM(), web)
    run_scout(db, newsroom, NOW)
    advance(db, newsroom, NOW)
    with Session(db) as session:
        candidate = session.scalars(select(Candidate)).one()
        assert candidate.status == "failed"
        assert "no source text" in (candidate.error or "")
