# lv-atlas

An AI-assisted Latvian news site with a 3D globe as its front page. "lv-atlas" is a working codename.

- **Globe front page:** every story is pinned to a place (MapLibre GL JS).
- **Agent newsroom:** AI agents find, write and fact-check stories. Nothing is published until a human accepts it.
- **Satīra:** a recurring cast of animal caricatures who speak only real quotes.

Every story shows its sources, who said what, and which claims are confirmed and which are only claimed.

- The full brief: [docs/SPEC.md](docs/SPEC.md).
- Decisions made since: [docs/decisions.md](docs/decisions.md).

## Status

| Milestone | Scope | State |
|---|---|---|
| M0 | Scaffold: repo, Docker, lint/test setup, CI | done (Docker stack checked in CI only) |
| M1 | Globe | done (Esri imagery once a key is set) |
| M2 | Stories on the map | done (made-up sample stories) |
| M3 | Ingestion | done (15 feeds; owners to be filled in) |
| M4 | Agent newsroom | done (idle until an API key is set) |
| M5 | Satire | done (manual art upload; no image provider yet) |
| M6 | Weather layers | done (Baltics and Nordics; Open-Meteo, non-commercial) |
| M7 | Polish | done (graphics: more once the owner says what to change) |

## Layout

```
backend/                FastAPI app (src/app), worker, Alembic migrations, tests
frontend/               Vite + React + TypeScript, UI text in src/locales/
docs/                   the brief and the decision log
compose.yaml            production-like stack: Caddy, API, worker, PostGIS
compose.override.yaml   development overrides, loaded automatically
```

## Prerequisites

