import type { Localized, StoryDetail } from "./stories.ts";

/** The admin API (backend app/api/admin.py). Every call sends the session cookie and the
 * X-Requested-With header the backend requires on admin requests. */

export class UnauthorizedError extends Error {}

export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(status: number, detail: unknown) {
    super(`HTTP ${status}`);
    this.status = status;
    this.detail = detail;
  }
}

export type AgentRole =
  "scout" | "extractor" | "writer" | "factchecker" | "validators" | "caricaturist" | "art_check";
export type FetchStatus = "ok" | "thin" | "robots" | "tdm" | "http_error" | "error";
export type SourceTextKind = "page" | "primary_document" | "submitted";
export type DecisionKind = "accept" | "decline" | "send_back";

export interface Problem {
  rule: string;
  where: string;
  detail: string;
}

export type CandidateStatus =
  "extracting" | "writing" | "checking" | "review" | "published" | "declined" | "failed";

export interface CandidateSummary {
  id: number;
  origin: "scout" | "manual";
  status: CandidateStatus;
  pitch: string;
  score: number | null;
  headline: Localized | null;
  problems: number;
  error: string | null;
  cost_usd: number;
  created_at: string;
  updated_at: string;
}

export interface AgentRun {
  id: number;
  role: AgentRole;
  model: string | null;
  input: Record<string, unknown>;
  output: Record<string, unknown> | null;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  error: string | null;
  started_at: string;
}

export interface FactSheet {
  summary: string;
  place: string;
  facts: { id: string; text: string; sources: string[]; kind: string }[];
  quotes: { id: string; speaker: string; text: string; language: string; source: string }[];
  notes: string;
  dropped_quotes?: { quote: { speaker: string; text: string }; why: string }[];
}

export interface CandidateDetail extends CandidateSummary {
  note: string;
  submitted_url: string | null;
  facts: FactSheet | null;
  checks: { factchecker: { verdict: string; problems: string[] } | null; cuts: number[] } | null;
  pin: { lon: number; lat: number; name: Localized } | null;
  story_slug: string | null;
  sources: {
    id: number;
    url: string;
    title: string;
    status: FetchStatus;
    kind: SourceTextKind;
    ai_opt_out: boolean;
    outlet: string | null;
    characters: number;
  }[];
  preview: StoryDetail | null;
  problems_now: Problem[];
  runs: AgentRun[];
  reviews: { decision: DecisionKind; reason: string; reviewer: string; decided_at: string }[];
}

export interface Place {
  id: string;
  kind: string;
  name: Localized;
  point: [number, number];
}

export interface Outlet {
  id: number;
  name: string;
  url: string;
  owner: string | null;
  language: string;
  leaning_note: Localized | null;
  feeds: {
    id: number;
    url: string;
    language: string;
    enabled: boolean;
    last_status: string | null;
    ok_at: string | null;
    items: number;
  }[];
}

export interface PrimaryDomain {
  domain: string;
  note: string;
}

export interface PublishedStory {
  slug: string;
  headline: Localized;
  published_at: string | null;
  corrections: number;
}

