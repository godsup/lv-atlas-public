import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CandidateDetail, CandidateSummary } from "../api/admin.ts";
import i18n from "../i18n.ts";
import lv from "../locales/lv.json";
import { parseRoute, routePath } from "../router.ts";
import { rigaDetail } from "../test/fixtures.ts";
import AdminApp from "./AdminApp.tsx";

const summary: CandidateSummary = {
  id: 7,
  origin: "scout",
  status: "review",
  pitch: "Dome pārrēķina tilta izmaksas.",
  score: 8,
  headline: { lv: "Dome pārrēķinās izmaksas", en: "Council redoes costs" },
  problems: 0,
  error: null,
  cost_usd: 0.42,
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-01T11:00:00Z",
};

function detail(changes: Partial<CandidateDetail> = {}): CandidateDetail {
  return {
    ...summary,
    note: "",
    submitted_url: null,
    facts: null,
    checks: null,
    pin: null,
    story_slug: null,
    sources: [],
    preview: { ...rigaDetail, is_sample: false },
    problems_now: [],
    runs: [],
    reviews: [],
    ...changes,
  };
}

type Handler = (path: string, init?: RequestInit) => Response | undefined;

function api(handler: Handler, signedIn = true) {
  const calls: { path: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input), "http://localhost");
      const path = url.pathname + url.search;
      calls.push({ path, init });
      if (path === "/api/admin/me") {
        return signedIn
          ? Response.json({ username: "admin" })
          : Response.json({ detail: "sign in first" }, { status: 401 });
      }
      if (path === "/api/admin/places") return Response.json([]);
      return handler(path, init) ?? Response.json({ detail: "not found" }, { status: 404 });
    }),
  );
  return calls;
}

beforeEach(async () => {
  await i18n.changeLanguage("lv");
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("admin", () => {
  it("asks for a password, then shows the review queue", async () => {
    let signedIn = false;
    const calls = api((path) => {
      if (path === "/api/admin/login") {
        signedIn = true;
        return Response.json({ username: "admin" });
      }
      if (path.startsWith("/api/admin/candidates")) return Response.json([summary]);
      return undefined;
    }, signedIn);
    render(<AdminApp view="queue" id={null} />);

    await userEvent.type(await screen.findByLabelText(lv.admin.password), "secret");
    await userEvent.click(screen.getByRole("button", { name: lv.admin.signIn }));

    expect(await screen.findByRole("link", { name: "Dome pārrēķinās izmaksas" })).toBeVisible();
    const login = calls.find((call) => call.path === "/api/admin/login");
    expect(new Headers(login?.init?.headers).get("X-Requested-With")).toBe("lv-atlas");
  });

  it("needs a reason before any decision, and sends it", async () => {
    const calls = api((path) => {
      if (path === "/api/admin/candidates/7") return Response.json(detail());
      if (path === "/api/admin/candidates/7/decision") {
        return Response.json(detail({ status: "published", story_slug: "riga-story" }));
      }
      return undefined;
    });
    render(<AdminApp view="candidate" id={7} />);

    const accept = await screen.findByRole("button", { name: lv.admin.accept });
    expect(accept).toBeDisabled();
    // The preview renders the draft with the public story layout.
    expect(screen.getAllByRole("heading", { name: rigaDetail.headline.lv })).toHaveLength(2);

    await userEvent.type(screen.getByLabelText(lv.admin.reason), "Divi neatkarīgi avoti.");
    expect(accept).toBeEnabled();
    await userEvent.click(accept);

    await waitFor(() => expect(screen.getByText(lv.admin.openPublished)).toBeVisible());
    const decision = calls.find((call) => call.path.endsWith("/decision"));
    expect(JSON.parse(String(decision?.init?.body))).toEqual({
      decision: "accept",
      reason: "Divi neatkarīgi avoti.",
    });
  });

  it("can't accept while a check fails, and says which", async () => {
    api((path) =>
      path === "/api/admin/candidates/7"
        ? Response.json(
            detail({
              problems_now: [
                { rule: "quote-not-verbatim", where: "quotes[0]", detail: "not in source" },
              ],
            }),
          )
        : undefined,
    );
    render(<AdminApp view="candidate" id={7} />);

    expect(await screen.findByText(lv.admin.rule["quote-not-verbatim"])).toBeVisible();
    await userEvent.type(screen.getByLabelText(lv.admin.reason), "Izskatās labi.");
    expect(screen.getByRole("button", { name: lv.admin.accept })).toBeDisabled();
    expect(screen.getByRole("button", { name: lv.admin.decline })).toBeEnabled();
  });
});

describe("admin addresses", () => {
  it("reads and writes admin routes", () => {
    expect(parseRoute("/admin")).toEqual({ page: "admin", view: "queue", id: null });
    expect(parseRoute("/admin/candidates/12")).toEqual({
      page: "admin",
      view: "candidate",
      id: 12,
    });
    expect(parseRoute("/admin/sources/")).toEqual({ page: "admin", view: "sources", id: null });
    expect(parseRoute("/admin/nope")).toEqual({ page: "map", story: null });
    expect(routePath({ page: "admin", view: "candidate", id: 3 })).toBe("/admin/candidates/3");
    expect(routePath({ page: "admin", view: "dashboard", id: null })).toBe("/admin/dashboard");
  });
});
