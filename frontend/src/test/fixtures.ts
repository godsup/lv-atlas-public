import type { MilitaryLayer } from "../api/military.ts";
import type { Health } from "../api/health.ts";
import type { Weather } from "../api/weather.ts";
import type { CorrectionEntry, StoryDetail, StorySummary } from "../api/stories.ts";

export const healthy: Health = {
  status: "ok",
  version: "0.1.0",
  database: "ok",
  postgis_version: "3.7.0",
  worker: { alive: true, last_seen: "2026-11-30T10:00:00Z", seconds_ago: 4.2 },
};

/** Riga: inside the test map view. */
export const rigaStory: StorySummary = {
  slug: "riga-story",
  headline: { lv: "Rīgas ziņa", en: "Riga story" },
  place_name: { lv: "Rīga", en: "Riga" },
  pin: [24.1, 56.95],
  area: null,
  published_at: "2026-11-25T14:00:00Z",
  updated_at: "2026-11-26T09:30:00Z",
  is_sample: true,
  corrected: true,
};

/** Tallinn: outside the test map view until it moves. */
export const tallinnStory: StorySummary = {
  slug: "tallinn-story",
  headline: { lv: "Tallinas ziņa", en: "Tallinn story" },
  place_name: { lv: "Tallina", en: "Tallinn" },
  pin: [24.75, 59.44],
  area: null,
  published_at: "2026-11-20T10:00:00Z",
  updated_at: "2026-11-20T10:00:00Z",
  is_sample: false,
  corrected: false,
};

export const rigaDetail: StoryDetail = {
  ...rigaStory,
  sentences: [
    {
      text: { lv: "Dome nolēma.", en: "The council decided." },
      claim_ids: [1],
      status: "confirmed",
    },
    { text: { lv: "Vecāki iebilst.", en: "Parents object." }, claim_ids: [2], status: "claimed" },
  ],
  claims: [
    {
      id: 1,
      text: { lv: "Lēmums pieņemts.", en: "A decision was made." },
      status: "confirmed",
      source_ids: [10, 11],
    },
    {
      id: 2,
      text: { lv: "Vecāki iebilst.", en: "Parents object." },
      status: "claimed",
      source_ids: [12],
    },
  ],
  quotes: [
    {
      speaker: "Jānis Paraugs",
      speaker_role: { lv: "priekšsēdētājs", en: "chair" },
      text: "Mēs to izdarīsim.",
      language: "lv",
      translation: { en: "We will do it." },
      source_id: 12,
    },
  ],
  picture: [],
  coverage: [
    {
      outlet: "Parauga Vēstis",
      framing: { lv: "Budžeta skatpunkts.", en: "The budget angle." },
      source_id: 11,
    },
    {
      outlet: "Ziņu Paraugs",
      framing: { lv: "Vecāku skatpunkts.", en: "The parents' angle." },
      source_id: 13,
    },
  ],
  sources: [
    {
      id: 10,
      url: "https://dome.example.org/lemums",
      title: "Domes lēmums",
      kind: "primary_document",
      outlet: null,
      publisher: "Dome",
      published_on: "2026-11-12",
    },
    {
      id: 11,
      url: "https://vestis.example.com/raksts",
      title: "Raksts",
      kind: "article",
      outlet: "Parauga Vēstis",
      publisher: null,
      published_on: null,
    },
    // Must never become a clickable link, whatever the API sends.
    {
      id: 12,
      url: "javascript:alert(1)",
      title: "Paziņojums",
      kind: "statement",
      outlet: null,
      publisher: "Biedrība",
      published_on: null,
    },
    {
      id: 13,
      url: "https://zinas.example.org/raksts",
      title: "Otrs raksts",
      kind: "article",
      outlet: "Ziņu Paraugs",
      publisher: null,
      published_on: null,
    },
  ],
  corrections: [
    {
      corrected_at: "2026-11-26T09:30:00Z",
      what_was_wrong: { lv: "Nepareizs datums.", en: "Wrong date." },
      what_changed: { lv: "Datums izlabots.", en: "Date fixed." },
    },
  ],
};

export const tallinnDetail: StoryDetail = {
  ...tallinnStory,
  sentences: [{ text: { lv: "Teikums.", en: "Sentence." }, claim_ids: [3], status: "confirmed" }],
  claims: [{ id: 3, text: { lv: "Fakts.", en: "Fact." }, status: "confirmed", source_ids: [10] }],
  quotes: [],
  picture: [],
  coverage: [],
  sources: [rigaDetail.sources[0]!],
  corrections: [],
};

export const corrections: CorrectionEntry[] = [
  { ...rigaDetail.corrections[0]!, story_slug: rigaStory.slug, story_headline: rigaStory.headline },
];

export const weatherSnapshot: Weather = {
  source: "Open-Meteo",
  attribution: "Weather data by Open-Meteo.com (CC BY 4.0)",
  attribution_url: "https://open-meteo.com/",
  fetched_at: "2026-12-02T12:00:00Z",
  valid_at: "2026-12-02T12:00:00Z",
  stale: false,
  grid: { lon0: 20, lat0: 56, dlon: 2, dlat: 1, nx: 2, ny: 2 },
  wind: { speed: [5, 6, 7, 8], direction: [270, 270, 270, 270], gusts: [8, 9, 10, 11] },
  waves: { height: [1, null, 2, 3], direction: [270, null, 270, 270], period: [5, null, 6, 7] },
  storms: [],
};

export const aircraftLayer: MilitaryLayer = {
  kind: "aircraft",
  source: "adsb.lol",
  source_url: "https://www.adsb.lol/",
  license: "ODbL 1.0",
  license_url: "https://opendatacommons.org/licenses/odbl/1-0/",
  fetched_at: "2026-12-31T12:00:00Z",
  stale: false,
  contacts: [
    {
      id: "502c01",
      name: "LAF1",
      registration: "101",
      type: "C17",
      country: "LV",
      lon: 24,
      lat: 57,
      altitude_m: 3048,
      on_ground: false,
      speed_kn: 400,
      heading: 90,
      seen_at: "2026-12-31T11:59:30Z",
    },
    {
      id: "ae0001",
      name: "FAR1",
      registration: null,
      type: null,
      country: null,
      lon: -100,
      lat: 40,
      altitude_m: null,
      on_ground: true,
      speed_kn: null,
      heading: null,
      seen_at: "2026-12-31T11:59:30Z",
    },
  ],
};
