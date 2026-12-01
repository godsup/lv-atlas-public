"""The hard story rules (SPEC §5), including the ways a story could try to slip past them."""

from typing import Any

import pytest

from app.seed import load_sample_bundle
from app.stories.draft import Bundle, OutletDraft, SourceDraft, StoryDraft
from app.stories.rules import check_story
from app.stories.store import check_bundle

LV_EN = {"lv": "teksts", "en": "text"}

OUTLETS = [
    {
        "key": "a",
        "name": "A",
        "url": "https://a.example.com/",
        "owner": "Owner A",
        "language": "lv",
    },
    {
        "key": "b",
        "name": "B",
        "url": "https://b.example.com/",
        "owner": "Owner B",
        "language": "lv",
    },
    # Different name, same owner as A: not independent of it.
    {
        "key": "a2",
        "name": "A2",
        "url": "https://a2.example.com/",
        "owner": "owner a",
        "language": "ru",
    },
]
SOURCES = [
    {
        "key": "art-a",
        "url": "https://a.example.com/1",
        "title": "A1",
        "kind": "article",
        "outlet": "a",
    },
    {
        "key": "art-b",
        "url": "https://b.example.com/1",
        "title": "B1",
        "kind": "article",
        "outlet": "b",
    },
    {
        "key": "art-a2",
        "url": "https://a2.example.com/1",
        "title": "A2",
        "kind": "article",
        "outlet": "a2",
    },
    {"key": "doc", "url": "https://gov.example.org/d", "title": "Doc", "kind": "primary_document"},
    {"key": "stmt", "url": "https://party.example.org/s", "title": "S", "kind": "statement"},
    {"key": "stmt2", "url": "https://party2.example.org/s", "title": "S2", "kind": "statement"},
]


def story(**changes: Any) -> dict[str, Any]:
    """A story that passes every rule; tests break one thing at a time."""
    base: dict[str, Any] = {
        "slug": "test-story",
        "status": "published",
        "published_at": "2026-11-30T10:00:00+02:00",
        "headline": LV_EN,
        "place_name": LV_EN,
        "location": {"type": "Point", "coordinates": [24.1, 56.9]},
        "sentences": [{"text": LV_EN, "claims": ["c1"]}],
        "claims": [{"key": "c1", "text": LV_EN, "status": "confirmed", "sources": ["doc"]}],
        "quotes": [{"speaker": "X", "text": "Citāts.", "language": "lv", "source": "stmt"}],
        "coverage": [
            {"source": "art-a", "framing": LV_EN},
            {"source": "art-b", "framing": LV_EN},
        ],
    }
    base.update(changes)
    return base


def rules_broken(data: dict[str, Any]) -> set[str]:
    draft = StoryDraft.model_validate(data)
    sources = {s["key"]: SourceDraft.model_validate(s) for s in SOURCES}
    outlets = {o["key"]: OutletDraft.model_validate(o) for o in OUTLETS}
    return {problem.rule for problem in check_story(draft, sources, outlets)}


def claim(status: str, sources: list[str]) -> list[dict[str, Any]]:
    return [{"key": "c1", "text": LV_EN, "status": status, "sources": sources}]


def test_a_well_formed_story_passes() -> None:
    assert rules_broken(story()) == set()


@pytest.mark.parametrize(
    "sources",
    [["doc"], ["art-a", "art-b"], ["stmt", "doc"]],
    ids=["primary document", "two independent outlets", "statement plus document"],
)
def test_confirmed_with_enough_support(sources: list[str]) -> None:
    assert rules_broken(story(claims=claim("confirmed", sources))) == set()


@pytest.mark.parametrize(
    "sources",
    [["art-a"], ["art-a", "art-a2"], ["stmt", "stmt2"], ["stmt", "art-a"]],
    ids=[
        "single source",
        "two outlets, one owner",
        "two interested statements",
        "statement plus one outlet",
    ],
)
def test_confirmed_needs_a_document_or_independent_outlets(sources: list[str]) -> None:
    assert "confirmed-without-support" in rules_broken(story(claims=claim("confirmed", sources)))


def test_a_single_source_may_be_claimed() -> None:
    assert rules_broken(story(claims=claim("claimed", ["stmt"]))) == set()


def test_every_claim_needs_a_source() -> None:
    assert "claim-without-source" in rules_broken(story(claims=claim("claimed", [])))


def test_an_unsourced_sentence_is_rejected() -> None:
    sentences = [{"text": LV_EN, "claims": ["c1"]}, {"text": LV_EN, "claims": []}]
    assert rules_broken(story(sentences=sentences)) == {"unsourced-sentence"}