| Tool | Notes | Install on Windows |
|---|---|---|
| Docker Desktop | Needs hardware virtualization switched on in the BIOS. Without it, use [native mode](#native-mode-no-docker) | `winget install Docker.DockerDesktop` |
| Node.js 26 LTS | | `winget install OpenJS.NodeJS.LTS` |
| uv | Python tooling; installs Python 3.14 for the project by itself | `winget install astral-sh.uv` |

## Quick start: everything in Docker

1. Create your settings file:
   - macOS/Linux: `cp .env.example .env`
   - PowerShell: `Copy-Item .env.example .env`
2. Start the stack: `docker compose up --build`
3. Open:
   - the app: <http://localhost:5173>
   - the API health check: <http://localhost:8000/api/health>
   - the API docs: <http://localhost:8000/api/docs>

The backend, worker and frontend reload automatically when you change code.

## Light mode (recommended with 8 GB RAM)

Only the database runs in Docker. The rest runs directly on your machine, which is faster on Windows.

```bash
docker compose up -d db

# terminal 1: API
cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:create_app --factory --reload

# terminal 2: worker
cd backend
uv run python -m app.worker

# once, optional: load the made-up sample stories
cd backend
uv run python -m app.seed

# terminal 3: frontend (proxies /api to 127.0.0.1:8000)
cd frontend
npm install
npm run dev
```

## Native mode (no Docker)

Use this when Docker can't run on your machine, for example because hardware virtualization is switched off. Only the database changes: run PostgreSQL 18 with PostGIS 3.7 directly on Windows (the same versions as the Docker image), then follow light mode without the `docker compose` step.

1. **Install PostgreSQL 18** (`winget install PostgreSQL.PostgreSQL.18`).
   - Use `lv_atlas` as the superuser name and the `POSTGRES_PASSWORD` from your `.env` as its password.
   - For an unattended install, pass both through an options file: `--custom "--optionfile <file>"`, where the file holds `superaccount=lv_atlas` and `superpassword=...`. Delete the file afterwards.
2. **Install PostGIS 3.7.**
   - Download the bundle zip for PostgreSQL 18 from <https://download.osgeo.org/postgis/windows/pg18/> and check it against its `.md5` file.
   - Copy its `bin`, `lib`, `share`, `gdal-data` and `utils` folders into `C:\Program Files\PostgreSQL\18`. This needs admin rights.
   - PostgreSQL's own OpenSSL, zlib and iconv DLLs are newer than the bundle's: keep them.
   - **Known issue in bundle 3.7.0:** its `bin\libcurl.dll` needs `libbrotlidec.dll` and `libnghttp2-14.dll`, which the bundle doesn't ship, so `CREATE EXTENSION postgis` fails with "module could not be found". Fix it by copying the bundle's `bin\postgisgui\libcurl.dll` over `bin\libcurl.dll`.
3. **Create the database:** `psql -h 127.0.0.1 -U lv_atlas -d postgres -c "CREATE DATABASE lv_atlas"`.
4. **Run everything as in light mode.** The migrations enable PostGIS in the database.

## Sample stories

Until the newsroom exists (M4), the map shows four hand-written **sample stories**. Everything in them is made up: people, councils, parties and outlets, with links to `example.com` addresses. Each one is labelled as a sample on the site.

- Load or reload them: `uv run python -m app.seed` (from `backend/`). It refuses to run when `APP_ENV=production`.
- They live in `backend/src/app/sample_data/stories.json`, in the same format the writer agent will produce. Every story is checked against the hard rules (`app/stories/rules.py`) before it is stored.
- The public API: `/api/stories` (pins), `/api/stories/<slug>` (one story) and `/api/corrections`. Only published stories are returned.

## Ingestion (news feeds)

The worker reads the news feeds in the source registry every 20 minutes, and groups items that report the same news. It also proposes a place in Latvia for each item. Feed items are private working material: no API serves them, and they're deleted after 30 days.

From `backend/`:

```
uv run python -m app.ingest sources    # load app/ingest/sources.json into the registry (once, and after edits)
uv run python -m app.ingest run        # read every feed now, instead of waiting for the worker
uv run python -m app.ingest status     # each feed's last result
uv run python -m app.ingest clusters   # recent news covered by two or more outlets
```

- Nothing is fetched until `sources` has been run, so fresh installs and CI don't contact news sites.
- The fetcher follows robots.txt, waits between requests to one site, and marks items from sites that shut out AI crawlers. See docs/decisions.md, "Milestone 3, ingestion".
- Outlet owners start empty on purpose. Fill them in before relying on "two independent sources".
- Settings: `INGEST_ENABLED`, `INGEST_INTERVAL_MINUTES`, `INGEST_KEEP_DAYS`, `INGEST_USER_AGENT` (see `.env.example`).

## Agent newsroom and review queue

Four agents turn feed clusters (or a link or text you submit) into story drafts. Nothing is published until you accept it at **/admin**.

1. **Scout** (Claude Haiku 5.5, every 6 hours): picks the clusters worth a story for the politics beat.
2. **Extractor** (Haiku): reads the fetched articles and writes a fact sheet, with quotes copied verbatim.
3. **Writer** (Claude Opus 5.5): writes the story in Latvian and English from the fact sheet only. It never sees the articles.
4. **Fact-checker** (Opus): lists sentences the facts don't support. Code removes them.

After every step, plain code checks the hard rules: verbatim quotes, "confirmed" claims, sources, copying and coverage links. A story that fails can't be accepted.

**To switch it on:**

1. Add `ANTHROPIC_API_KEY` to `.env`. The daily budget (`LLM_DAILY_BUDGET_USD`, default $2) is a hard stop.
2. Make an admin password hash from `backend/`, and put the printed line into `.env`:

   ```
   uv run python -m app.admin password
   ```

3. Restart the API and the worker.
4. Fill in outlet owners at /admin/sources. Until you do, no claim can be "confirmed" by two outlets.

The admin area has:

- the review queue, with a preview exactly as published, the check results and every agent's input, output and cost;
- manual submission;
- the map pin editor;
- the source manager, including the primary-document allowlist;
- the corrections editor;
- a dashboard with spend, accept rate and decline reasons.

## Satīra (caricatures)

The **/satira** page shows the week's caricature. A politician appears as their recurring animal character, saying a real quote. Only the picture exaggerates.

- **Cast** (/admin/cast): each politician's animal, chosen for political behaviour, with a visual hook and a written rationale.
  - Rats, pigs, apes, vermin, insects, snakes and other propaganda animals are refused in code (`backend/src/app/satire/blocklist.py`).
  - A member without a rationale can't be drawn.
  - The parties list shows which parties still lack a cast member, and how many caricatures each has had.
- **Caricatures** (/admin/caricatures):
  - pick a quote from a published story (one whose speaker is in the cast) and describe the scene, or ask the caricature agent for one;
  - upload the art, then accept or decline with a reason.
- **The quote:** it is re-checked word for word against the fetched source, and the site draws the speech bubble itself, so the art can't change the words.
- **Labels:** the page always shows "Satīra", the source and, for generated art, "AI-generated image".
- **Art:** upload PNG, JPEG or WebP, up to 5 MB. There's an interface for an image provider, but none is connected yet: that's the owner's choice (docs/decisions.md, open question 5).

## Weather layers

The map controls have three weather layers, all off until switched on:

- **Wind:** animated particles, coloured by speed.
- **Waves:** sea coloured by wave height, with short lines for wave direction.
- **Storms:** areas with gale-force wind (17 m/s), gusts of 25 m/s or more, or waves of 4 m or more.

The worker fetches the data from [Open-Meteo](https://open-meteo.com/) every 3 hours, on a coarse grid over the Baltics and Nordics, and stores it. Visitors read only that cache. To fetch now instead of waiting for the worker, run this from `backend/`:

```
uv run python -m app.weather fetch
```

Open-Meteo's free API is for **non-commercial use only**. A site with ads or subscriptions needs their paid plan: set `OPEN_METEO_API_KEY`. The credit "Weather data by Open-Meteo.com" (CC BY 4.0) is shown next to the layers.

## Military aircraft and ships

Two more map layers, off until switched on. Each shows a list of what is in view; click an icon or a row for details.

- **Aircraft:** worldwide, from [adsb.lol](https://www.adsb.lol/) (ODbL 1.0). Only aircraft that broadcast their position, tagged as military by volunteers.
- **Ships:** from [Fintraffic / digitraffic.fi](https://www.digitraffic.fi/en/marine-traffic/) (CC BY 4.0). Northern Baltic and Gulf of Finland only, and warships often don't broadcast.

The worker refreshes both every few minutes, so it must be running: positions older than 15 minutes aren't shown. Only the latest positions are stored. To fetch once by hand, run this from `backend/`:

```
uv run python -m app.military fetch
```

`MILITARY_ENABLED=false` turns the fetching off. `ADSB_LOL_API_KEY` allows more frequent aircraft updates.

## Sharing, search and accessibility

- **Link previews:** links to a story, the front page or /satira show a proper card when shared on Facebook, X, Slack, WhatsApp, Telegram, Discord or LinkedIn.
  - Caddy recognises those bots and hands them a small page with OpenGraph tags from the backend (`app/api/share.py`). People always get the normal site.
  - Story cards (1200 × 630) are drawn with the headline, place and date. Satīra previews use the latest caricature itself.
  - Set `PUBLIC_SITE_URL` in production so the links in the cards are right.
- **Search engines:** `robots.txt` keeps /admin and the API out of the index. `/sitemap.xml` lists published stories; the made-up samples are left out. Each page sets its own title and description.
- **Accessibility:**
  - a "Skip to content" link, visible focus on every control, and a live region that announces the story list as it changes;
  - claim tooltips reachable by keyboard, and reduced motion respected;
  - the map's pins aren't keyboard targets, but every story in view is in the list next to it.

## Baltic Watch

Set `BALTIC_WATCH_URL` to a JSON endpoint of monitoring signals (format in `backend/src/app/ingest/signals.py`), and the scout gets them as extra context when it picks stories. Signals are treated like any fetched text: validated, size-limited, wrapped as untrusted, and never published as they are. Unset, nothing changes.

## Esri imagery key

The globe uses **Esri World Imagery**, which needs a free ArcGIS Location Platform API key. Without one, it falls back to EOX Sentinel-2 cloudless 2016, which needs no key.

1. **Create a free account** at <https://location.arcgis.com/>.
2. **Create an API key:** Content → New item → Developer credentials → API key credentials.
   - Under **privileges**, enable *Location services → Basemaps*.
   - Under **referrers**, add `http://localhost:5173` and `http://localhost:4173`, and later your site's address. The key is visible in the browser, so the referrer list is what stops others from using it.
3. **Add it to `.env`:** `VITE_ESRI_API_KEY=…`. The dev server picks it up when it restarts.
4. **Check usage:** 2 million tiles a month are free, then $0.15 per 1,000. Look at your account's usage and billing settings before launch.

If Esri rejects the key (expired, wrong referrer), the globe logs a warning in the browser console and switches to the EOX imagery.

## Production-like stack

```bash
docker compose -f compose.yaml up --build
```

Then open <http://localhost:8080>. Caddy serves the built frontend and proxies `/api`. CI smoke-tests this setup.

## Checks

Backend tests need the database running (the `db` container, or the native PostgreSQL service). They create and migrate their own `lv_atlas_test` database.

```bash
cd backend
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

```bash
cd frontend
npm run lint
npm run format:check
npm run typecheck
npm test
```

## Conventions

- **Secrets** go only in `.env`, which is never committed. `.env.example` lists every setting.
- **UI text** lives in `frontend/src/locales/{lv,en}.json`. Three checks enforce it:
  - a lint rule rejects hardcoded text in JSX;
  - a test checks that every locale has the same keys;
  - translation keys are type-checked.
- **Migrations:** change the models in `backend/src/app/models.py`, then run
  `uv run alembic revision --autogenerate --rev-id 0002 -m "what changed"`.
  A test fails if the models and migrations drift apart.
- **Line endings** are LF everywhere (`.gitattributes`), so files behave the same inside Linux containers.

## CI

GitHub Actions runs on every push to `main` and on every pull request:

- **Backend:** lint, types and tests against a real PostGIS database.
- **Frontend:** lint, format, types, tests and build.
- **Docker:** a smoke test of the production-like stack.
- **Secrets:** a gitleaks scan of the whole git history.
