import type { Localized } from "../api/stories.ts";
import { DEFAULT_LANGUAGE, type Language } from "../i18n.ts";

/** Story text in the UI language, falling back to Latvian (every story has both, by rule). */
export function pick(text: Localized | null | undefined, language: Language): string {
  if (!text) return "";
  return text[language] ?? text[DEFAULT_LANGUAGE] ?? Object.values(text)[0] ?? "";
}

/** A date (and optionally time) in the UI language, in Latvia's time zone. */
export function formatDate(value: string, language: Language, withTime = false): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(language === "lv" ? "lv-LV" : "en-GB", {
    dateStyle: "long",
    ...(withTime ? { timeStyle: "short" } : {}),
    timeZone: "Europe/Riga",
  }).format(date);
}
