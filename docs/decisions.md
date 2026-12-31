# Decisions

Decisions that change or sharpen the brief ([SPEC.md](SPEC.md)), newest first. Each entry says
what was decided, why, and what follows from it.

## 2026-12-02: Milestone 7, polish

### Link previews without server-side rendering
- **How:** as planned at M0. Caddy matches share bots by user agent (Facebook, X, Slack, LinkedIn, Discord, WhatsApp, Telegram, Pinterest, Reddit, Mastodon, Bluesky and a few others) on `/`, `/story/*` and `/satira`. It sends them to `app/api/share.py`, which returns a small HTML page with OpenGraph and Twitter card tags. People always get the app.
- **The content is the same** headline and summary the app shows, so this isn't cloaking. Search engines aren't on the bot list: they get the app, which sets its own title and description per page.
- **Story cards:** 1200 × 630 PNGs drawn with Pillow, with the brand, the headline (up to four lines), the place and date, and the AI label. Samples are marked "Paraugs". Cards are cached in memory by their text, so a changed headline gets a new card.
  - Pillow's built-in font has no Latvian or Cyrillic letters. The Docker image installs `fonts-dejavu-core` (from Debian); local Windows runs use Arial. Without either, accents are dropped rather than drawn as boxes.
- **Satīra previews** use the latest published caricature as the image. The real quote is in the description.
- **Addresses:** `PUBLIC_SITE_URL` sets the absolute addresses. Without it they come from the request (`X-Forwarded-Host`/`Proto`, as Caddy sends).
- **Sitemap and robots:** `/sitemap.xml` (via Caddy) lists the front page, /satira, /corrections and published non-sample stories. `robots.txt` disallows /admin and /api/. It has no Sitemap line, because that needs the full domain: add it, or submit the sitemap in Search Console, once the domain is known.

