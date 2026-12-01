import { type MouseEvent, useSyncExternalStore } from "react";

/**
 * The site's few pages, read from the address bar. A handful of routes doesn't need a router
 * library: the History API and one event are enough.
 */
export type AdminView = "queue" | "candidate" | "submit" | "sources" | "corrections" | "dashboard";

export type Route =
  | { page: "map"; story: null }
  | { page: "map"; story: string }
  | { page: "corrections" }
  | { page: "admin"; view: AdminView; id: number | null };

const ADMIN_VIEWS: Record<string, AdminView> = {
  submit: "submit",
  sources: "sources",
  corrections: "corrections",
  dashboard: "dashboard",
};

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
  const admin = /^\/admin(?:\/([a-z]+)(?:\/(\d+))?)?\/?$/.exec(pathname);
  if (admin) {
    const [, section, id] = admin;
    if (section === "candidates" && id) return { page: "admin", view: "candidate", id: Number(id) };
    const view = section ? ADMIN_VIEWS[section] : "queue";
    if (view) return { page: "admin", view, id: null };
  }
  return { page: "map", story: null };
}

export function routePath(route: Route): string {
  if (route.page === "corrections") return "/corrections";
  if (route.page === "admin") {
    if (route.view === "candidate") return `/admin/candidates/${route.id ?? ""}`;
    return route.view === "queue" ? "/admin" : `/admin/${route.view}`;
  }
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