export interface Dashboard {
  spent_today_usd: number;
  budget_usd: number;
  newsroom_on: boolean;
  pipeline: Record<string, number>;
  weeks: { week: string; published: number }[];
  accepted: number;
  declined: number;
  accept_rate: number | null;
  cost_per_published_usd: number | null;
  total_cost_usd: number;
  recent_declines: { candidate_id: number; reason: string; decided_at: string }[];
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api/admin${path}`, {
    method,
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      "X-Requested-With": "lv-atlas",
      ...(body === undefined ? {} : { "Content-Type": "application/json" }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(30_000),
  });
  if (response.status === 401) throw new UnauthorizedError(path);
  if (!response.ok) {
    const detail: unknown = await response.json().catch(() => null);
    throw new ApiError(response.status, (detail as { detail?: unknown } | null)?.detail ?? null);
  }
  if (response.status === 204 || response.status === 201) {
    const text = await response.text();
    return (text ? JSON.parse(text) : undefined) as T;
  }
  return (await response.json()) as T;
}

export const admin = {
  me: () => call<{ username: string }>("GET", "/me"),
  login: (username: string, password: string) =>
    call<{ username: string }>("POST", "/login", { username, password }),
  logout: () => call<void>("POST", "/logout"),
  candidates: (state?: string) =>
    call<CandidateSummary[]>("GET", `/candidates${state ? `?state=${state}` : ""}`),
  candidate: (id: number) => call<CandidateDetail>("GET", `/candidates/${id}`),
  decide: (id: number, decision: "accept" | "decline" | "send_back", reason: string) =>
    call<CandidateDetail>("POST", `/candidates/${id}/decision`, { decision, reason }),
  setPin: (id: number, placeId: string) =>
    call<CandidateDetail>("POST", `/candidates/${id}/pin`, { place_id: placeId }),
  setPinAt: (id: number, lon: number, lat: number, name: Localized) =>
    call<CandidateDetail>("POST", `/candidates/${id}/pin`, { lon, lat, name }),
  places: () => call<Place[]>("GET", "/places"),
  submit: (url: string | null, text: string | null, note: string) =>
    call<CandidateDetail>("POST", "/submissions", { url, text, note }),
  outlets: () => call<Outlet[]>("GET", "/outlets"),
  setOwner: (id: number, owner: string | null) => call<void>("PATCH", `/outlets/${id}`, { owner }),
  setFeed: (id: number, enabled: boolean) => call<void>("PATCH", `/feeds/${id}`, { enabled }),
  domains: () => call<PrimaryDomain[]>("GET", "/primary-domains"),
  addDomain: (domain: string, note: string) =>
    call<void>("POST", "/primary-domains", { domain, note }),
  removeDomain: (domain: string) =>
    call<void>("DELETE", `/primary-domains/${encodeURIComponent(domain)}`),
  stories: () => call<PublishedStory[]>("GET", "/stories"),
  addCorrection: (slug: string, wrong: Localized, changed: Localized) =>
    call<void>("POST", `/stories/${encodeURIComponent(slug)}/corrections`, {
      what_was_wrong: wrong,
      what_changed: changed,
    }),
  dashboard: () => call<Dashboard>("GET", "/dashboard"),
};

// --- Satire (M5) ------------------------------------------------------------------------------

export interface Party {
  id: number;
  name: string;
  active: boolean;
  cast_members: number;
  caricatures: number;
}

export interface CastMemberIn {
  politician: string;
  party_id: number | null;
  animal: string;
  visual_hook: string;
  rationale: string;
  active: boolean;
}

export interface CastMember extends CastMemberIn {
  id: number;
  party: string | null;
  problems: Problem[];
  caricatures: number;
}

export type CaricatureStatus =
  "requested" | "needs_art" | "review" | "published" | "declined" | "failed";

export interface CaricatureSummary {
  id: number;
  status: CaricatureStatus;
  politician: string | null;
  quote: string | null;
  has_image: boolean;
  error: string | null;
  updated_at: string;
}

export interface CaricatureDetail extends CaricatureSummary {
  scene: string;
  image_origin: "uploaded" | "generated" | null;
  image_prompt: string | null;
  quote_language: string | null;
  source_url: string | null;
  animal: string | null;
  checks: {
    reason?: string;
    art_check?: { photorealistic?: boolean; has_text?: boolean; reason?: string } | null;
  } | null;
  problems: Problem[];
  runs: AgentRun[];
  reviews: {
    decision: "accept" | "decline";
    reason: string;
    reviewer: string;
    decided_at: string;
  }[];
}

export interface QuoteChoice {
  id: number;
  speaker: string;
  text: string;
  language: string;
  cast_member_id: number;
  animal: string;
}

export const satireAdmin = {
  parties: () => call<Party[]>("GET", "/parties"),
  addParty: (name: string) => call<void>("POST", "/parties", { name, active: true }),
  updateParty: (id: number, name: string, active: boolean) =>
    call<void>("PATCH", `/parties/${id}`, { name, active }),
  cast: () => call<CastMember[]>("GET", "/cast"),
  addCast: (member: CastMemberIn) => call<void>("POST", "/cast", member),
  updateCast: (id: number, member: CastMemberIn) => call<void>("PUT", `/cast/${id}`, member),
  quotes: () => call<QuoteChoice[]>("GET", "/caricature-quotes"),
  caricatures: () => call<CaricatureSummary[]>("GET", "/caricatures"),
  caricature: (id: number) => call<CaricatureDetail>("GET", `/caricatures/${id}`),
  create: (quoteId: number, castMemberId: number, scene: string) =>
    call<CaricatureDetail>("POST", "/caricatures", {
      quote_id: quoteId,
      cast_member_id: castMemberId,
      scene,
    }),
  request: () => call<CaricatureDetail>("POST", "/caricatures/request"),
  setScene: (id: number, scene: string) =>
    call<CaricatureDetail>("PUT", `/caricatures/${id}/scene`, { scene }),
  decide: (id: number, decision: "accept" | "decline", reason: string) =>
    call<CaricatureDetail>("POST", `/caricatures/${id}/decision`, { decision, reason }),
  /** The draft image as a blob: an <img> can't send the admin header itself. */
  async image(id: number): Promise<Blob> {
    const response = await fetch(`/api/admin/caricatures/${id}/image`, {
      credentials: "same-origin",
      headers: { "X-Requested-With": "lv-atlas" },
      signal: AbortSignal.timeout(30_000),
    });
    if (response.status === 401) throw new UnauthorizedError("image");
    if (!response.ok) throw new ApiError(response.status, null);
    return response.blob();
  },
  async upload(id: number, file: Blob): Promise<CaricatureDetail> {
    const response = await fetch(`/api/admin/caricatures/${id}/image`, {
      method: "PUT",
      credentials: "same-origin",
      headers: { "X-Requested-With": "lv-atlas", "Content-Type": "application/octet-stream" },
      body: file,
      signal: AbortSignal.timeout(60_000),
    });
    if (response.status === 401) throw new UnauthorizedError("upload");
    if (!response.ok) {
      const detail: unknown = await response.json().catch(() => null);
      throw new ApiError(response.status, (detail as { detail?: unknown } | null)?.detail ?? null);
    }
    return (await response.json()) as CaricatureDetail;
  },
};