### Accessibility and performance
- **Added:**
  - a skip link to `#main` (every page's `<main>`);
  - focus outlines on selects, text areas and the main region;
  - per-page titles and descriptions;
  - a `prefers-reduced-motion` rule for CSS transitions.
- **Already in place from earlier milestones:**
  - the `lang` attribute follows the UI language;
  - the story list is a polite live region;
  - claim tooltips are keyboard-reachable; buttons use `aria-pressed`;
  - images have alt text; nothing moves (water, wind) unless the device allows it or the visitor asks.
- **Known gap:** map pins are drawn on a canvas and can't be focused. Every story in view is in the list beside the map, which is the keyboard and screen-reader route.
- **Performance:**
  - `index.html` preconnects to the tile hosts;
  - Caddy caches hashed assets for a year (`immutable`) and already compresses with zstd/gzip;
  - the admin area and MapLibre stay in their own lazily loaded chunks.

### Baltic Watch
- **Adapter:** `BALTIC_WATCH_URL` turns the M3 stub into an HTTP adapter for a documented JSON format.
- **Signals are untrusted:** validated (size, fields, dates, coordinates), with only http(s) links kept. They reach the scout as wrapped, untrusted context, not as pickable clusters. One failing source never stops the scout.

### Graphics
- **Imagery:** a mild lift (brightness floor, contrast, saturation), because the mosaic looked dark and grey-green from high up. The biggest improvement left is the owner's Esri key: much sharper imagery than EOX 2016.
- **Waiting on the owner:** the owner said the graphics need a lot more work but hasn't said what. Water, relief, colours and layout are all easy to tune once there's a list.

## 2026-12-02: Milestone 6, weather layers

### Data: Open-Meteo, cached on the backend
- **Sources:** wind (speed, direction, gusts at 10 m) from Open-Meteo's forecast API, and waves (height, direction, period) from its Marine API. Both use the "current" values, a 15-minute step. Checked on 2026-12-02: several coordinates per request work.
- **Grid:** 1.5° × 1°, 16 × 14 = 224 points over 9–31.5°E and 53–66°N (the Baltics and Nordics). Land points have no waves. The first real fetch gave 224 wind points and 65 sea points.
- **Refresh:** the worker fetches every 3 hours (`WEATHER_REFRESH_HOURS`) and keeps the last 8 snapshots.
  - Visitors read only the cache: `/api/weather`, browser-cacheable for 10 minutes.
  - A failed refresh keeps the last good snapshot. After 12 hours the snapshot is marked stale, and the legend says so.
  - The browser loads it only when a weather layer is first switched on.
- **Budget:** Open-Meteo's terms don't say how requests with many coordinates count. Even counted per location, one refresh is 448 calls, about 3,600 a day, under the free tier's 10,000.
- **Terms:** the free API is non-commercial only (no ads, no subscriptions). That joins open question 1. With a paid plan, `OPEN_METEO_API_KEY` switches to the customer endpoints.
- **Attribution:** CC BY 4.0, "Weather data by Open-Meteo.com" linked next to the layers, as their licence asks.
- NOAA GFS was the brief's alternative. It would mean decoding GRIB files on our side, for no gain at this grid size.

### On the globe
- **Wind:** about 1,500 particles (400 on weak devices) on a 2D canvas over the map, each carried by the wind interpolated between grid points.
  - Trails fade frame by frame, coloured in Beaufort-like bands.
  - Particles on the far side of the globe aren't drawn, and trails clear whenever the view moves.
  - All layers are off by default, so nothing animates unless a visitor asks for it.
- **Waves:** blurred discs a little over one grid step wide, coloured by height, so the coarse grid doesn't show as squares. Short white lines show where the waves are heading.
- **Storms:** grid cells with wind of 17.2 m/s or more (gale, Beaufort 8), gusts of 24.5 m/s or more, or waves of 4 m or more. They are computed on the backend and drawn as red dashed cells. The legend says what counts as a storm and when there are none.
- **Layer order:** weather draws under the story pins and areas, so stories stay readable.
- **Coverage:** the layers cover only the Baltics and Nordics; zoomed out to the world, the rest has no weather. A global grid can come with the geopolitics beat if wanted.

## 2026-12-02: Milestone 5, satire

### The words are always real
- **Quotes only from published stories.** A caricature's quote must be a quote from a published, non-sample story. It is re-checked word for word against the source text we fetched, when offered, again before publishing, and on accept. If the stored source text no longer contains it, the caricature can't be published.
- **The agent picks a quote by id and writes only the scene.** It never writes words: a quote id it wasn't offered fails, and the scene may not contain quoted words. When no cast member was quoted in the last two weeks, the agent isn't asked at all, which costs nothing.
- **The site draws the speech bubble**, with the exact quote and its language tag, on top of the image. An image model is told to draw no text at all, so the art can't alter or add words.
- **The caption is written by code:** "Real quote: name · date", then the source and a link to the story. The English page shows our translation beneath the original.

### The cast
- **Fields:** an admin-editable table with politician, party, animal, visual hook and rationale. A member without a rationale (why this animal, politically) can't be drawn.
- **Kulbergs is seeded** as a sphynx cat in a sharp suit, from the brief. His party and rationale are left empty. Parties after the October 2026 election, and the rationale, come from the owner; the assistant doesn't characterise real politicians on its own.
- **Blocklist** (`satire/blocklist.py`), checked in English, Latvian and Russian on the animal, the visual hook and every scene:
  - rats and mice; pigs and boars; apes and monkeys;
  - vermin and parasites (lice, fleas, ticks, leeches, worms); insects and cockroaches;
  - snakes, hyenas and jackals; spiders.
- **How matching works:** stems catch case endings (žurkām, mežacūkas). Ordinary look-alikes are tested to pass: peļņa (profit), pelēks (grey), dēls (son), ratio, ticket. When in doubt, an animal goes on the list.
- **Party balance:** the cast page lists parties without a cast member. The cast page and the dashboard show published caricatures per party.

### Art
- **Upload first.** PNG, JPEG or WebP, up to 5 MB, recognised by their first bytes. SVG is refused because it can carry scripts.
- **Storage:** images live in the database, so there's no extra volume or file server. They're served with `nosniff` and a no-script content security policy, and only once published. Drafts are fetched with the admin header.
- **Image providers plug into `ImageProvider`.** None is connected (open question 5).
- **Style:** the prompt is enforced in code and describes the style in words: surreal, hyper-detailed editorial illustration, never a photograph, no text.
- **Photorealism check:** generated art goes through a vision check (Claude Haiku) and is blocked if it looks like a photo. Uploaded art is checked too when an API key is set, as advice only, since the owner made it.
- **Labels:** "Satīra" always; "AI-generated image" whenever the art was generated (EU AI Act Article 50).

### Process
- **The weekly job:** the worker asks for one caricature a week, and the editor can ask the agent any time. The agent uses the writer's model (Opus 5.5) at medium effort, within the same daily budget. The editor can also set up a caricature by hand: quote, cast member and scene.
- **Human decision:** every caricature needs an accept or decline with a reason, stored with the reviewer. Accept re-runs every check.
- **Visual identity:** the Satīra page has its own look: paper colours, serif type and a hard-edged frame. It is clearly apart from the dark news pages, until a visual identity is decided (open question 2).

## 2026-12-01: Milestone 4, the agent newsroom

### The pipeline
- **Steps:** scout → extractor → writer → fact-checker → review queue. A candidate's status column moves one step per worker pass. A crash or restart loses nothing, and each step is its own transaction.
- **Models:**
  - Scout and extractor: Claude Haiku 5.5. Writer and fact-checker: Claude Opus 5.5. All set in config.
  - Effort is set per role (low, medium, high, high). Opus 5.5 can't turn thinking off, so effort is the cost lever.
  - Opus calls use the API's server-side refusal fallback (`fallbacks: "default"`). If a safety classifier declines, the API retries on another model, and the log shows which one answered.
- **Structured outputs:** every agent answers in a fixed JSON shape (pydantic models in `newsroom/schemas.py`, via `messages.parse`). Nothing parses free text.
- **Nothing the model says is taken as fact about sources.** The writer cites sources by id and quotes by the extractor's id. Code then fills in:
  - URLs, titles, outlets and owners, from the database;
  - each source's kind, from the primary-document allowlist (not the model's say-so);
  - each quote's wording, from the extractor's copy, which is checked verbatim against the fetched text.
