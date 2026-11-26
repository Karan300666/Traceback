const BLOCKED = ["/login", "/signup", "/verify-email"];
const BASE = "http://localhost";

export function safeNextPath(value: string | null | undefined): string | null {
  if (!value || !value.startsWith("/") || value.startsWith("//") || value.startsWith("/\\")) return null;
  try {
    const url = new URL(value, BASE);
    if (url.origin !== BASE) return null;
    if (BLOCKED.some((path) => url.pathname === path || url.pathname.startsWith(`${path}/`))) return null;
    return `${url.pathname}${url.search}${url.hash}`;
  } catch {
    return null;
  }
}