import { describe, expect, it } from "vitest";
import { aircraftLayer } from "../test/fixtures.ts";
import { contactFeatures, contactsInView, knotsToKmh, typeName } from "./military.ts";

const [latvian, faraway] = aircraftLayer.contacts;

describe("military contacts", () => {
  it("turns icons to the heading, and uses a diamond when it isn't known", () => {
    const { features } = contactFeatures("aircraft", aircraftLayer.contacts);
    expect(features.map((f) => f.properties)).toEqual([
      { id: "502c01", icon: "military-aircraft-directed", heading: 90, label: "LAF1" },
      { id: "ae0001", icon: "military-aircraft-still", heading: 0, label: "FAR1" },
    ]);
  });

  it("lists what is in view by name, the nameless last", () => {
    const nameless = { ...latvian!, id: "x", name: null, registration: null };
    const second = { ...latvian!, id: "y", name: "AAA" };
    const listed = contactsInView(
      [nameless, faraway!, latvian!, second],
      [
        [20, 55],
        [28, 58],
      ],
    );
    expect(listed.map((c) => c.id)).toEqual(["y", "502c01", "x"]);
    expect(contactsInView(aircraftLayer.contacts, null)).toHaveLength(2);
  });

  it("names common types and falls back to the code", () => {
    expect(typeName("K35R")).toBe("KC-135R Stratotanker");
    expect(typeName("ZZZZ")).toBe("ZZZZ");
    expect(typeName(null)).toBeNull();
    expect(knotsToKmh(400)).toBe(741);
  });
});