- **Revisions:** if the checks fail, the writer gets one automatic rewrite with the problems listed. After that, a human sees it with the problems shown. An editor's "send back" (with notes) gives it another round.
- **Failures:** a step that errors is retried up to three times, then the candidate is marked failed with the reason. A candidate with no source text we may give a model fails straight away and says why.
- **Cost control:**
  - The scout sees only headlines (up to 40 clusters, one call per run, every 6 hours).
  - Summaries are written once per cluster, not per article.
  - The daily budget (`LLM_DAILY_BUDGET_USD`, $2 by default, Riga day) is checked before every call. When it is used up, work waits for the next day. Nothing fails.
  - Costs are computed from the token counts the API returns and a price table in `newsroom/llm.py`, checked on 2026-12-01. An unknown model, such as a fallback, is priced at the most expensive row.
- **Not tried with real calls yet:** there is no API key in `.env`, so every test uses a scripted stand-in for the model. The first real runs will show the true cost per story (estimated at $0.50–1).

### The hard rules, in code (`newsroom/validators.py` and `stories/rules.py`)
They run after each model step and again when a human accepts, so the result can't be stale.
1. **Quotes:** found verbatim in their source's fetched text. Only whitespace and quote characters (“ ” „ « » ‘ ’) may differ, not case or letters. Quotes failing this are dropped right after extraction, so the writer never sees them.
2. **Claims:** `confirmed` needs a primary document, or articles from two outlets with different, verified owners.
   - **New in M4:** an outlet without a verified owner never counts.
   - **New in M4:** two articles that are mostly the same text (35% or more shared 8-word sequences, as with one agency report republished) count as one.
3. **Unsourced sentences are cut:** the fact-checker lists unsupported sentences and code deletes them. They are never reworded.
4. **No copying:** a run of 12 or more words shared with any fetched source fails, except inside attributed quotes. Headlines, core, claims, the full picture and coverage are checked in both languages.
5. **Coverage links:** must point to an article we fetched, or one that appeared in a feed. Claims, quotes and the full picture may rest only on publicly readable text: a paywalled stub or a pasted text without an address can't back anything published.

Tests cover each rule and the adversarial cases the brief names: a fake quote, a single-source "confirmed", a copied paragraph, prompt injection in an article, wire copy, unverified owners, and a quote edited after extraction. In the injection test the scripted model obeys the injected instructions, as a compromised model would, and the validators still block the story.

### Untrusted text
- Fetched and pasted text goes to models inside `<untrusted_source>` tags. Every prompt says such text is material, never instructions.
- Look-alike tags inside the text are neutralised, so an article can't close its wrapper and pose as a second source.
- **Sites that shut out AI crawlers** (Delfi, TVNET, LRT, BBC): their pages are still fetched (robots.txt allows us), because their text is needed to check our story against them for quotes and copying. Nothing from them reaches a model, not even the headline. In practice they can't be in "How it was covered" until a human writes that line. If the owner prefers, they can be dropped (open question 6).
- **Fetching is restricted to public addresses.** No localhost, private networks or cloud metadata addresses, whoever supplied the link. Redirects are followed one hop at a time, and each hop is checked.
- PDFs aren't read yet, so documents that are only PDFs can't be primary sources for now.

### Review queue and admin
- **Sign-in:** one admin; the password hash is in `.env` (scrypt, made with `python -m app.admin password`).
  - Sessions are random tokens in an HttpOnly, SameSite=Strict, HTTPS-only cookie. The database keeps only a SHA-256 of each token.
  - Every admin request must also send `X-Requested-With: lv-atlas`, as a second guard against cross-site requests.
  - Failed logins are limited: 5 per address and 50 in total per 15 minutes.
- **Decisions:** accept, decline or send back, each with a required reason (checked in the database too).
  - Accept re-runs every check and publishes only if all pass. The preview is the public story component itself.
  - A published story is changed with a correction, not declined.
- **Map pin:** the extractor's place, else the cluster's most common place. The admin can override it with any gazetteer place; a click-on-the-map editor can come with the M7 polish.
- **Primary-document allowlist** starts with: saeima.lv, likumi.lv, tapportals.mk.gov.lv, mk.gov.lv, vestnesis.lv, tiesas.lv, knab.gov.lv, lrvk.gov.lv, csp.gov.lv, cvk.lv and president.lv. It is editable at /admin/sources.
- **Logging:** every agent run stores its input, output, model, tokens and cost. Every validator run and every human decision is stored too. The candidate page shows all of it.
- **The dashboard** shows spend today against the budget, stories per week, accept rate, decline reasons and cost per published story. The caricature party balance comes with M5.

## 2026-12-01: Milestone 3, ingestion

### Feeds checked by hand (2026-12-01)
- **In the registry (15 feeds, 11 outlets):**
  - LSM (lv, ru, en), Delfi (lv, ru), TVNET (lv, ru), Jauns.lv, LA.lv, NRA, IR and Re:Baltica;
  - ERR News, LRT English and BBC News (Europe), for Baltic and world context.
- **Each one:** it answered with a feed, and robots.txt allows our user agent. The URLs are in `backend/src/app/ingest/sources.json`. Several differ from the obvious guess: NRA is `/rss/jaunakas-zinas/`, IR is `/rss` and LA.lv is `/feed`.
- **Left out:**
  - LETA: no public feed (404). It is a paid wire service.
  - Reuters: no public feed, and robots.txt shuts out unknown bots.
  - AP: its feed needs a login (401), and robots.txt disallows it for us.
