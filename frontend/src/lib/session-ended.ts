/**
 * /session-ended is a route handler that clears the session cookies, so it needs a full
 * page load rather than a client-side navigation.
 */
export function goToSessionEnded(): void {
  window.location.assign(new URL("/session-ended", window.location.href));
}
