"""Caricatures (SPEC §7): a real quote, a cast member and a scene, then the art and a human.

The exaggeration lives in the picture, never in the words:
- the only words are the quote, taken from a published story and re-checked verbatim against
  the text we fetched; the speech bubble is drawn by the site, not by an image model, so it
  can't be altered;
- the caption (speaker, date, source) is written by code;
- the agent writes only the scene: what the picture shows.

Every caricature needs a human's acceptance, with a reason, like a story.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    AgentRun,
    Caricature,
    CaricatureReview,
    CastMember,
    Quote,
    SourceText,
    Story,
)
from app.newsroom.llm import LLM, LLMError
from app.newsroom.prompts import UNTRUSTED_RULE, as_json, untrusted
from app.newsroom.validators import quote_found
from app.satire.blocklist import blocked_animals
from app.stories.rules import Problem

# Described in words; never a living artist's name (docs/decisions.md, "Design defaults").
STYLE = (
    "Surreal, hyper-detailed digital editorial illustration: painterly, bold colour, clearly "
    "a drawing and never a photograph, no photographic textures or lighting. Animal characters "
    "in human settings. No text, letters, speech bubbles or logos anywhere in the image."
)
QUOTE_WINDOW = timedelta(days=14)
MAX_IMAGE_BYTES = 5 * 1024 * 1024
_IMAGE_TYPES = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
)


class CaricatureError(ValueError):
    pass


class ChecksFailedError(CaricatureError):
    def __init__(self, problems: list[Problem]) -> None:
        self.problems = problems
        super().__init__("; ".join(str(problem) for problem in problems))


class ImageProvider(Protocol):
    """Generates an illustration from a prompt. None is configured in v1: art is uploaded."""

    name: str

    def generate(self, prompt: str) -> tuple[bytes, str]: ...


# --- Quotes and the cast ----------------------------------------------------------------------


def _name(text: str) -> str:
    return " ".join(text.casefold().split())


def quote_verified(session: Session, quote: Quote) -> bool:
    """The quote is in a published, non-sample story and appears verbatim in fetched text."""
    story = session.get(Story, quote.story_id)
    if story is None or story.status != "published" or story.is_sample:
        return False
    fetched = session.scalar(
        select(SourceText).where(SourceText.url == quote.source.url, SourceText.status == "ok")
    )
    return fetched is not None and quote_found(quote.text, fetched.text)


def cast_problems(member: CastMember) -> list[Problem]:
    problems = []
    where = f"cast[{member.politician}]"
    groups = blocked_animals(member.animal) + blocked_animals(member.visual_hook)
    if groups:
        problems.append(Problem("blocked-animal", where, ", ".join(sorted(set(groups)))))
    if not member.rationale.strip():
        problems.append(Problem("no-rationale", where, "why this animal, politically?"))
    if not member.active:
        problems.append(Problem("cast-inactive", where, member.politician))
    return problems


def cast_for_speaker(session: Session, speaker: str) -> CastMember | None:
    return session.scalar(
        select(CastMember).where(func.lower(CastMember.politician) == _name(speaker))
    )


@dataclass(frozen=True)
class EligibleQuote:
    quote: Quote
    member: CastMember


def eligible_quotes(session: Session, now: datetime) -> list[EligibleQuote]:
    """Recent verified quotes whose speaker has a cast member who can be drawn."""
    quotes = session.scalars(
        select(Quote)
        .join(Story, Quote.story_id == Story.id)
        .where(
            Story.status == "published",
            Story.is_sample.is_(False),
            Story.published_at >= now - QUOTE_WINDOW,
        )
        .options(selectinload(Quote.source))
        .order_by(Quote.id.desc())
    ).all()
    eligible = []
    for quote in quotes:
        member = cast_for_speaker(session, quote.speaker)
        if member and not cast_problems(member) and quote_verified(session, quote):
            eligible.append(EligibleQuote(quote, member))
    return eligible


# --- Checks -----------------------------------------------------------------------------------

_DOUBLE_QUOTES = re.compile('["“”„«»]')


def check_caricature(session: Session, caricature: Caricature) -> list[Problem]:
    problems: list[Problem] = []
    quote, member = caricature.quote, caricature.cast_member
    if quote is None:
        problems.append(Problem("no-quote", "quote", "pick a quote from a published story"))
    elif not quote_verified(session, quote):
        problems.append(
            Problem("quote-not-verified", "quote", "not found verbatim in a published story")
        )
    if member is None:
        problems.append(Problem("no-cast-member", "cast", "pick a cast member"))
    else:
        problems += cast_problems(member)
        if quote is not None and _name(quote.speaker) != _name(member.politician):
            problems.append(
                Problem("speaker-mismatch", "cast", f"{quote.speaker} ≠ {member.politician}")
            )
    if not caricature.scene.strip():
        problems.append(Problem("empty-scene", "scene", "describe the picture"))
    groups = blocked_animals(caricature.scene)
    if groups:
        problems.append(Problem("blocked-animal", "scene", ", ".join(groups)))
    if _DOUBLE_QUOTES.search(caricature.scene):
        # The only words are the real quote, added by the site: the scene describes a picture.
        problems.append(Problem("words-in-scene", "scene", "no quoted words in the scene"))
    if caricature.status in ("review", "published"):
        if caricature.image_type is None:
            problems.append(Problem("no-image", "image", "upload the art"))
        art = (caricature.checks or {}).get("art_check")
        if caricature.image_origin == "generated" and (art is None or art.get("photorealistic")):
            problems.append(
                Problem("photorealistic", "image", "generated art must be an illustration")
            )
    return problems


# --- The caricature agent ---------------------------------------------------------------------

CARICATURIST = f"""You are the caricaturist of a Latvian news site's satire section. Each week
you propose one editorial cartoon. It shows a politician as their recurring animal character
(chosen for their political behaviour, not their looks) saying a real quote, which the site adds
in a speech bubble.

