/**
 * Browser tracing with the Logfire browser SDK. Records only the "chat_reply_client" span
 * (src/lib/telemetry/reply-timer.ts): no automatic fetch/page instrumentation, no RUM, no
 * error capture, so no URLs or page content leave the browser.
 *
 * Off unless NEXT_PUBLIC_LOGFIRE_BROWSER=on. Traces go to our own /telemetry/v1/traces route,
 * which checks the session and adds the server-only LOGFIRE_TOKEN: no token in the browser.
 */
if (process.env.NEXT_PUBLIC_LOGFIRE_BROWSER === "on") {
    void import("@pydantic/logfire-browser")
        .then((logfire) => {
            logfire.configure({
                traceUrl: "/telemetry/v1/traces",
                serviceName: "traceback-browser",
                environment: process.env.NODE_ENV,
                autoInstrumentations: false,
                captureGlobalErrors: false,
            });
        })
        .catch(() => undefined); // tracing must never break the app
}
