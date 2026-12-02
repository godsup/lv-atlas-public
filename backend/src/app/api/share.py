"""Link previews and the sitemap.

Share bots (Facebook, X, Slack, WhatsApp, Telegram, Discord, LinkedIn...) don't run JavaScript,
so Caddy sends them here instead of to the single-page app (see frontend/Caddyfile). They get a
small HTML page with OpenGraph and Twitter card tags, and a card image. People always get the
app. The content is the same headline and summary the app shows; only the format differs.
"""

import html
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.stories import SessionDep
from app.config import Settings
from app.models import Caricature, CastMember, Story
from app.share.cards import cached_card

router = APIRouter(tags=["share"])

SITE_NAME = "lv-atlas"
SITE_TAGLINE = "Ziņas kartē. Katram apgalvojumam redzams avots."
SITE_TAGLINE_EN = "News on a map. Every claim shows its source."
AI_LABEL = "Sagatavots ar MI palīdzību, pārbaudījis cilvēks"
SAMPLE_LABEL = "Paraugs"
DESCRIPTION_LIMIT = 220


def site_url(request: Request) -> str:
    settings: Settings = request.app.state.settings
    if settings.public_site_url:
        return settings.public_site_url.rstrip("/")
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or "localhost"
    return f"{proto}://{host}"


SiteUrl = Annotated[str, Depends(site_url)]


def _date(value: datetime | None) -> str:
    return value.strftime("%d.%m.%Y") if value else ""


def _shorten(text: str, limit: int = DESCRIPTION_LIMIT) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def page(
    *,
    title: str,
    description: str,
    url: str,
    image: str,
    kind: str = "website",
    published: datetime | None = None,
    modified: datetime | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    e = html.escape
    tags = [
        f'<meta property="og:type" content="{e(kind)}">',
        f'<meta property="og:site_name" content="{SITE_NAME}">',
        f'<meta property="og:title" content="{e(title)}">',
        f'<meta property="og:description" content="{e(description)}">',
        f'<meta property="og:url" content="{e(url)}">',
        f'<meta property="og:image" content="{e(image)}">',
        '<meta property="og:locale" content="lv_LV">',
        '<meta property="og:locale:alternate" content="en_GB">',
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:title" content="{e(title)}">',
        f'<meta name="twitter:description" content="{e(description)}">',
        f'<meta name="twitter:image" content="{e(image)}">',
    ]
    if image.endswith(".png"):
        tags += ['<meta property="og:image:width" content="1200">',
                 '<meta property="og:image:height" content="630">']  # fmt: skip
    if published:
        tags.append(f'<meta property="article:published_time" content="{published.isoformat()}">')
    if modified:
        tags.append(f'<meta property="article:modified_time" content="{modified.isoformat()}">')
    body = f"""<!doctype html>
<html lang="lv">
<head>
<meta charset="utf-8">
<title>{e(title)} · {SITE_NAME}</title>
<meta name="description" content="{e(description)}">
<link rel="canonical" href="{e(url)}">
{chr(10).join(tags)}
</head>
<body>
<h1>{e(title)}</h1>
<p>{e(description)}</p>
<p><a href="{e(url)}">{e(url)}</a></p>
</body>
</html>
"""
    return HTMLResponse(
        body, status_code=status_code, headers={"Cache-Control": "public, max-age=600"}
    )


def _home(site: str, status_code: int = 200) -> HTMLResponse:
    return page(
        title=SITE_TAGLINE,
        description=f"{SITE_TAGLINE} {SITE_TAGLINE_EN}",
        url=f"{site}/",
        image=f"{site}/api/share/card.png",
        status_code=status_code,
    )


@router.get("/share/", response_class=HTMLResponse)
def share_home(site: SiteUrl) -> HTMLResponse:
    return _home(site)


def _published(session: SessionDep, slug: str) -> Story | None:
    return session.scalar(
        select(Story)
        .where(Story.slug == slug, Story.status == "published")
        .options(selectinload(Story.sentences))
    )


@router.get("/share/story/{slug}", response_class=HTMLResponse)
def share_story(slug: str, session: SessionDep, site: SiteUrl) -> HTMLResponse:
    story = _published(session, slug)
    if story is None:
        return _home(site, status_code=404)
    summary = " ".join(s.text.get("lv", "") for s in story.sentences)
    return page(
        title=story.headline.get("lv", ""),
        description=_shorten(summary or story.headline.get("lv", "")),
        url=f"{site}/story/{slug}",
        image=f"{site}/api/share/story/{slug}/card.png?v={int(story.updated_at.timestamp())}",
        kind="article",
        published=story.published_at,
        modified=story.updated_at,
    )


def _png(data: bytes) -> Response:
    return Response(
        data,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/share/card.png")
def site_card() -> Response:
    return _png(
        cached_card(
            "Ziņas kartē. Katram apgalvojumam redzams avots.",
            "Latvijas politika · Pilnā aina",
            AI_LABEL,
            None,
        )
    )


@router.get("/share/story/{slug}/card.png")
def story_card(slug: str, session: SessionDep) -> Response:
    story = _published(session, slug)
    if story is None:
        return site_card()
    return _png(
        cached_card(
            story.headline.get("lv", ""),
            f"{story.place_name.get('lv', '')} · {_date(story.published_at)}",
            "Izdomāts paraugs, nevis ziņa" if story.is_sample else AI_LABEL,
            SAMPLE_LABEL if story.is_sample else None,
        )
    )


@router.get("/share/satira", response_class=HTMLResponse)
def share_satire(session: SessionDep, site: SiteUrl) -> HTMLResponse:
    latest = session.scalar(
        select(Caricature)
        .where(Caricature.status == "published")
        .options(selectinload(Caricature.cast_member).selectinload(CastMember.party))
        .order_by(Caricature.published_at.desc())
    )
    if latest is None or latest.quote is None or latest.cast_member is None:
        image = f"{site}/api/share/card.png"
        description = "Karikatūras ar īstiem citātiem. Satīra, atsevišķi no ziņām."
    else:
        # The caricature itself, which already carries the real quote in the site's caption.
        image = f"{site}/api/caricatures/{latest.id}/image"
        description = _shorten(
            f"Satīra. Īsts citāts: „{latest.quote.text}” ({latest.cast_member.politician})."
        )
    return page(
        title="Satīra · lv-atlas", description=description, url=f"{site}/satira", image=image
    )


@router.get("/sitemap.xml")
def sitemap(session: SessionDep, site: SiteUrl) -> Response:
    """Published stories (not the made-up samples) and the public pages."""
    rows = session.execute(
        select(Story.slug, Story.updated_at).where(
            Story.status == "published", Story.is_sample.is_(False)
        )
    ).all()
    urls = [f"<url><loc>{html.escape(site)}/</loc></url>"]
    urls += [
        f"<url><loc>{html.escape(site)}/{path}</loc></url>" for path in ("satira", "corrections")
    ]
    urls += [
        f"<url><loc>{html.escape(site)}/story/{html.escape(slug)}</loc>"
        f"<lastmod>{updated.date().isoformat()}</lastmod></url>"
        for slug, updated in rows
    ]
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(urls)
        + "\n</urlset>\n"
    )
    return Response(
        body, media_type="application/xml", headers={"Cache-Control": "public, max-age=3600"}
    )