def test_a_sentence_cannot_cite_a_made_up_claim() -> None:
    sentences = [{"text": LV_EN, "claims": ["nope"]}]
    assert "unknown-claim" in rules_broken(story(sentences=sentences))


def test_an_empty_core_is_rejected() -> None:
    assert "empty-core" in rules_broken(story(sentences=[]))


def test_a_quote_needs_a_known_source() -> None:
    quotes = [{"speaker": "X", "text": "Citāts.", "language": "lv", "source": "invented"}]
    assert "unknown-source" in rules_broken(story(quotes=quotes))


def test_a_claim_cannot_cite_an_unknown_source() -> None:
    assert "unknown-source" in rules_broken(story(claims=claim("claimed", ["invented"])))


def test_text_is_needed_in_latvian_and_english() -> None:
    assert "missing-language" in rules_broken(story(headline={"lv": "Virsraksts"}))
    assert "missing-language" in rules_broken(story(headline={"lv": "Virsraksts", "en": "  "}))


@pytest.mark.parametrize("count", [0, 1, 4])
def test_coverage_needs_two_or_three_outlets(count: int) -> None:
    keys = ["art-a", "art-b", "art-a2", "art-a"][:count]
    coverage = [{"source": key, "framing": LV_EN} for key in keys]
    assert "coverage-count" in rules_broken(story(coverage=coverage))


def test_coverage_links_must_be_outlet_articles() -> None:
    coverage = [{"source": "art-a", "framing": LV_EN}, {"source": "doc", "framing": LV_EN}]
    assert "coverage-not-article" in rules_broken(story(coverage=coverage))


def test_coverage_lists_each_outlet_once() -> None:
    coverage = [{"source": "art-a", "framing": LV_EN}, {"source": "art-a", "framing": LV_EN}]
    assert "coverage-same-outlet" in rules_broken(story(coverage=coverage))


def test_the_full_picture_needs_all_three_parts() -> None:
    picture = [{"kind": "criticism", "text": LV_EN, "sources": ["stmt"]}]
    assert "incomplete-picture" in rules_broken(story(picture=picture))
    complete = [
        {"kind": "criticism", "text": LV_EN, "sources": ["stmt"]},
        {"kind": "response", "text": LV_EN, "sources": ["stmt2"]},
        {"kind": "documents", "text": LV_EN, "sources": ["doc"]},
    ]
    assert rules_broken(story(picture=complete)) == set()


def test_a_location_must_be_on_earth() -> None:
    off = {"type": "Point", "coordinates": [24.1, 156.9]}
    assert "bad-location" in rules_broken(story(location=off))
    open_ring = {"type": "Polygon", "coordinates": [[[21, 56], [22, 56], [22, 57], [21, 57]]]}
    assert "bad-location" in rules_broken(story(location=open_ring))


def test_links_must_be_web_addresses() -> None:
    """No javascript: or data: links can reach a story page."""
    with pytest.raises(ValueError, match="URL scheme"):
        SourceDraft.model_validate({**SOURCES[0], "url": "javascript:alert(1)"})


def test_articles_must_name_a_known_outlet() -> None:
    bundle = Bundle.model_validate(
        {
            "outlets": OUTLETS,
            "sources": [*SOURCES, {**SOURCES[0], "key": "orphan", "outlet": "ghost"}],
        }
    )
    assert {problem.rule for _, problem in check_bundle(bundle)} == {"article-without-outlet"}


def test_the_sample_stories_pass_every_rule() -> None:
    bundle = load_sample_bundle()
    assert check_bundle(bundle) == []
    assert bundle.stories
    assert all(story.is_sample for story in bundle.stories)


def test_outlets_without_a_verified_owner_never_confirm() -> None:
    """Registry outlets start without an owner: they might share one with the other outlet."""
    outlets = {o["key"]: OutletDraft.model_validate(o) for o in OUTLETS}
    outlets["u"] = OutletDraft(
        key="u",
        name="U",
        url="https://u.example.com/",
        language="lv",
    )
    outlets["u2"] = OutletDraft(
        key="u2",
        name="U2",
        url="https://u2.example.com/",
        owner="  ",
        language="lv",
    )
    sources = {s["key"]: SourceDraft.model_validate(s) for s in SOURCES}
    for key, outlet in (("art-u", "u"), ("art-u2", "u2")):
        sources[key] = SourceDraft(
            key=key,
            url=f"https://{outlet}.example.com/1",
            title=key,
            kind="article",
            outlet=outlet,
        )
    for cited in (["art-a", "art-u"], ["art-u", "art-u2"]):
        draft = StoryDraft.model_validate(story(claims=claim("confirmed", cited)))
        rules = {problem.rule for problem in check_story(draft, sources, outlets)}
        assert "confirmed-without-support" in rules
