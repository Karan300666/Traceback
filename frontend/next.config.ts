import type { NextConfig } from "next";

const isProduction = process.env.NODE_ENV === "production";

/**
 * Security headers on every response (pages, route handlers and static files). The CSP itself is
 * per request, with a nonce, in src/proxy.ts (built by src/lib/security/csp.ts).
 */
const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), browsing-topics=()" },
  // No preload: that is hard to undo and needs a separate decision.
  ...(isProduction ? [{ key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains" }] : []),
];

/**
 * Pages whose URL carries a secret in its query string (?token=, or ?code=&state= on OAuth
 * callbacks): never send it to another site as a referrer. Listed after the defaults, so this
 * Referrer-Policy wins.
 */
const NO_REFERRER_PATHS = [
  "/verify-email",
  "/reset-password",
  "/auth/google/callback",
  "/google/callback",
  "/connect/:provider/callback",
];

const nextConfig: NextConfig = {
  // No cacheComponents / partialPrefetching: their prebuilt page shells cannot carry the
  // per-request CSP nonce, so every page renders on request (the root layout reads headers()).
  poweredByHeader: false,
  async headers() {
    return [
      { source: "/:path*", headers: securityHeaders },
      ...NO_REFERRER_PATHS.map((source) => ({
        source,
        headers: [{ key: "Referrer-Policy", value: "no-referrer" }],
      })),
    ];
  },
};

export default nextConfig;
