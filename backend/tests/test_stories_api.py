"""The public story API, against the real database, with the sample stories loaded."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.models import Source, Story
from app.seed import load_sample_bundle
from app.stories.draft import Bundle
from app.stories.store import StoryRuleError, save_bundle

SAMPLE_WITH_EVERYTHING = "paraugs-skolu-apvienosana"
SAMPLE_AREA = "paraugs-kapu-stiprinasana"


@pytest.fixture
def samples(db: Engine) -> Bundle:
    bundle = load_sample_bundle()
    with Session(db) as session, session.begin():
        save_bundle(session, bundle)
    return bundle


def test_lists_published_stories_newest_first(client: TestClient, samples: Bundle) -> None:
    response = client.get("/api/stories")
    assert response.status_code == 200
    stories = response.json()
    assert [s["slug"] for s in stories] == [
        s.slug for s in sorted(samples.stories, key=lambda s: s.published_at or 0, reverse=True)
    ]
    first = stories[0]
    assert set(first["headline"]) == {"lv", "en"}
    assert first["is_sample"] is True


def test_points_and_areas_both_get_a_pin(client: TestClient, samples: Bundle) -> None:
    stories = {s["slug"]: s for s in client.get("/api/stories").json()}
    point = stories[SAMPLE_WITH_EVERYTHING]
    assert point["pin"] == [25.27, 57.31]
    assert point["area"] is None

    area = stories[SAMPLE_AREA]
    assert area["area"]["type"] == "Polygon"
    longitude, latitude = area["pin"]
    assert 21.0 <= longitude <= 21.3
    assert 56.55 <= latitude <= 57.05


def test_full_story(client: TestClient, samples: Bundle) -> None:
    story = client.get(f"/api/stories/{SAMPLE_WITH_EVERYTHING}").json()

    claims = {claim["id"]: claim for claim in story["claims"]}
    source_ids = {source["id"] for source in story["sources"]}
    # Every sentence points at real claims, and every claim at listed sources.
    for sentence in story["sentences"]:
        assert sentence["claim_ids"]
        assert all(claim_id in claims for claim_id in sentence["claim_ids"])
    for claim in claims.values():
        assert set(claim["source_ids"]) <= source_ids
    for quote in story["quotes"]:
        assert quote["source_id"] in source_ids
    for item in story["coverage"]:
        assert item["source_id"] in source_ids
        assert item["outlet"]

    # A sentence is only as strong as its weakest claim.
    statuses = [sentence["status"] for sentence in story["sentences"]]
    assert statuses == ["confirmed", "confirmed", "claimed", "claimed"]

    assert [item["kind"] for item in story["picture"]] == ["criticism", "response", "documents"]
    assert story["corrected"] is True
    assert len(story["corrections"]) == 1


def test_sources_are_listed_once_in_citation_order(client: TestClient, samples: Bundle) -> None:
    story = client.get(f"/api/stories/{SAMPLE_WITH_EVERYTHING}").json()
    urls = [source["url"] for source in story["sources"]]
    assert len(urls) == len(set(urls))
    assert urls[0] == "https://dome.example.org/lemumi/2026-11-12-skolu-tikls"


def test_unknown_story_is_404(client: TestClient, samples: Bundle) -> None:
    assert client.get("/api/stories/nav-tada").status_code == 404


def test_drafts_are_never_public(client: TestClient, db: Engine, samples: Bundle) -> None:
    with Session(db) as session, session.begin():
        story = session.scalars(select(Story).where(Story.slug == SAMPLE_WITH_EVERYTHING)).one()
        story.status = "draft"

    assert SAMPLE_WITH_EVERYTHING not in {s["slug"] for s in client.get("/api/stories").json()}
    assert client.get(f"/api/stories/{SAMPLE_WITH_EVERYTHING}").status_code == 404
    assert client.get("/api/corrections").json() == []


def test_corrections_page(client: TestClient, samples: Bundle) -> None:
    corrections = client.get("/api/corrections").json()
    assert len(corrections) == 1
    entry = corrections[0]
    assert entry["story_slug"] == SAMPLE_WITH_EVERYTHING
    assert set(entry["what_was_wrong"]) == {"lv", "en"}
    assert set(entry["story_headline"]) == {"lv", "en"}


def test_loading_twice_replaces_rather_than_duplicates(db: Engine, samples: Bundle) -> None:
    with Session(db) as session, session.begin():
        save_bundle(session, samples)
    with Session(db) as session:
        assert session.scalar(select(func.count()).select_from(Story)) == len(samples.stories)
        assert session.scalar(select(func.count()).select_from(Source)) == len(samples.sources)


def test_a_rule_breaking_bundle_stores_nothing(db: Engine) -> None:
    data: dict[str, Any] = load_sample_bundle().model_dump(mode="json")
    data["stories"][0]["claims"][2]["status"] = "confirmed"  # a single interested source
    bundle = Bundle.model_validate(data)

    with Session(db) as session, pytest.raises(StoryRuleError, match="confirmed-without-support"):
        save_bundle(session, bundle)
    with Session(db) as session:
        assert session.scalar(select(func.count()).select_from(Story)) == 0
