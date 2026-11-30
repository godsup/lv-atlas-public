import { type MouseEvent, useSyncExternalStore } from "react";

/**
 * The site's few pages, read from the address bar. A handful of routes doesn't need a router
 * library: the History API and one event are enough.
 */
export type Route =
  { page: "map"; story: null } | { page: "map"; story: string } | { page: "corrections" };

const CHANGE = "lv-atlas:navigate";

export function parseRoute(pathname: string): Route {
  const story = /^\/story\/([^/]+)\/?$/.exec(pathname);
  if (story?.[1]) {
    try {
      return { page: "map", story: decodeURIComponent(story[1]) };
    } catch {
      return { page: "map", story: null };
    }
  }
  if (/^\/corrections\/?$/.test(pathname)) return { page: "corrections" };
  return { page: "map", story: null };
}

export function routePath(route: Route): string {
  if (route.page === "corrections") return "/corrections";
  return route.story ? `/story/${encodeURIComponent(route.story)}` : "/";
}

export function navigate(path: string): void {
  if (path === window.location.pathname) return;
  window.history.pushState(null, "", path);
  window.dispatchEvent(new Event(CHANGE));
}

function subscribe(onChange: () => void): () => void {
  window.addEventListener("popstate", onChange);
  window.addEventListener(CHANGE, onChange);
  return () => {
    window.removeEventListener("popstate", onChange);
    window.removeEventListener(CHANGE, onChange);
  };
}

export function usePathname(): string {
  return useSyncExternalStore(subscribe, () => window.location.pathname);
}

/** For <a href> links inside the site: plain clicks stay in the page, others open normally. */
export function followLink(event: MouseEvent<HTMLAnchorElement>): void {
  if (
    event.defaultPrevented ||
    event.button !== 0 ||
    event.metaKey ||
    event.ctrlKey ||
    event.shiftKey ||
    event.altKey
  ) {
    return;
  }
  event.preventDefault();
  navigate(event.currentTarget.pathname);
}
