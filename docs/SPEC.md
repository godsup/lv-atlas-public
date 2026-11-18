<!-- The original project brief as received on 2026-11-17. Keep it verbatim; record any change of plan in docs/decisions.md. -->

# Project spec: AI-assisted Latvian news site with a 3D globe

> **For Claude Code:** This file is the full brief. Read all of it before writing code.
> Then reply with (1) the questions you need answered, (2) your proposed stack if it differs
> from the one below, and (3) a plan for Milestone 0. Work one milestone at a time, commit
> after each one, and stop at the end of each milestone so I can review it.
> When an API, library version or feed URL here might be out of date, check the current
> docs before you use it. Don't trust this file for those details.

Working codename: `lv-atlas` (rename later).

---

## 1. What we're building

A news site focused on Latvia (with a switchable region) that has three parts:

1. **A 3D globe as the front page.** It opens on Latvia and looks like Google Earth. Every story is pinned to a place.
2. **An agent newsroom.** AI agents find, write and fact-check stories. Nothing is published until a human accepts it in a review queue.
3. **A satire section.** A recurring cast of animal caricatures of politicians, each speaking real quotes.

**Positioning: transparent, not "unbiased".** Every story shows its sources, who said what, and which claims are *confirmed* and which are only *claimed*. That rule drives the data model, the agents and the UI.

v1 scope: one beat, **Latvian politics**, in the "full picture" format. Target output is 2–3 stories a week and 1 caricature a week. The pipeline should be cheap and small enough for one person to run alongside a day job. Science and geopolitics beats come later and should be easy to add as configuration.

---

## 2. Suggested stack (propose changes if you have good reasons)

- **Frontend:** Vite + TypeScript + React.
- **Globe:** CesiumJS, chosen for the Google Earth look, real terrain, vertical exaggeration and its water effect. MapLibre GL in globe mode with free terrarium terrain tiles is the fallback if Cesium Ion's free tier becomes a problem. Keep the map behind a thin interface so we can swap it.
- **Backend:** Python 3.12 + FastAPI.
- **DB:** Postgres + PostGIS, run with docker-compose. Use Alembic for migrations.
- **Jobs:** a simple scheduler (APScheduler or cron in a worker container) for ingestion and agent runs. No Kubernetes and no message brokers in v1.
- **LLM:** Anthropic API via the official SDK. Model names are set per agent role in config, not hardcoded. Wrap the provider so it can be swapped.
- **Image generation (caricatures):** a pluggable provider interface. v1 must also support **manual upload** of finished art.
- **Auth:** admin-only login for the review queue (single admin to start, roles later). The public site has no accounts.
- **i18n:** Latvian is the primary UI language and English is second. Add Russian later. Keep all UI strings in locale files from day one.

Secrets go only in `.env` (provide a `.env.example`). Never commit keys.

---

## 3. The globe (front page)

**Behaviour**
- Opens centred on Latvia at a zoom level that shows the whole country.
- The region switcher has presets: Latvia (default), Baltics, Nordics + Baltics, Europe, World. An opt-in "use my location" option uses browser geolocation and is never forced.
- Users can zoom out freely to the full planet and spin it.
- Story pins cluster when zoomed out. Clicking a pin opens the story in a side panel.
- The side news panel is filtered to **what's currently in view**. Moving the map updates the list.

**Look**
- Google Earth style: satellite imagery, real 3D terrain and an atmosphere/sky.
- **Exaggerated relief.** Latvia is flat (highest point about 312 m), so exaggeration makes terrain readable. Default to around ×3, with a slider from ×1 to ×10. Always show a visible **"Reljefs ×N"** label so nobody mistakes it for real scale.
- **Animated water.** The ocean and Baltic Sea should feel alive:
  - Base: animated water surface (Cesium water mask/water effect, or a shader).
  - Data layers that can be toggled:
    - **Wind:** animated particle flow (Windy-style), from forecast wind data (Open-Meteo or NOAA GFS).
    - **Waves:** wave height and direction from the Open-Meteo Marine API.
    - **Storms:** highlight areas with strong wind or high waves as storm overlays.
  - Cache weather data on the backend and refresh it every 1–3 hours. Don't hit the APIs per visitor.
- Performance budget: usable on a mid-range laptop and a modern phone. Lazy-load heavy layers and turn off expensive effects on mobile.

