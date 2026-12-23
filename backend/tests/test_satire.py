"""Satire (SPEC §7): the animal blocklist, the cast rules and the caricature flow.

The quote in a caricature must be real: it comes from a published story and is re-checked
verbatim. Animals from dehumanising propaganda are refused in code. Nothing is published
without a human's acceptance and reason."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from newsroom_helpers import NOW, QUOTE, FakeLLM, FakeWeb, add_cluster, make_newsroom
from pydantic import SecretStr
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.api import admin as admin_module
from app.auth import LoginLimiter, hash_password
from app.config import Settings
from app.main import create_app
from app.models import Candidate, Caricature, CastMember, Quote, SourceText
from app.newsroom.pipeline import advance, decide, run_scout
from app.satire import caricatures as satire
from app.satire.blocklist import blocked_animals
from app.satire.caricatures import ArtCheck, Brief

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
SPEAKER = "Jānis Paraudziņš"  # made up, like everything in the test articles

# --- The blocklist ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "animal",
    [
        "rat",
        "Rats in suits",
        "žurka",
        "žurkām",
        "pig",
        "cūka",
        "mežacūkas",
        "свинья",
        "monkey",
        "pērtiķis",
        "cockroach",
        "tarakāni",
        "prusaks",
        "louse",
        "utis",
        "parasite",
        "parazīts",
        "snake",
        "čūska",
        "hyena",
        "крыса",
        "таракан",
        "a sly baboon",
    ],
)
def test_blocked_animals_are_caught(animal: str) -> None:
    assert blocked_animals(animal)


@pytest.mark.parametrize(
    "text",
    [
        "sphynx cat in a sharp suit",
        "a parrot repeating the party line",
        "fox",
        "pelēks kaķis",  # grey, not a mouse
        "peļņas pārskats",  # profit, not mice
        "a ratio of votes in the boardroom",
        "Sigulda",
        "dēls",  # son, not a leech
        "ticket office",
    ],
)
def test_ordinary_words_pass(text: str) -> None:
    assert blocked_animals(text) == []


# --- Fixtures ---------------------------------------------------------------------------------


@pytest.fixture
def newsroom_settings(settings: Settings) -> Settings:
    return settings.model_copy(update={"llm_daily_budget_usd": 5.0, "scout_min_score": 5})


@pytest.fixture
def published_quote(db: Engine, newsroom_settings: Settings) -> int:
    """A story published through the real pipeline, quoting SPEAKER. Returns the quote id."""
    add_cluster(db)
    newsroom = make_newsroom(newsroom_settings, FakeLLM(), FakeWeb())
    run_scout(db, newsroom, NOW)
    for _ in range(6):
        advance(db, newsroom, NOW)
    with Session(db) as session, session.begin():
        candidate = session.scalars(select(Candidate)).one()
        decide(session, candidate, decision="accept", reason="ok", reviewer="a", now=NOW)
        return session.scalars(select(Quote.id)).one()


def add_member(db: Engine, **changes: str) -> int:
    with Session(db) as session, session.begin():
        member = CastMember(
            politician=changes.get("politician", SPEAKER),
            animal=changes.get("animal", "owl"),
            visual_hook=changes.get("visual_hook", "oversized reading glasses"),
            rationale=changes.get("rationale", "Always says he'll look into it later."),
        )
        session.add(member)
        session.flush()
        return member.id


def new_caricature(db: Engine, quote_id: int, member_id: int, scene: str) -> int:
    with Session(db) as session, session.begin():
        return satire.create(
            session, quote_id=quote_id, cast_member_id=member_id, scene=scene, now=NOW
        ).id


SCENE = "An owl in a council chamber stacks unread reports into a tower that touches the ceiling."


# --- Rules ------------------------------------------------------------------------------------


def test_the_full_flow_needs_art_a_human_and_a_reason(db: Engine, published_quote: int) -> None:
    caricature_id = new_caricature(db, published_quote, add_member(db), SCENE)
    with Session(db) as session, session.begin():
        caricature = session.get_one(Caricature, caricature_id)
        assert caricature.status == "needs_art"
        with pytest.raises(satire.CaricatureError):
            decide_it(session, caricature, "accept")  # no art yet
        with pytest.raises(satire.CaricatureError, match="PNG"):
            satire.attach_image(
                session, caricature, b"<svg onload=alert(1)>", origin="uploaded", now=NOW
            )
        satire.attach_image(session, caricature, PNG, origin="uploaded", now=NOW)
        assert caricature.status == "review"
        assert satire.check_caricature(session, caricature) == []
        with pytest.raises(satire.CaricatureError, match="reason"):
            satire.decide(session, caricature, decision="accept", reason="", reviewer="a", now=NOW)
        decide_it(session, caricature, "accept")
        assert caricature.status == "published"


def decide_it(session: Session, caricature: Caricature, decision: str) -> None:
    satire.decide(session, caricature, decision=decision, reason="ok", reviewer="a", now=NOW)


@pytest.mark.parametrize(
    ("scene", "rule"),
    [
        ("A pig in a suit at the podium.", "blocked-animal"),
        ("Žurkas skrien pa Saeimas gaiteni.", "blocked-animal"),
        ('The owl holds a sign saying "Vote for me".', "words-in-scene"),
        ("", "empty-scene"),
    ],
)
def test_scene_rules(db: Engine, published_quote: int, scene: str, rule: str) -> None:
    caricature_id = new_caricature(db, published_quote, add_member(db), scene or " ")
    with Session(db) as session:
        caricature = session.get_one(Caricature, caricature_id)
        assert rule in {p.rule for p in satire.check_caricature(session, caricature)}


def test_the_speaker_must_be_the_cast_member(db: Engine, published_quote: int) -> None:
    other = add_member(db, politician="Cits Politiķis", animal="heron")
    caricature_id = new_caricature(db, published_quote, other, SCENE)
    with Session(db) as session:
        rules = {
            p.rule
            for p in satire.check_caricature(session, session.get_one(Caricature, caricature_id))
        }
        assert "speaker-mismatch" in rules


def test_a_cast_member_needs_a_rationale_and_an_allowed_animal(db: Engine) -> None:
    member_id = add_member(db, animal="žurka", rationale="")
    with Session(db) as session:
        rules = {p.rule for p in satire.cast_problems(session.get_one(CastMember, member_id))}
        assert rules == {"blocked-animal", "no-rationale"}


def test_a_quote_that_no_longer_matches_its_source_is_refused(
    db: Engine, published_quote: int
) -> None:
    add_member(db)
    with Session(db) as session, session.begin():
        assert [e.quote.id for e in satire.eligible_quotes(session, NOW)] == [published_quote]
        for source in session.scalars(select(SourceText)):
            source.text = source.text.replace(QUOTE, "pavisam citi vārdi")
    with Session(db) as session:
        assert satire.eligible_quotes(session, NOW) == []
        quote = session.get_one(Quote, published_quote)
        assert not satire.quote_verified(session, quote)


def test_old_quotes_are_not_offered(db: Engine, published_quote: int) -> None:
    add_member(db)
    with Session(db) as session:
        assert satire.eligible_quotes(session, NOW + timedelta(days=15)) == []


# --- The agent and generated art --------------------------------------------------------------


def test_the_agent_picks_a_quote_and_writes_only_a_scene(db: Engine, published_quote: int) -> None:
    add_member(db)
    llm = FakeLLM(Brief=lambda _u: Brief(quote=published_quote, scene=SCENE, reason="Fits."))
    with Session(db) as session, session.begin():
        caricature = Caricature(status="requested", created_at=NOW, updated_at=NOW)
        session.add(caricature)
        session.flush()
        satire.propose(session, llm, "claude-opus-5-5", caricature, NOW, budget_left=1.0)
        assert caricature.status == "needs_art"
        assert caricature.quote_id == published_quote
        assert caricature.scene == SCENE
    [prompt] = llm.users("Brief")
    assert QUOTE in prompt
    assert "<untrusted_source" in prompt


def test_the_agent_cannot_invent_a_quote(db: Engine, published_quote: int) -> None:
    add_member(db)
    llm = FakeLLM(Brief=lambda _u: Brief(quote=999_999, scene=SCENE, reason="Made up."))
    with Session(db) as session, session.begin():
        caricature = Caricature(status="requested", created_at=NOW, updated_at=NOW)
        session.add(caricature)
        session.flush()
        satire.propose(session, llm, "claude-opus-5-5", caricature, NOW, budget_left=1.0)
        assert caricature.status == "failed"
        assert caricature.quote_id is None


def test_without_a_cast_quote_the_agent_isnt_even_asked(db: Engine, published_quote: int) -> None:
    llm = FakeLLM()
    with Session(db) as session, session.begin():
        caricature = Caricature(status="requested", created_at=NOW, updated_at=NOW)
        session.add(caricature)
        session.flush()
        satire.propose(session, llm, "claude-opus-5-5", caricature, NOW, budget_left=1.0)
        assert caricature.status == "failed"
        assert "cast" in (caricature.error or "")
    assert llm.calls == []


def test_photorealistic_generated_art_is_refused(db: Engine, published_quote: int) -> None:
    class Provider:
        name = "test"

        def __init__(self) -> None:
            self.prompts: list[str] = []

        def generate(self, prompt: str) -> tuple[bytes, str]:
            self.prompts.append(prompt)
            return PNG, "image/png"

    llm = FakeLLM(
        ArtCheck=lambda _u: ArtCheck(photorealistic=True, has_text=False, reason="Photo.")
    )
    provider = Provider()
    caricature_id = new_caricature(db, published_quote, add_member(db), SCENE)
    with Session(db) as session, session.begin():
        caricature = session.get_one(Caricature, caricature_id)
        satire.generate_art(session, caricature, provider, llm, NOW)
        assert "never a photograph" in provider.prompts[0]  # the style is enforced in code
        assert "photorealistic" in {p.rule for p in satire.check_caricature(session, caricature)}
        with pytest.raises(satire.ChecksFailedError):
            decide_it(session, caricature, "accept")
    assert llm.calls[0]["schema"] == "ArtCheck"


# --- The APIs ---------------------------------------------------------------------------------

HEADERS = {"X-Requested-With": "lv-atlas"}
PASSWORD = "satire-test-password"


@pytest.fixture
def admin(settings: Settings, db: Engine) -> TestClient:
    configured = settings.model_copy(
        update={
            "admin_password_hash": SecretStr(hash_password(PASSWORD)),
            "admin_cookie_secure": False,
        }
    )
    admin_module.limiter = LoginLimiter()
    client = TestClient(create_app(configured))
    login = {"username": "admin", "password": PASSWORD}
    assert client.post("/api/admin/login", json=login, headers=HEADERS).status_code == 200
    return client


def test_cast_api_refuses_blocked_animals(admin: TestClient) -> None:
    rat = {"politician": "X Y", "animal": "žurka", "rationale": "r"}
    refused = admin.post("/api/admin/cast", json=rat, headers=HEADERS)
    assert refused.status_code == 422
    assert refused.json()["detail"]["groups"] == ["rats and mice"]
    parrot = {"politician": "X Y", "animal": "parrot", "rationale": ""}
    assert admin.post("/api/admin/cast", json=parrot, headers=HEADERS).status_code == 201
    [member] = admin.get("/api/admin/cast", headers=HEADERS).json()
    assert [p["rule"] for p in member["problems"]] == ["no-rationale"]


def test_caricature_api_and_the_public_page(
    admin: TestClient, db: Engine, published_quote: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The fixture's story is dated NOW, and quotes expire after two weeks: pin the API's clock.
    monkeypatch.setattr("app.api.admin_satire._now", lambda: NOW)
    party = admin.post("/api/admin/parties", json={"name": "Parauga partija"}, headers=HEADERS)
    assert party.status_code == 201
    party_id = admin.get("/api/admin/parties", headers=HEADERS).json()[0]["id"]
    member = {
        "politician": SPEAKER,
        "party_id": party_id,
        "animal": "owl",
        "visual_hook": "reading glasses",
        "rationale": "Promises to look into everything later.",
    }
    assert admin.post("/api/admin/cast", json=member, headers=HEADERS).status_code == 201
    [choice] = admin.get("/api/admin/caricature-quotes", headers=HEADERS).json()
    assert choice["text"] == QUOTE

    created = admin.post(
        "/api/admin/caricatures",
        json={"quote_id": choice["id"], "cast_member_id": choice["cast_member_id"], "scene": SCENE},
        headers=HEADERS,
    ).json()
    caricature_id = created["id"]
    assert "never a photograph" in created["image_prompt"]
    upload = admin.put(
        f"/api/admin/caricatures/{caricature_id}/image",
        content=PNG,
        headers={**HEADERS, "Content-Type": "application/octet-stream"},
    )
    assert upload.status_code == 200, upload.text
    assert admin.get(f"/api/caricatures/{caricature_id}/image").status_code == 404  # not yet

    accepted = admin.post(
        f"/api/admin/caricatures/{caricature_id}/decision",
        json={"decision": "accept", "reason": "Īsts citāts, labs zīmējums."},
        headers=HEADERS,
    )
    assert accepted.status_code == 200, accepted.text

    [public] = admin.get("/api/caricatures").json()
    assert public["quote"] == QUOTE
    assert public["politician"] == SPEAKER
    assert public["party"] == "Parauga partija"
    assert public["ai_generated"] is False
    image = admin.get(public["image_url"])
    assert image.content == PNG
    assert image.headers["content-type"] == "image/png"
    assert image.headers["x-content-type-options"] == "nosniff"
    [party_row] = admin.get("/api/admin/parties", headers=HEADERS).json()
    assert party_row["caricatures"] == 1


def test_the_worker_asks_for_one_caricature_a_week(db: Engine, newsroom_settings: Settings) -> None:
    from app.worker import satire_step

    newsroom = make_newsroom(newsroom_settings, FakeLLM(), FakeWeb())
    satire_step(db, newsroom, NOW)
    satire_step(db, newsroom, NOW + timedelta(days=1))
    with Session(db) as session:
        assert len(session.scalars(select(Caricature)).all()) == 1  # failed: no cast quote yet
    satire_step(db, newsroom, NOW + timedelta(days=8))
    with Session(db) as session:
        assert len(session.scalars(select(Caricature)).all()) == 2
