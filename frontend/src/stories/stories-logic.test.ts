import { describe, expect, it } from "vitest";
import type { StorySummary } from "../api/stories.ts";
import {
  centerOffset,
  combineInsets,
  framePadding,
  freeSize,
  overlayInsets,
} from "../globe/camera.ts";
import { areaFeatures, pinFeatures } from "../globe/storyFeatures.ts";
import { selectedFilter, STORY_LAYERS } from "../globe/style.ts";
import type { Bounds, LngLat } from "../globe/types.ts";
import { parseRoute, routePath } from "../router.ts";
import { rigaStory } from "../test/fixtures.ts";
import { storiesInView } from "./inView.ts";
import { formatDate, pick } from "./localize.ts";
import { safeUrl, sourceName } from "./sources.ts";

function at(pin: LngLat, area: StorySummary["area"] = null): StorySummary {
  return { ...rigaStory, slug: `${pin[0]},${pin[1]}`, pin, area };
}

describe("stories in view", () => {
  const baltics: Bounds = [
    [20, 53],
    [29, 60],
  ];

  it("keeps stories whose pin is in view", () => {
    const riga = at([24.1, 56.95]);
    const paris = at([2.35, 48.86]);
    expect(storiesInView([riga, paris], baltics)).toEqual([riga]);
  });

  it("keeps an area story when only part of the area is in view", () => {
    const area = at([31, 57], {
      type: "Polygon",
      coordinates: [
        [
          [28, 56],
          [34, 56],
          [34, 58],
          [28, 58],
          [28, 56],
        ],
      ],
    });
    expect(storiesInView([area], baltics)).toEqual([area]);
  });

  it("handles a view across the antimeridian", () => {
    const fiji = at([178.4, -18.1]);
    const samoa = at([-171.8, -13.8]);
    const across: Bounds = [
      [170, -25],
      [190, -10],
    ];
    expect(storiesInView([fiji, samoa], across)).toEqual([fiji, samoa]);
  });

  it("counts everything as in view until the map reports its bounds", () => {
    expect(storiesInView([at([0, 0])], null)).toHaveLength(1);
  });

  it("keeps the whole planet in view when zoomed right out", () => {
    const everything: Bounds = [
      [-200, -85],
      [200, 85],
    ];
    expect(storiesInView([at([150, 10]), at([-150, 10])], everything)).toHaveLength(2);
  });
});

describe("camera insets for the panels", () => {
  const map = { top: 0, left: 0, right: 1000, bottom: 800, width: 1000, height: 800 };

  it("treats a narrow panel on the right as a right inset", () => {
    const panel = { top: 16, left: 640, right: 984, bottom: 760, width: 344, height: 744 };
    expect(overlayInsets(map, panel)).toEqual({ top: 0, right: 360, bottom: 0, left: 0 });
  });

  it("combines panels side by side", () => {
    expect(
      combineInsets(
        { top: 0, right: 0, bottom: 0, left: 300 },
        { top: 0, right: 360, bottom: 0, left: 0 },
      ),
    ).toEqual({ top: 0, right: 360, bottom: 0, left: 300 });
  });

  it("frames inside the space the panels leave", () => {
    const insets = { top: 0, right: 360, bottom: 0, left: 300 };
    expect(framePadding(20, insets)).toEqual({ top: 20, right: 380, bottom: 20, left: 320 });
    expect(freeSize(1000, 800, insets)).toEqual([340, 800]);
    expect(centerOffset(insets)).toEqual([-30, 0]);
  });
});

describe("story pins on the map", () => {
  const pins = [
    { id: "a", position: [24.1, 56.95] as LngLat, area: null },
    {
      id: "b",
      position: [21.1, 56.8] as LngLat,
      area: {
        type: "Polygon" as const,
        coordinates: [
          [
            [21, 56.5],
            [21.3, 56.5],
            [21.3, 57],
            [21, 56.5],
          ] as LngLat[],
        ],
      },
    },
  ];

  it("turns stories into pin and area features", () => {
    expect(pinFeatures(pins).features.map((f) => f.properties.id)).toEqual(["a", "b"]);
    expect(pinFeatures(pins).features[0]?.geometry.coordinates).toEqual([24.1, 56.95]);
    expect(areaFeatures(pins).features.map((f) => f.properties.id)).toEqual(["b"]);
  });

  it("selects one story's features, or none", () => {
    expect(selectedFilter("a")).toEqual(["==", ["get", "id"], "a"]);
    expect(selectedFilter(null)).toEqual(["==", ["get", "id"], ""]);
    expect(Object.values(STORY_LAYERS)).toContain("story-pins");
  });
});

describe("routes", () => {
  it("reads the map, a story and the corrections page from the address", () => {
    expect(parseRoute("/")).toEqual({ page: "map", story: null });
    expect(parseRoute("/story/paraugs-tilta-remonts")).toEqual({
      page: "map",
      story: "paraugs-tilta-remonts",
    });
    expect(parseRoute("/corrections/")).toEqual({ page: "corrections" });
    expect(parseRoute("/nothing-here")).toEqual({ page: "map", story: null });
    expect(parseRoute("/story/%E0%A4%A")).toEqual({ page: "map", story: null }); // bad escape
  });

  it("writes addresses back", () => {
    expect(routePath({ page: "map", story: "a b" })).toBe("/story/a%20b");
    expect(routePath({ page: "corrections" })).toBe("/corrections");
    expect(routePath({ page: "map", story: null })).toBe("/");
  });
});

describe("story text and links", () => {
  it("picks the UI language, falling back to Latvian", () => {
    expect(pick({ lv: "Sveiki", en: "Hello" }, "en")).toBe("Hello");
    expect(pick({ lv: "Sveiki" }, "en")).toBe("Sveiki");
    expect(pick(null, "lv")).toBe("");
  });

  it("formats dates in Latvia's time zone", () => {
    // 23:30 UTC on 30 November is already 1 December in Riga.
    expect(formatDate("2026-11-30T23:30:00Z", "en")).toBe("1 December 2026");
  });

  it("only lets web addresses become links", () => {
    expect(safeUrl("https://example.com/a")).toBe("https://example.com/a");
    expect(safeUrl("javascript:alert(1)")).toBeNull();
    expect(safeUrl("data:text/html,hi")).toBeNull();
    expect(safeUrl("not a url")).toBeNull();
  });

  it("names a source by outlet, publisher, or host", () => {
    const base = {
      id: 1,
      title: "T",
      kind: "article" as const,
      publisher: null,
      outlet: null,
      published_on: null,
    };
    expect(sourceName({ ...base, url: "https://x.example.com/", outlet: "Outlet" })).toBe("Outlet");
    expect(sourceName({ ...base, url: "https://x.example.com/", publisher: "Dome" })).toBe("Dome");
    expect(sourceName({ ...base, url: "https://x.example.com/a" })).toBe("x.example.com");
  });
});