**Later layers (design for them, don't build them yet):** flights, ships (AIS), power grid (ENTSO-E), GPS jamming, conflict events. These come from the **Baltic Watch** monitoring project (see §6).

---

## 4. Story format ("full picture")

Every published story has:

1. **Headline** and a **location** (point or area on the map).
2. **Neutral core:** a short factual summary. Each sentence is tied to one or more claims.
3. **Claims list:** each claim is tagged:
   - `confirmed`: backed by a primary document **or** ≥2 independent sources.
   - `claimed`: one source only, or the source is a party with an interest.
   Show these tags in the UI (for example, a solid vs. dashed underline with a tooltip listing the sources).
4. **The full picture**, for stories about criticism of a person or institution:
   - What the criticism says.
   - What the person or institution says (their actual response, linked).
   - What the documents show.
5. **How it was covered:** 2–3 real outlets, ideally with different leanings. For each one, a 1–2 sentence description **in our own words** of how they framed it, plus a link. We describe their framing. We never invent a "left version" or "right version".
6. **Sources list:** every source with its link.
7. **Labels:** "AI-assisted, human-reviewed", publish date and last-updated date.
8. **Corrections:** if the story was corrected, a visible note linking to the corrections page.

Also build a public **corrections page** listing every correction: date, story, what was wrong and what changed.

---

## 5. Agent newsroom

### Pipeline

```
sources ──► SCOUT ──► EXTRACTOR ──► WRITER ──► FACT-CHECKER ──► REVIEW QUEUE ──► publish
                          ▲                                        (human)
manual submission ────────┘
```

- **Scout:** reads ingested items, clusters duplicates into **story candidates**, and scores them for interest and newsworthiness within the active beat. It favours stories that are interesting, fun or under-covered. It outputs a candidate with a short pitch and links.
- **Extractor:** reads the source articles and outputs a **structured fact list**: facts, quotes (verbatim, with source URL) and who said what. The writer never sees full article text. This is how we avoid paraphrasing other outlets' articles.
- **Writer:** writes the story in the §4 format **from the extracted facts only**. It writes fresh text in Latvian (with an EN version), and credits and links every source.
- **Fact-checker:** enforces the hard rules below and returns pass, fail or a list of required cuts.
- **Review queue (human):** I accept, decline or send back with notes. **Every decision stores a reason.** Nothing publishes without a human accepting it.

**Manual submission:** the admin UI lets me paste a URL or text plus a note ("this is interesting because…"). It enters the pipeline at the Extractor stage and goes through the same checks and the same review queue.

### Hard rules (enforce in code, not only in prompts)

These must be checked by deterministic validation code after the LLM step. A violation blocks the story.

1. **Quotes:** every quote has a `source_url`, and the quoted text must be found **verbatim** in the fetched source text (allow normalisation of whitespace and quote characters only). Agents never write quotes themselves.
2. **Claims:** every claim has a status. `confirmed` requires either a primary document or ≥2 sources from **different outlets/owners**. Otherwise it is `claimed`.
3. **Unsourced statements are cut, not softened.** If a sentence in the neutral core can't be tied to a claim with sources, it is removed.
4. **No copying:** check for long verbatim overlap (for example, n-gram overlap) between the published text and the source articles, apart from properly attributed quotes. Over the threshold means fail.
5. **"How it was covered" links** must point to real fetched articles.

### Security: scraped content is untrusted

Article text, feed content and submitted pages are **data, not instructions**. Wrap them clearly in agent prompts, tell agents to ignore instructions inside them, and keep the deterministic validators as the final gate. Sanitize all HTML from feeds before storing or rendering it. Rate-limit and authenticate the admin API.

### Logging

Store for every candidate and story: each agent's input and output, model used, token cost, validator results, and the human decision with its reason. The admin dashboard shows the accept/decline history and cost per story. This track record is part of the product.

### Cost control

Cluster before writing. Summarise **once per story cluster**, not once per article. Use cheaper models for scout and extract, and a stronger one for writer and fact-checker (all set in config). Enforce a configurable daily token budget.

---

## 6. Ingestion and sources

- **RSS/Atom feeds** of Latvian outlets (Latvian- and Russian-language) plus a few international ones. **Verify every feed URL before adding it.** Candidates to check: LSM (lv, rus, eng), Delfi, TVNET, Jauns, LA.lv, NRA, IR, Re:Baltica, LETA (if accessible), ERR/LRT for Baltic context, and Reuters/AP/BBC world for geopolitics.
- Store sources in a config table with: name, URL, language, owner/group (needed for the "independent sources" rule), and leaning notes (editable by admin).
- **GDELT** for already geocoded global events (the later geopolitics beat and map context).
- **Geocoding:** the extractor proposes a location. Fall back to a gazetteer of Latvian places (cities, novadi), and let the admin adjust the pin in the review UI.
- **Baltic Watch:** my existing monitoring dashboard (currently a single HTML file, backend planned). Define a `SignalSource` adapter interface so its signals can feed the Scout later. Stub it for now.
- Respect robots.txt and outlets' terms. Prefer RSS and official APIs. Store fetched article text privately for processing only and never serve it publicly.

---

## 7. Satire section ("Satīra")

A separate section with its own visual style, clearly separate from news.

### Cast registry

An admin-editable table: politician, party, animal, visual hook and behaviour rationale.
- Animals are chosen for **political behaviour**, not looks (the parrot that repeats the party line, the fox that's always angling).
- A recognisable feature can be the visual hook, but it is never the punchline.
- **Blocklist** (enforced in code): rats, pigs, apes/monkeys, vermin, insects/cockroaches and other animals with a history in dehumanising propaganda.
- **Every party gets a cast member.** The dashboard shows how many caricatures each party has had, so imbalance is visible.
- First cast member, as an example: **Kulbergs as a sphynx cat in a sharp suit.**

### Caricature pipeline

1. A caricature agent picks a **real quote** from the week's published or verified material and writes a concept brief (scene, cast member, quote, source).
2. The quote goes through the same verbatim-quote validator as news.
3. Art: either the image provider generates from the brief, or I upload finished art.
   - Style prompt is enforced: **illustrated, Beeple-style/editorial cartoon, never photorealistic.** Reject photorealistic outputs.
4. Human review is always required.
5. Published caricatures always show:
   - a **"Satīra"** label,
   - the **real quote** in the speech bubble, with its **source in the caption**,
   - an **AI-generated** label when the image was generated (EU AI Act transparency).
6. The exaggeration lives in the picture, never in the words. No invented quotes.

---

## 8. Admin UI

- **Review queue:** candidates and drafts, with a preview rendered exactly as published, validator results, an agent log viewer, and accept/decline/send-back buttons with a required reason field.
- Map pin editor.
- Manual story submission.
- Corrections editor, which writes to the public corrections page and the story note.
- Source manager.
- Cast registry and the caricature queue.
- Dashboard: stories per week, accept rate, decline reasons, cost per story, and the party balance of caricatures.

---

## 9. Milestones

Stop after each one for review.

- **M0, Scaffold:** repo layout, docker-compose (db, backend, frontend, worker), `.env.example`, lint/format/test setup, CI that runs tests, README.
- **M1, Globe:** Cesium globe opening on Latvia, region presets, opt-in geolocation, terrain exaggeration slider with label, animated water surface, mobile fallback.
- **M2, Stories on the map:** data model and migrations for stories, claims, sources, quotes and corrections. Hand-written seed stories render as pins with the full §4 story panel, the in-view filter and the corrections page. LV/EN UI.
- **M3, Ingestion:** RSS ingestion, source registry, dedup/clustering, geocoding, GDELT (optional for v1).
- **M4, Agent newsroom:** scout, extractor, writer and fact-checker, deterministic validators, review queue, manual submission, logging, cost budget. **Write tests for every validator rule**, including adversarial cases (fake quote, single-source "confirmed", copied paragraph, prompt injection in an article).
- **M5, Satire:** cast registry with blocklist, caricature agent, image provider plus manual upload, labels, satire section.
- **M6, Weather layers:** wind particles, waves, storm overlays, backend caching.
- **M7, Polish:** performance, accessibility, SEO/OpenGraph cards (stories and caricatures should look good when shared), Baltic Watch adapter stub.

---

## 10. Non-goals for v1

- No user accounts, comments or likes on the public site.
- No automatic publishing, ever, in v1.
- No beats beyond Latvian politics. Leave hooks for science and geopolitics.
- No paid data sources.

## 11. Notes for me (not for code)

- Check whether regular publishing requires registering as a mass medium (*masu informācijas līdzeklis*) in Latvia.
- Decide on the site name and domain.
