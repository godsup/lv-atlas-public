import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App.tsx";
import type { Health } from "./api/health.ts";
import i18n from "./i18n.ts";
import en from "./locales/en.json";
import lv from "./locales/lv.json";

const healthy: Health = {
  status: "ok",
  version: "0.1.0",
  database: "ok",
  postgis_version: "3.7.0",
  worker: { alive: true, last_seen: "2026-11-18T10:00:00Z", seconds_ago: 4.2 },
};

function respondWith(body: Health, status = 200) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json(body, { status })),
  );
}

beforeEach(async () => {
  await i18n.changeLanguage("lv");
  respondWith(healthy);
});

describe("App", () => {
  it("renders in Latvian by default and shows the backend health", async () => {
    render(<App />);

    expect(screen.getByText(lv.app.tagline)).toBeInTheDocument();
    expect(await screen.findByText("3.7.0")).toBeInTheDocument();
    expect(screen.getByText(lv.health.workerSeen.replace("{{seconds}}", "4"))).toBeInTheDocument();
  });

  it("switches to English and remembers it on <html lang>", async () => {
    const user = userEvent.setup();
    render(<App />);

    await user.click(screen.getByRole("button", { name: en.language.en }));

    expect(await screen.findByText(en.app.tagline)).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("en");
  });

  it("shows the database as down when the API reports it", async () => {
    respondWith(
      {
        ...healthy,
        status: "unavailable",
        database: "unavailable",
        postgis_version: null,
        worker: { alive: false, last_seen: null, seconds_ago: null },
      },
      503,
    );
    render(<App />);

    expect(await screen.findByText(lv.health.workerNever)).toBeInTheDocument();
    expect(screen.getAllByText(lv.health.down)).toHaveLength(2); // database + worker
  });

  it("says so when the API can't be reached", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    );
    render(<App />);

    expect(await screen.findByRole("alert")).toHaveTextContent(lv.health.unreachable);
  });
});
