import { describe, expect, it } from "vitest";
import en from "./locales/en.json";
import lv from "./locales/lv.json";

const LOCALES: Record<string, object> = { lv, en };

// Languages have different plural forms (lv: zero/one/other, ru: one/few/many/other), so
// "key_one" and "key_other" count as the same key when comparing locales.
const PLURAL_SUFFIX = /_(zero|one|two|few|many|other)$/;

function leaves(node: object, prefix = ""): [string, unknown][] {
  return Object.entries(node).flatMap(([key, value]): [string, unknown][] => {
    const path = prefix ? `${prefix}.${key}` : key;
    return value !== null && typeof value === "object" ? leaves(value, path) : [[path, value]];
  });
}

function baseKeys(locale: object): string[] {
  const keys = leaves(locale).map(([path]) => path.replace(PLURAL_SUFFIX, ""));
  return [...new Set(keys)].sort();
}

describe("locale files", () => {
  it.each(Object.keys(LOCALES).filter((name) => name !== "lv"))(
    "%s has exactly the keys lv has",
    (name) => {
      expect(baseKeys(LOCALES[name])).toEqual(baseKeys(lv));
    },
  );

  it.each(Object.keys(LOCALES))("%s has only non-empty strings", (name) => {
    const bad = leaves(LOCALES[name])
      .filter(([, value]) => typeof value !== "string" || value.trim() === "")
      .map(([path]) => path);
    expect(bad).toEqual([]);
  });
});
