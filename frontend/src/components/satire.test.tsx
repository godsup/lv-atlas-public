import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import CastPageHost from "../admin/AdminApp.tsx";
import type { Caricature } from "../api/satire.ts";
import i18n from "../i18n.ts";
import lv from "../locales/lv.json";
import { parseRoute, routePath } from "../router.ts";
import { SatirePage } from "./SatirePage.tsx";

const caricature: Caricature = {
  id: 3,
  published_at: "2026-12-02T10:00:00Z",
  image_url: "/api/caricatures/3/image",
  ai_generated: false,
  politician: "Jānis Paraudziņš",
  party: "Parauga partija",
  animal: "owl",
  quote: "Mēs pārskatīsim tāmi līdz decembra beigām",
  quote_language: "lv",
  translation: { en: "We will review the estimate by the end of December" },
  speaker_role: null,
  source_url: "https://a.example.lv/tilts",
  source_title: "Dome pārskatīs tāmi",
  source_outlet: "Avīze A",
  story_slug: "dome-parskatis",
  story_headline: { lv: "Dome", en: "Council" },
};

function serve(routes: Record<string, (init?: RequestInit) => Response>) {
  const calls: { path: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = new URL(String(input), "http://localhost").pathname;
      calls.push({ path, init });
      return routes[path]?.(init) ?? Response.json({ detail: "not found" }, { status: 404 });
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

describe("Satīra", () => {
  it("shows the real quote in the site's own speech bubble, labelled and sourced", async () => {
    serve({ "/api/caricatures": () => Response.json([caricature]) });
    render(<SatirePage />);

    const card = (await screen.findByRole("figure")) as HTMLElement;
    expect(within(card).getByText(lv.satire.label)).toBeVisible();
    expect(within(card).getByText(`„${caricature.quote}”`)).toHaveAttribute("lang", "lv");
    expect(within(card).getByRole("link", { name: /Avīze A/ })).toHaveAttribute(
      "href",
      caricature.source_url,
    );
    // Uploaded art: no AI label. Generated art always has one.
    expect(within(card).queryByText(lv.satire.aiImage)).toBeNull();
  });

  it("labels AI-generated images", async () => {
    serve({ "/api/caricatures": () => Response.json([{ ...caricature, ai_generated: true }]) });
    render(<SatirePage />);
    expect(await screen.findByText(lv.satire.aiImage)).toBeVisible();
  });

  it("has its own address", () => {
    expect(parseRoute("/satira")).toEqual({ page: "satire" });
    expect(routePath({ page: "satire" })).toBe("/satira");
    expect(parseRoute("/admin/caricatures/4")).toEqual({
      page: "admin",
      view: "caricature",
      id: 4,
    });
    expect(parseRoute("/admin/cast")).toEqual({ page: "admin", view: "cast", id: null });
  });

  it("tells the editor when an animal is blocked", async () => {
    serve({
      "/api/admin/me": () => Response.json({ username: "admin" }),
      "/api/admin/parties": () => Response.json([]),
      "/api/admin/cast": (init) =>
        init?.method === "POST"
          ? Response.json(
              { detail: { message: "blocked animal", groups: ["rats and mice"] } },
              { status: 422 },
            )
          : Response.json([]),
    });
    render(<CastPageHost view="cast" id={null} />);

    await userEvent.click(await screen.findByRole("button", { name: lv.admin.addCast }));
    await userEvent.type(screen.getByLabelText(lv.admin.politician), "X Y");
    await userEvent.type(screen.getByLabelText(lv.admin.animal), "žurka");
    await userEvent.click(screen.getByRole("button", { name: lv.admin.save }));

    expect(await screen.findByRole("alert")).toHaveTextContent("rats and mice");
  });
});