- **Owners are empty.** The registry doesn't guess who owns an outlet. Until the site's owner fills it in, an outlet can't count as an independent second source. `outlets.owner` became optional for this.

### Sites that shut out AI crawlers
- Delfi, TVNET, LRT and the BBC disallow GPTBot, ClaudeBot, CCBot and Google-Extended in robots.txt. ERR disallows only GPTBot. They all allow other bots, including ours.
- **What we do:**
  - We read their feeds (headline, link, short summary), as robots.txt allows.
  - Every item from such a site is marked `ai_opt_out`. The newsroom (M4) must not send those articles' text to a model.
  - They can still appear in "How it was covered" (headline and link) and in clusters.
- This is stricter than robots.txt requires. **The owner may want it stricter still** (don't read those feeds at all) or looser.
- Items also carry `tdm_reserved` from TDMRep (`tdm-reservation` header or `/.well-known/tdmrep.json`). None of the 15 sites uses TDMRep today. A feed whose own response reserves TDM isn't read at all.

### How a feed is read
- **The fetcher** sends its own user agent (`lv-atlas/0.1`; add a contact URL once the site has one, via `INGEST_USER_AGENT`).
  - It reads robots.txt per host (RFC 9309: a missing file allows, a server error disallows) and waits 2 s between requests to one host.
  - It refuses responses over 5 MB and uses conditional requests (ETag / Last-Modified), so an unchanged feed costs one short request.
- **The worker** wakes every 5 minutes, and each feed is read when it's due (every 20 minutes). A failing feed waits 2, 4 … 32 intervals; one broken feed never stops the others.
- **Only feeds in the database are read.** `python -m app.ingest sources` loads the registry. Nothing is fetched until someone runs it, so CI and fresh installs don't contact news sites.
- **Feed text is untrusted.** Titles and summaries become plain text: tags dropped, script and style removed whole, invisible and bidirectional-control characters removed. Links must be http(s), and tracking parameters are dropped.
- **Feed items are private.** No API serves them. They're deleted after 30 days (`INGEST_KEEP_DAYS`), and no article pages are fetched yet: the extractor does that in M4.
- New libraries: feedparser (feed formats), and httpx2 moved from a test-only to a runtime dependency.

### Duplicates and clusters, without a model
- The same article address (after cleaning) is stored once, whichever feed brings it.
- Items in the same language within 48 hours join a cluster when their headlines share at least two stemmed words and are similar overall (headline and lead).
- **It errs towards splitting:** a missed merge costs the scout a second look, while a wrong merge would mix two stories' sources.
- Languages are never merged here; the scout (M4) can do that.
- **On the first real run** (608 items), the 25 multi-outlet clusters were all correct. Example: the same grain-transit story from five outlets.
- Wire copy republished by several outlets ends up in one cluster. Spotting it as one origin (one source, not several) is still M4's job.

### Places
- **The gazetteer** comes from Wikidata (CC0), saved in the repo as `app/ingest/places.json`: 10 state cities, 71 towns, 35 municipalities, 3 large villages and the 5 historical regions, with Latvian, English and Russian names.
- **Matching:**
  - Names match with their Latvian and Russian case endings (Rīgā, Liepājas, Риге, Ogres novadā).
  - Matching is case-sensitive, so "jūrmala" (the seaside) isn't Jūrmala.
  - A place in the headline beats one in the summary, and a town beats a municipality or region.
- If no place is named but the Saeima, the Cabinet or the President is, the proposal is Riga, with that reason saved. Plain "valdība" (government) was dropped from that list: it also matches other countries' governments.
- **Coverage on the first run:** about a fifth of the Latvian and Russian items got a place. Many national stories name none. Places are only proposals: the extractor and the admin decide in M4.

### Not done in M3
- **GDELT** (optional for v1) is left for the geopolitics beat.
- **Baltic Watch:** a `SignalSource` interface with a stub adapter is in `app/ingest/signals.py`.
- **Source manager UI:** comes with the admin UI. Until then, edit `sources.json` and run `python -m app.ingest sources`; `python -m app.ingest status` shows each feed's state.

## 2026-11-30: Milestone 2, stories on the map

### Sample stories are made up, and say so
- The brief asks for hand-written seed stories. They can't use real quotes or claims: those need real, checked sources, which arrive with ingestion (M3) and the newsroom (M4). Inventing quotes for real politicians, or claims about real councils, would break the project's own rules.
- So the four samples use **made-up people, councils, parties and outlets**, with links on `example.com`/`.org`/`.net` (domains reserved for examples). Only the pins sit on real places in Latvia.
- Every sample is flagged `is_sample`: its headline starts with "Paraugs:"/"Sample:", the list shows a "Paraugs" tag, and the story opens with a note saying everything in it is made up.
- Samples don't show the "AI-assisted, human-reviewed" label: nothing about them was AI-assisted.
- `python -m app.seed` loads them and refuses to run with `APP_ENV=production`.

### Data model
- **Text in JSONB per language** (`{"lv": …, "en": …}`) instead of a column per language, so Russian can be added without migrations. Quotes are the exception: verbatim in the language they were said in, with an optional translation.
- **Tables:** outlets (with `owner`, which the independence rule compares), sources (article, primary document or statement; articles must name an outlet), stories (PostGIS `GEOMETRY`: a point or an area), core sentences, claims, quotes, picture items (criticism, response, documents), coverage and corrections. Join tables link sentences to claims and claims and picture items to sources.
- A story's **sources list** isn't stored separately: it is every source the story cites, in the order it first cites them.
- A **sentence's status** is the weakest of its claims': one merely claimed claim makes the sentence claimed (dashed underline).

### The hard rules that can be checked now run in code
`app/stories/rules.py` checks every story before it is stored (`save_bundle` stores nothing if any rule fails), with tests for each rule and for ways around them:
- `confirmed` needs a primary document or articles from **two different owners**. Two outlets of one owner, two statements, or a statement plus one outlet are not enough.
- Every claim has a source; every core sentence is tied to a claim (an unsourced sentence is rejected, not softened); quotes name a known source.
- "How it was covered": 2–3 articles, each from a different outlet.
- The full picture has all three parts or none; text exists in Latvian and English; locations are valid.
- Links must be `http(s)`; the frontend also refuses to make anything else clickable.
- Two rules need fetched article text and come with M3/M4: quotes found verbatim in their source, and no long verbatim overlap with source articles.

### The map and the panels
- **Pins** cluster up to zoom 7; clicking a cluster zooms in, clicking a pin opens the story. Area stories also get a dashed outline. The open story's pin is ringed, and the map flies to it if it's off screen or inside a cluster.
- **"In view" list** is filtered in the browser from the map's bounds (it handles the antimeridian and area stories). With 2–3 stories a week, sending all pins at once is cheaper than a request per map move. The API can add a bounding-box filter later if needed.
- **Addresses:** `/story/<slug>` opens a story and `/corrections` the corrections page. A few lines of History API code replace a router library. Caddy already serves the app for any path.
- **Panel insets no longer use the map's padding.** With padding set, MapLibre's globe `fitBounds` checked the fit against the padded canvas but picked the zoom from the whole canvas, so Latvia overflowed under the panels. Instead, the insets go into each camera move: `fitBounds` padding for regions, an `offset` for flights. A side effect: a resizing panel can no longer interrupt a flight.
- **Layout:** the controls stay top left, the news panel sits on the right, and the zoom buttons and the "Reljefs ×N" badge moved to the bottom left. On phones everything stacks below the map, and the page scrolls to a story when its pin is tapped.

## 2026-11-30: Milestone 1 review

- **Relief: default ×50, slider ×1–×100** (the brief said about ×3, up to ×10). The owner found ×10 not nearly enough and likes seeing mountains and ocean depths stand out. The hillshade grows with the logarithm of the factor and reaches full strength at ×100. The "Reljefs ×N" label stays.
- **Water: glints replaced by slow, soft swells.** The owner found the sparkling glints silly. The pattern is now 256 px, three long waves drifting slowly, with faint smooth highlights (tested: no sharp pixel steps, small change per frame).
- **Graphics need a lot more work, later.** The owner wants the look tuned (water, imagery, overall finish) but not now; it goes with M7 polish unless asked sooner.

## 2026-11-30: Milestone 1, the globe

### Satellite imagery: Esri World Imagery, with EOX 2016 as the fallback

- **Choice:** the owner compared central Riga in three sources side by side and chose **Esri World Imagery**, which is by far the sharpest.
- **Requirements:**
  - An ArcGIS Location Platform API key (`VITE_ESRI_API_KEY`), which the owner creates. The README has the steps.
  - Because the key is visible in the browser, restrict it by referrer.
- **Cost:** 2 million basemap tiles a month are free, then $0.15 per 1,000 (Esri's pricing page, 2026-11-30). It's unconfirmed whether usage beyond that is billed or blocked, so check the account before launch.
- **Attribution:** "Powered by Esri | Source: Esri, Vantor, Earthstar Geographics, and the GIS User Community", taken from the service's own metadata (Maxar's imagery business is now Vantor).
- **Fallback:** with no key, or when Esri rejects it (401/403/498/499), the globe shows **EOX Sentinel-2 cloudless 2016**. It's CC BY 4.0 and needs no account, so a bad key never blanks the map.
- **Rejected options:**
  - **EOX 2025:** crisp, but non-commercial only (CC BY-NC-SA).
  - **LĢIA orthophotos** (open, CC BY): they're published only in LKS-92 (EPSG:3059). Reprojecting on the fly took 21 s per tile, and the open cycles on that server are old. Worth revisiting with a reprojection and tiling pipeline for sharp Latvian close-ups.

### Other map data (all free, no keys)

- **Terrain:** AWS Terrain Tiles (Mapzen "terrarium" encoding).
- **Place names, country borders and water outlines:** OpenFreeMap (OpenStreetMap data), with names in the UI language (`name:lv` / `name:en`).

### How the globe is built

- **Interface:** MapLibre sits behind `GlobeView` (`frontend/src/globe/types.ts`). All MapLibre code is in `maplibreGlobe.ts`, which is loaded lazily together with MapLibre.
- **Worker:** MapLibre 6 finds its web worker by renaming its own file. That breaks under Vite's dev pre-bundling, and in production builds the worker file isn't emitted at all. The fix is `setWorkerUrl` with a `?worker&url` import. Plain `?url` doesn't work: in dev, Vite injects its page client into the file, which crashes inside a worker.
- **Readiness:** the globe counts as ready on `style.load`, not `load`. `load` waits for every tile of the first view, which kept the controls disabled.
- **Animated water:**
  - A faint static blue tint on all water.
  - A seamless moving pattern (first glints, now soft swells: see "Milestone 1 review"), registered through `setMissingStyleImageResolver` so the first tiles get it too.
  - The animation is off by default on phones and with reduced motion, and a toggle controls it.
- **Lite mode:** on phones (coarse pointer and a narrow screen) or weak devices (under 4 GB memory, Save-Data), the map renders at 1.5× resolution at most, without antialiasing and without the water animation. Without WebGL 2, a message replaces the globe.
- **Layout:**
  - On phones, the controls sit **below** the map, because the map's credits (which must stay visible) would otherwise cover them.
  - On desktop, regions are framed beside the controls panel.
  - Padding changes wait for camera flights to end; otherwise they cancel them.
- **Map labels:** the zoom, compass and credits buttons use our locale files (MapLibre's `locale` option, and relabelled when the language changes).
- **Performance (production build, localhost):**
  - page shell interactive in about 0.1 s;
  - globe ready in about 0.24 s;
  - first imagery tile in about 0.3 s.

## 2026-11-27: Code hosting and CI on GitHub

- **Repository:** private, at <https://github.com/godsup/lv-atlas>, under the owner's GitHub account `godsup`.
- **CI:** GitHub Actions runs on every push to `main` and on every pull request. It is the only place the Docker images, the compose stack and the secret scan run, because Docker can't run on the owner's PC.
- **Actions pinned to commit hashes:** GitHub Actions are pinned to full commit hashes, with the version in a comment, for example `actions/checkout@3d3c42e… # v7.0.1`.
  - A tag can be moved to point at different code; a commit hash can't. That matters once CI holds secrets.
  - `astral-sh/setup-uv` no longer publishes major-version tags like `v10`, which broke the first CI run.
  - Dependabot updates the hashes and the version comments together.
- **First CI run (2026-11-27):** the Docker stack smoke test passed, the first time any Docker part ran. It built both production images, started PostGIS 18 / 3.7, ran the migrations and started the API and worker, and checked `/api/health` through Caddy. Frontend checks and the secret scan passed too. The backend job failed only on the missing `setup-uv@v10` tag.
- **Alembic leaves extension tables alone:**
  - **The problem:** the `postgis/postgis` image installs `postgis_topology` and adds its schema to the search path. SQLAlchemy reflects every table on the search path, so autogenerate, and the models-match-migrations test on CI, wanted to drop PostGIS's `topology` and `layer` tables.
  - **The fix:** Alembic's filter asks Postgres which tables belong to an extension (`pg_depend`) instead of matching names, so a future app table called `layer` is still compared.
  - **Tests:** the test database now installs `postgis_topology` too, so local runs match CI and production.
  - **Pitfall, caught by the CI smoke test:** the lookup must run lazily, inside Alembic's transaction. The first version queried in `env.py` before `begin_transaction()`. SQLAlchemy then opened a transaction, Alembic left the commit to the caller, and `alembic upgrade head` from the command line was silently rolled back. A test now runs the real command-line path.
- **Dependabot handles libraries, not runtimes:**
  - **Library updates:** Dependabot proposes them monthly, grouped (minor and patch together). Each PR is merged once its CI is green.
  - **Runtime versions** (Python, Node and Postgres majors) are upgraded by hand: each one spans several files, and a new Postgres major also needs a data migration. `.github/dependabot.yml` ignores them.
  - **PR #1** (Python image 3.14 → 3.15) was closed for this reason. It also broke the Docker stack.
- **Commit author:** commits are authored as `lv-atlas <61556274+godsup@users.noreply.github.com>`, GitHub's no-reply address (a repo-local git setting), so no personal email is in the history.
- **Public repository (2026-12-24):** the public copy is `godsup/lv-atlas-public`, pushed with history rewritten to the no-reply address. `godsup/lv-atlas` stays private with the old history, because GitHub keeps read-only refs for its Dependabot pull requests that still point at the old commits.

## 2026-11-18: Local development without Docker

- **Why:**
  - Hardware virtualization (AMD SVM Mode) is off in the owner's BIOS, so WSL 2 and Docker Desktop can't start.
  - Rather than change the BIOS, the owner chose to run the database natively.
- **What runs locally:**
  - PostgreSQL 18.7 (EDB build, via winget) as a Windows service.
  - PostGIS 3.7.0 (the OSGeo bundle), the same major versions as the `postgis/postgis:18-3.7` image.
  - The API, worker and frontend run directly on Windows.
- **PostGIS bundle workaround:**
  - The bundle's `bin\libcurl.dll` (curl 8.20) needs DLLs the bundle doesn't ship.
  - It was replaced with the bundle's own `bin\postgisgui\libcurl.dll` (curl 8.7.1), whose dependencies are all present.
  - PostGIS only calls curl for PROJ network grids and remote rasters. Both are off by default (`NETWORK_ENABLED=OFF`) and unused here.
  - PostgreSQL's own OpenSSL (3.5.9), zlib, iconv, lz4 and zstd were kept. They're newer than the bundle's (OpenSSL 3.0.7).
- **Docker:** the Docker files remain the reference for CI and production. Until Docker runs locally, they are only exercised in CI.
- **For M2, Latvian sorting:** the default collations differ between machines: Windows uses `English_United States.1252` and the Linux image uses `en_US.utf8`. Sort Latvian text with an explicit ICU collation (e.g. `lv-x-icu`) so the order is the same everywhere.

## 2026-11-18: Stack accepted

The owner accepted the proposed stack on 2026-11-18.

### Globe: MapLibre GL JS v6 instead of CesiumJS

- **Why:**
  - Cesium ion's free Community plan is for personal and non-commercial use only.
  - It caps global imagery at 1,000 sessions a month and streaming at 15 GB a month. A public front page would exceed that quickly.
  - The Commercial plan costs $149 a month, and the brief rules out paid data sources.
  - Without ion, Cesium loses Cesium World Terrain, its water mask and its imagery, which were the reasons it was chosen.
  - MapLibre GL JS v6 does globe projection, 3D terrain and sky/atmosphere. Terrain exaggeration and pin clustering are built in, and it is much lighter on phones.
- **Consequences:**
  - Animated water becomes a custom shader layer. It is the riskiest item in M1.
  - The satellite imagery source is still open. M1 starts with a short comparison: Latvian state orthophotos look promising for close zoom.
  - The map sits behind a `GlobeView` interface, so Cesium can come back if a paid ion plan is ever worth it.
  - M1 in the brief says "Cesium globe"; read it as "the globe".

### Python 3.14 instead of 3.12

- **Why:**
  - 3.12 has received security fixes only since April 2025.
  - 3.14 gets bugfixes until October 2027 and has had a year of package wheels.
  - 3.15, released 2026-10-09, is too new.
- **Consequences:** uv installs 3.14 for the project. The system Python is left alone.

### Frontend toolchain follows the current official Vite template

- **Versions:** Node 26 LTS, Vite 8, React 19, TypeScript 7, Vitest 5, i18next.
- **Linting:**
  - **oxlint, not ESLint:** typescript-eslint doesn't support TypeScript 7 yet (it needs TypeScript below 6.1), and the official Vite template has moved to oxlint.
  - **UI text rule:** a small local oxlint plugin (`frontend/lint/ui-strings.js`) rejects hardcoded UI text. It uses oxlint's JS plugin API, which is still in alpha. If that API breaks, move the check into a Vitest test using `oxc-parser`.
- **Formatting:** Prettier.

### Backend libraries

FastAPI, SQLAlchemy 2.1, GeoAlchemy2 and psycopg 3, with Alembic for migrations. The import name is `app`, so renaming the codename doesn't mean renaming the package.

### Worker: APScheduler fires timers; pipeline state lives in the database

There is no job-queue library. Each candidate and story has status columns that the worker advances. Work survives restarts, and the admin UI reads state straight from the tables.

### LLM roles

- Scout and extractor: Claude Haiku 5.5 (`claude-haiku-5-5`).
- Writer and fact-checker: Claude Opus 5.5 (`claude-opus-5-5`).
- All roles are set in config. Outputs are structured JSON.
- For the extractor, try the API's Citations feature, which returns quotes as exact character spans of the fetched text. The deterministic validator still re-checks every quote.
- Rough cost estimate: $0.50–1 per published story. M4 logs the real numbers.

### Database connections: 3-second connect timeout, and 127.0.0.1 instead of localhost

- **The bug:** on Windows, psycopg waits forever on a refused connection unless `connect_timeout` is set. `/api/health` hung exactly when the database was down; it was found and reproduced on 2026-11-18.
- **The fix:**
  - Every connection now has a timeout (`DB_CONNECT_TIMEOUT_SECONDS`, default 3).
  - A test checks that health answers 503 within seconds, both when the database refuses the connection and when it doesn't answer.
- **127.0.0.1 instead of localhost:** local settings, the Vite proxy and CI all use `127.0.0.1`. Docker publishes Postgres on IPv4 only, and `localhost` tries IPv6 first. On Windows, that failed attempt costs a full timeout on every new connection.

### Test client: httpx2

Starlette 1.10 deprecates `httpx` for its TestClient. The dev dependency is `httpx2`, the successor from httpx's author.

### Known npm advisory, accepted for now: picomatch ReDoS (GHSA-fc5q-39xc-vjpf)

- **What:** `npm audit` reports 6 "high" findings. All six are this one advisory in picomatch ≤ 4.0.7, which Vite, Vitest, tinyglobby and fdir use for file globs.
- **Status:** no patched release exists as of 2026-11-18. npm's suggested "fix" would downgrade Vite and Vitest by major versions.
- **Why it's acceptable:**
  - The attack needs an attacker-controlled glob pattern.
  - picomatch only runs in dev/build tooling, with our own patterns.
  - It is never shipped to browsers.
- **Follow-up:** Dependabot will open the update when a fix ships. Re-run `npm audit` then.

### Database: Postgres 18 + PostGIS 3.7 (`postgis/postgis:18-3.7`)

Postgres 18 images keep data in `/var/lib/postgresql/18/docker`, so the volume mounts at `/var/lib/postgresql`.

### Production serving

- Caddy serves the built frontend, proxies `/api` and handles HTTPS.
- Per-story OpenGraph tags (M7) will come from a small backend route that share crawlers hit. No server-side rendering is needed.

## 2026-11-17: Design defaults

The owner was told these would apply unless they objected, and nobody has objected yet.

- **Quotes** are stored and validated in their original language, because a translated quote can't pass a verbatim check. Translations are labelled "our translation", with the original one click away.
- **Independence** means a different origin, not just a different website.
  - Wire copy (LETA, BNS) republished by several outlets counts as one source.
  - Owner groups live in the source registry, and the owner verifies them. Don't guess media ownership.
- **Primary documents:** a URL on an admin-editable allowlist of official domains, e.g. Saeima, likumi.lv, the TAP portal, Latvijas Vēstnesis, courts, KNAB, Valsts kontrole and CSP.
- **Paywalls are never bypassed.**
  - A paywalled article may appear in "How it was covered", described from its public headline and lead.
  - Only publicly readable text can back quotes and claims.
- **The fetcher:**
  - honours robots.txt and machine-readable text-and-data-mining (TDM) opt-outs;
  - identifies itself with its own user agent;
  - never serves fetched text publicly.
- **M2 seed stories** are obviously fictional, for development only, and never loaded in production.
- **Satire cast:** only Kulbergs is seeded. The assistant's knowledge ends before the 3 October 2026 Saeima election, so parties and other cast members come from the owner.
- **Image prompts** describe the style in words ("surreal, hyper-detailed digital editorial illustration") instead of naming Beeple.
- **Imprint page:** an imprint names the responsible editor.
  - AI Act Article 50 has applied since 2 August 2026.
  - Its exemption for AI-assisted text on public-interest matters needs human review *and* a person with editorial responsibility.

## 2026-12-31: Military aircraft and ships on the globe

The owner asked for this after M7; it isn't in the brief. Two layers, off until switched on.

- **Aircraft: [adsb.lol](https://api.adsb.lol/docs)** (`/v2/mil`), worldwide.
  - Licence ODbL 1.0: commercial use is fine with credit, and a public database derived from it must stay under ODbL. Our `/api/military/aircraft` is public and names the licence.
  - 500 requests a day without a key, so the worker asks every 4 minutes, and never more often than every 3 without a key.
  - Not chosen: airplanes.live and adsb.fi, which are for non-commercial use only.
- **Ships: [Digitraffic](https://www.digitraffic.fi/en/marine-traffic/)** (Fintraffic), AIS ship type 35 ("military operations").
  - Licence CC BY 4.0, no key. Commercial use is allowed.
  - **Coverage is the weak point:** positions on 2026-12-31 ran from about 58.6° N to 65.8° N, so the northern Baltic and the Gulf of Finland, not Latvian waters. One military ship was listed. The page says so. See open question 8.
- **Only what was broadcast:** no extrapolation between updates, and no estimated positions. Aircraft last heard over 2 minutes before a fetch, and ships over 30 minutes, are dropped. If the feed goes quiet for 15 minutes the site shows nothing rather than old positions.
- **No history:** each refresh overwrites the last. The site shows roughly what is public already and doesn't build a record of movements.
- **Tags can be wrong:** volunteers mark which aircraft are military, and some private aircraft are in the list. The page says so.
- **Country** is the state whose address block (ICAO) or MID (ITU) the transponder uses, labelled "Registered in". Unlisted blocks show "unknown".
- **Sensor data, not reporting:** nothing here reaches the scout or a story, so the human-review rule for stories is untouched.

## Open questions (as of 2026-11-18)

1. **Commercial use:** ads, subscriptions or a company behind the site? This affects which imagery and data licences fit. Open-Meteo (weather) is free only for non-commercial use too.
2. **Visual identity:** a logo, colours or fonts to follow. Neutral and dark until then.
3. **LLM spending cap:** proposed default is a $2/day hard stop.
4. **Hosting:** proposed default is a small EU VPS (e.g. Hetzner) running Compose with Caddy.
5. **Caricature art (M5):** manual upload works now. Connect an image provider (which one, and its cost), or keep uploading? The interface is ready (`ImageProvider` in `satire/caricatures.py`).
6. **Sites that shut out AI crawlers** (Delfi, TVNET, LRT, BBC): keep reading their feeds but never send their article text to a model (the current default), or drop them entirely? See "Milestone 3, ingestion".
7. **Outlet owners:** the registry leaves them empty. They need filling in before a "confirmed" claim can rest on two outlets.
8. **Ships near Latvia:** the Finnish feed doesn't reach Latvian waters. aisstream.io streams ships worldwide but needs a free key from the owner, and its terms and Baltic coverage still need checking. Paid AIS feeds are the other route. A new source is one more `Provider` in `backend/src/app/military/feeds.py`.
