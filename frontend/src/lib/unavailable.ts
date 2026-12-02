import { safeNextPath } from "@/lib/safe-redirect";

/** The page shown while the backend is down (app/unavailable). */
export const UNAVAILABLE_PATH = "/unavailable";

/** Set by the proxy on app routes: the path and query of the page being loaded. */
export const PATH_HEADER = "x-traceback-path";

/** Where the unavailable page sends the user back to, if anywhere safe. */
export function returnPath(from: string | null | undefined): string | null {
  const path = safeNextPath(from);
  if (!path) return null;
  const { pathname } = new URL(path, "http://localhost");
  // Never back to this page itself (a loop).
  if (pathname === UNAVAILABLE_PATH || pathname.startsWith(`${UNAVAILABLE_PATH}/`)) return null;
  return path;
}

/** /unavailable, with ?from= when there is a safe page to come back to. */
export function unavailableUrl(from: string | null | undefined): string {
  const path = returnPath(from);
  return path ? `${UNAVAILABLE_PATH}?from=${encodeURIComponent(path)}` : UNAVAILABLE_PATH;
}
