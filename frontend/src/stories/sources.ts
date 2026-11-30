import type { Source } from "../api/stories.ts";

/** Only web links may become clickable; anything else is shown as plain text. */
export function safeUrl(url: string): string | null {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" || parsed.protocol === "http:" ? parsed.href : null;
  } catch {
    return null;
  }
}

/** Who a source comes from: the outlet, the publisher, or failing both the web address. */
export function sourceName(source: Source): string {
  if (source.outlet) return source.outlet;
  if (source.publisher) return source.publisher;
  try {
    return new URL(source.url).hostname;
  } catch {
    return source.url;
  }
}
