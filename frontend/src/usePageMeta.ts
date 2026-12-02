import { useEffect } from "react";
import i18n from "./i18n.ts";

function setDescription(text: string): void {
  let tag = document.querySelector<HTMLMetaElement>('meta[name="description"]');
  if (!tag) {
    tag = document.createElement("meta");
    tag.name = "description";
    document.head.appendChild(tag);
  }
  tag.content = text;
}

/** The tab title ("Page · lv-atlas") and the description, for each page as it shows. Share
 * bots get their own tags from the backend; this is for browsers and search engines. */
export function usePageMeta(title: string | null, description?: string, enabled = true): void {
  useEffect(() => {
    if (!enabled) return;
    const name = i18n.t("app.name");
    document.title = title ? `${title} · ${name}` : name;
    setDescription(description ?? i18n.t("app.tagline"));
  }, [title, description, enabled]);
}
