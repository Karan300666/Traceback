/**
 * The Content Security Policy for every page, built per request by src/proxy.ts.
 *
 * Kept free of imports so `pnpm test` can run it directly with Node. Any new external origin the
 * browser talks to (script, API, WebSocket, image, font) must be added here, or the browser
 * blocks it once the policy is enforced.
 */

export const CSP_REPORT_PATH = "/csp-report";
/** Name of the Reporting API endpoint (Reporting-Endpoints header, report-to directive). */
export const CSP_REPORT_GROUP = "csp-endpoint";

export interface CspOptions {
  nonce: string;
  /** NODE_ENV === "development": Next.js dev needs 'unsafe-eval'. */
  isDev: boolean;
  /** NODE_ENV === "production": adds upgrade-insecure-requests. */
  isProduction: boolean;
  /** NEXT_PUBLIC_WS_URL: its origin is allowed in connect-src. */
  wsUrl?: string;
}

/** A fresh nonce: 16 random bytes, base64 (Web Crypto, works in every runtime). */
export function generateNonce(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return btoa(String.fromCharCode(...bytes));
}

/** CSP_REPORT_ONLY: report-only unless explicitly turned off. */
export function isReportOnly(value: string | undefined): boolean {
  return !["false", "0", "off", "no"].includes((value ?? "").trim().toLowerCase());
}

export function cspHeaderName(reportOnly: boolean): string {
  return reportOnly ? "Content-Security-Policy-Report-Only" : "Content-Security-Policy";
}

/** The ws:// or wss:// origin of a WebSocket URL, or null when it is missing or not a WebSocket URL. */
export function webSocketOrigin(url: string | undefined): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url);
    return parsed.protocol === "ws:" || parsed.protocol === "wss:" ? `${parsed.protocol}//${parsed.host}` : null;
  } catch {
    return null;
  }
}

export function buildCsp({ nonce, isDev, isProduction, wsUrl }: CspOptions): string {
  // connect-src: same origin covers server actions, RSC requests, /telemetry/v1/traces (browser
  // Logfire traces are forwarded by our own route) and the dev hot-reload socket. The browser
  // never calls API_URL directly; the chat WebSocket is the only other origin.
  const connect = ["'self'"];
  const ws = webSocketOrigin(wsUrl);
  if (ws) connect.push(ws);

  const directives: [string, ...string[]][] = [
    ["default-src", "'self'"],
    // 'strict-dynamic': scripts loaded by a nonced script are trusted too (Next.js chunks).
    ["script-src", "'self'", `'nonce-${nonce}'`, "'strict-dynamic'", ...(isDev ? ["'unsafe-eval'"] : [])],
    // 'unsafe-inline' for styles: React SSR writes style attributes, and Motion and GSAP animate
    // through inline styles; a nonce cannot cover style attributes.
    ["style-src", "'self'", "'unsafe-inline'"],
    // No external images: the sidebar avatar shows initials, not a Google profile picture.
    ["img-src", "'self'", "data:", "blob:"],
    // next/font/google downloads the fonts at build time and serves them from our origin.
    ["font-src", "'self'"],
    ["connect-src", ...connect],
    ["object-src", "'none'"],
    ["base-uri", "'self'"],
    ["frame-ancestors", "'none'"],
    // Every form submits through JavaScript; Google sign-in and source connections are plain links.
    ["form-action", "'self'"],
    ["report-uri", CSP_REPORT_PATH],
    ["report-to", CSP_REPORT_GROUP],
  ];
  if (isProduction) directives.push(["upgrade-insecure-requests"]);

  return directives.map((parts) => parts.join(" ")).join("; ");
}
