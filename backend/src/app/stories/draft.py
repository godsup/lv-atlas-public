"""A story as it is written, before it is stored.

Hand-written seed stories use this format now; the writer agent will produce it in M4. Sources
and claims are referenced by short keys inside the bundle, so a story can be checked before any
database ids exist.
"""

from datetime import date
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, HttpUrl, StringConstraints

type Localized = dict[str, str]
Key = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]*$", max_length=80)]
Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=120)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class OutletDraft(_Strict):
    key: Key
    name: str = Field(max_length=200)
    url: HttpUrl
    # None: not verified yet. Such an outlet never counts as an independent source.
    owner: str | None = Field(default=None, max_length=200)
    language: str = Field(max_length=8)
    leaning_note: Localized | None = None


class SourceDraft(_Strict):
    key: Key
    url: HttpUrl  # http(s) only, so no javascript: links can reach the page
    title: str = Field(max_length=500)
    kind: Literal["article", "primary_document", "statement"]
    outlet: Key | None = None
    publisher: str | None = Field(default=None, max_length=200)
    published_on: date | None = None


class PointLocation(_Strict):
    type: Literal["Point"]
    coordinates: tuple[float, float]


class PolygonLocation(_Strict):
    type: Literal["Polygon"]
    coordinates: list[list[tuple[float, float]]]


Location = Annotated[PointLocation | PolygonLocation, Field(discriminator="type")]


class ClaimDraft(_Strict):
    key: Key
    text: Localized
    status: Literal["confirmed", "claimed"]
    sources: list[Key]


class SentenceDraft(_Strict):
    text: Localized
    claims: list[Key]


class QuoteDraft(_Strict):
    speaker: str = Field(max_length=200)
    speaker_role: Localized | None = None
    text: str  # verbatim, in the language it was said in
    language: str = Field(max_length=8)
    translation: Localized | None = None
    source: Key


class PictureDraft(_Strict):
    kind: Literal["criticism", "response", "documents"]
    text: Localized
    sources: list[Key]


class CoverageDraft(_Strict):
    source: Key
    framing: Localized


class CorrectionDraft(_Strict):
    corrected_at: AwareDatetime
    what_was_wrong: Localized
    what_changed: Localized


class StoryDraft(_Strict):
    slug: Slug
    is_sample: bool = False
    status: Literal["draft", "published"] = "draft"
    published_at: AwareDatetime | None = None
    updated_at: AwareDatetime | None = None
    headline: Localized
    place_name: Localized
    location: Location
    sentences: list[SentenceDraft]
    claims: list[ClaimDraft]
    quotes: list[QuoteDraft] = []
    picture: list[PictureDraft] = []
    coverage: list[CoverageDraft] = []
    corrections: list[CorrectionDraft] = []


class Bundle(_Strict):
    """Outlets, sources and the stories that cite them."""

    outlets: list[OutletDraft] = []
    sources: list[SourceDraft] = []
    stories: list[StoryDraft] = []