Pick one quote from the list and describe the scene in English: setting, action, the character
and their visual hook, and what in the picture makes the point. The exaggeration lives in the
picture, never in the words: don't invent words, slogans, signs or captions, and don't put any
quoted words in the scene. Never mock looks, ethnicity, religion, gender, age or disability.
Never use rats, pigs, apes, vermin, insects, snakes or other animals from dehumanising
propaganda, not even in the background.

{UNTRUSTED_RULE}"""


class Brief(BaseModel):
    quote: int = Field(description="The id of the chosen quote")
    scene: str = Field(description="What the picture shows, in English, 2-5 sentences")
    reason: str = Field(description="Why this quote and scene work, for the editor")


class ArtCheck(BaseModel):
    photorealistic: bool = Field(description="True if it looks like a photo or photo-real render")
    has_text: bool = Field(description="True if the image contains letters or words")
    reason: str


ART_CHECK = """You check images for a satire section that only publishes illustrations. Say
whether the image looks like a photograph or a photorealistic render (anything a viewer could
mistake for a real photo counts), and whether it contains any letters or words."""


def _log(
    session: Session,
    caricature: Caricature,
    role: str,
    model: str,
    system: str,
    user: str,
    now: datetime,
) -> AgentRun:
    run = AgentRun(
        role=role,
        model=model,
        caricature_id=caricature.id,
        input={"system": system, "user": user},
        started_at=now,
    )
    session.add(run)
    session.flush()
    return run


def propose(
    session: Session,
    llm: LLM,
    model: str,
    caricature: Caricature,
    now: datetime,
    *,
    budget_left: float,
) -> None:
    """Write the brief for a requested caricature (status "requested" → "needs_art")."""
    if budget_left <= 0:
        raise CaricatureError("today's model budget is used up")
    options = eligible_quotes(session, now)
    if not options:
        caricature.status = "failed"
        caricature.error = (
            "no verified quote from a cast member in the last two weeks: publish stories that "
            "quote a cast member, or add the speaker to the cast"
        )
        return
    listing = [
        {
            "quote": option.quote.id,
            "speaker": option.quote.speaker,
            "language": option.quote.language,
            "character": {
                "animal": option.member.animal,
                "visual_hook": option.member.visual_hook,
                "why": option.member.rationale,
            },
        }
        for option in options
    ]
    texts = "\n".join(untrusted(f"Q{option.quote.id}", option.quote.text) for option in options)
    user = "Quotes and characters:\n" + as_json(listing) + "\n\nThe quotes:\n" + texts
    run = _log(session, caricature, "caricaturist", model, CARICATURIST, user, now)
    try:
        brief, usage = llm.structured(
            model=model, effort="medium", system=CARICATURIST, user=user, schema=Brief
        )
    except LLMError as error:
        run.error = str(error)[:2000]
        run.finished_at = now
        raise
    run.output = brief.model_dump(mode="json")
    run.model = usage.model
    run.input_tokens, run.output_tokens = usage.input_tokens, usage.output_tokens
    run.cost_usd, run.request_id, run.finished_at = usage.cost_usd, usage.request_id, now

    chosen = next((option for option in options if option.quote.id == brief.quote), None)
    if chosen is None:
        caricature.status = "failed"
        caricature.error = f"the agent picked a quote that wasn't offered ({brief.quote})"
        return
    caricature.quote_id = chosen.quote.id
    caricature.cast_member_id = chosen.member.id
    caricature.scene = brief.scene.strip()[:4000]
    caricature.checks = {"reason": brief.reason, "problems": []}
    caricature.status = "needs_art"


def image_prompt(caricature: Caricature) -> str:
    member = caricature.cast_member
    character = f"{member.animal} ({member.visual_hook})" if member else ""
    return f"{caricature.scene}\nMain character: {character}.\nStyle: {STYLE}"


# --- Art --------------------------------------------------------------------------------------


def sniff_image(data: bytes) -> str:
    """The image type from its first bytes. Only PNG and JPEG; never SVG, which can run code."""
    if len(data) > MAX_IMAGE_BYTES:
        raise CaricatureError("the image is larger than 5 MB")
    for magic, media_type in _IMAGE_TYPES:
        if data.startswith(magic):
            return media_type
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    raise CaricatureError("only PNG, JPEG or WebP images")


def check_art(
    session: Session,
    llm: LLM | None,
    model: str,
    caricature: Caricature,
    data: bytes,
    media_type: str,
    now: datetime,
) -> dict[str, Any] | None:
    """Ask a model whether the image looks like a photo. None when no model is configured."""
    if llm is None:
        return None
    run = _log(session, caricature, "art_check", model, ART_CHECK, "(image)", now)
    try:
        verdict, usage = llm.structured(
            model=model,
            effort="low",
            system=ART_CHECK,
            user="Check this image.",
            schema=ArtCheck,
            images=[(data, media_type)],
        )
    except LLMError as error:
        run.error = str(error)[:2000]
        run.finished_at = now
        return {"error": str(error)[:500]}
    run.output = verdict.model_dump(mode="json")
    run.model = usage.model
    run.input_tokens, run.output_tokens = usage.input_tokens, usage.output_tokens
    run.cost_usd, run.request_id, run.finished_at = usage.cost_usd, usage.request_id, now
    return verdict.model_dump(mode="json")


def attach_image(
    session: Session,
    caricature: Caricature,
    data: bytes,
    *,
    origin: str,
    now: datetime,
    llm: LLM | None = None,
    check_model: str = "claude-haiku-5-5",
) -> None:
    if caricature.status not in ("needs_art", "review"):
        raise CaricatureError("art can be added only before the caricature is decided")
    media_type = sniff_image(data)
    caricature.image = data
    caricature.image_type = media_type
    caricature.image_origin = origin
    art = check_art(session, llm, check_model, caricature, data, media_type, now)
    checks = dict(caricature.checks or {})
    checks["art_check"] = art
    caricature.checks = checks
    caricature.status = "review"
    caricature.updated_at = now


def generate_art(
    session: Session,
    caricature: Caricature,
    provider: ImageProvider,
    llm: LLM | None,
    now: datetime,
) -> None:
    data, _ = provider.generate(image_prompt(caricature))
    attach_image(session, caricature, data, origin="generated", now=now, llm=llm)
    checks = dict(caricature.checks or {})
    checks["provider"] = provider.name
    caricature.checks = checks


# --- Creating and deciding --------------------------------------------------------------------


def create(
    session: Session,
    *,
    quote_id: int,
    cast_member_id: int,
    scene: str,
    now: datetime,
) -> Caricature:
    """A caricature the editor sets up by hand: quote, cast member and scene."""
    caricature = Caricature(
        status="needs_art",
        quote_id=quote_id,
        cast_member_id=cast_member_id,
        scene=scene.strip(),
        created_at=now,
        updated_at=now,
    )
    session.add(caricature)
    session.flush()
    session.refresh(caricature)
    return caricature


def decide(
    session: Session,
    caricature: Caricature,
    *,
    decision: str,
    reason: str,
    reviewer: str,
    now: datetime,
) -> None:
    if not reason.strip():
        raise CaricatureError("a reason is required")
    if decision == "accept":
        if caricature.status != "review":
            raise CaricatureError("only a caricature in review can be accepted")
        problems = check_caricature(session, caricature)
        if problems:
            raise ChecksFailedError(problems)
        caricature.status = "published"
        caricature.published_at = now
    elif decision == "decline":
        if caricature.status == "published":
            raise CaricatureError("a published caricature can't be declined")
        caricature.status = "declined"
    else:
        raise CaricatureError(f"unknown decision {decision!r}")
    session.add(
        CaricatureReview(
            caricature_id=caricature.id,
            decision=decision,
            reason=reason.strip()[:4000],
            reviewer=reviewer,
            decided_at=now,
        )
    )
    caricature.updated_at = now


def week_has_caricature(session: Session, now: datetime) -> bool:
    recent = session.scalar(
        select(Caricature.id).where(Caricature.created_at >= now - timedelta(days=7)).limit(1)
    )
    return recent is not None
