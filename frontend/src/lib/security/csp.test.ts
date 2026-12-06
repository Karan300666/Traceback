// Run with `pnpm test` (Node's built-in test runner; Node 24 runs TypeScript directly).
import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { buildCsp, cspHeaderName, generateNonce, isReportOnly, webSocketOrigin } from "./csp.ts";

function directives(csp: string): Map<string, string[]> {
  return new Map(
    csp.split("; ").map((part) => {
      const [name, ...values] = part.split(" ");
      return [name, values];
    }),
  );
}

const base = { nonce: "abc123==", isDev: false, isProduction: true, wsUrl: "wss://api.example.com/ws/chat" };

describe("buildCsp", () => {
  it("puts the nonce and strict-dynamic in script-src", () => {
    const script = directives(buildCsp(base)).get("script-src");
    assert.deepEqual(script, ["'self'", "'nonce-abc123=='", "'strict-dynamic'"]);
  });

  it("allows unsafe-eval in development only", () => {
    assert.ok(directives(buildCsp({ ...base, isDev: true, isProduction: false })).get("script-src")?.includes("'unsafe-eval'"));
    assert.ok(!directives(buildCsp(base)).get("script-src")?.includes("'unsafe-eval'"));
  });

  it("upgrades insecure requests in production only", () => {
    assert.ok(directives(buildCsp(base)).has("upgrade-insecure-requests"));
    assert.ok(!directives(buildCsp({ ...base, isDev: true, isProduction: false })).has("upgrade-insecure-requests"));
  });

  it("builds connect-src from the WebSocket URL", () => {
    assert.deepEqual(directives(buildCsp(base)).get("connect-src"), ["'self'", "wss://api.example.com"]);
    assert.deepEqual(directives(buildCsp({ ...base, wsUrl: "ws://localhost:8000/ws/chat" })).get("connect-src"), [
      "'self'",
      "ws://localhost:8000",
    ]);
    assert.deepEqual(directives(buildCsp({ ...base, wsUrl: undefined })).get("connect-src"), ["'self'"]);
  });

  it("locks down objects, framing, base and forms, and sends reports", () => {
    const d = directives(buildCsp(base));
    assert.deepEqual(d.get("object-src"), ["'none'"]);
    assert.deepEqual(d.get("frame-ancestors"), ["'none'"]);
    assert.deepEqual(d.get("base-uri"), ["'self'"]);
    assert.deepEqual(d.get("form-action"), ["'self'"]);
    assert.deepEqual(d.get("report-uri"), ["/csp-report"]);
    assert.deepEqual(d.get("report-to"), ["csp-endpoint"]);
  });
});

describe("webSocketOrigin", () => {
  it("keeps only ws:// and wss:// origins", () => {
    assert.equal(webSocketOrigin("wss://api.example.com:8443/ws/chat?x=1"), "wss://api.example.com:8443");
    assert.equal(webSocketOrigin("https://api.example.com"), null);
    assert.equal(webSocketOrigin("not a url"), null);
    assert.equal(webSocketOrigin(undefined), null);
  });
});

describe("report-only switch", () => {
  it("is report-only unless turned off", () => {
    assert.equal(isReportOnly(undefined), true);
    assert.equal(isReportOnly("true"), true);
    assert.equal(isReportOnly("false"), false);
    assert.equal(isReportOnly(" OFF "), false);
    assert.equal(cspHeaderName(true), "Content-Security-Policy-Report-Only");
    assert.equal(cspHeaderName(false), "Content-Security-Policy");
  });
});

describe("generateNonce", () => {
  it("returns 16 random bytes in base64, different each time", () => {
    const nonce = generateNonce();
    assert.equal(Buffer.from(nonce, "base64").length, 16);
    assert.notEqual(nonce, generateNonce());
  });
});
