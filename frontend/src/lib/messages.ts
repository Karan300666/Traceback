import { formatRetryAfter } from "@/lib/format";

export const VERIFICATION_TTL_TEXT = "60 minutes";

export const MESSAGES = {
  unreachable: "We could not reach the server. Please try again.",
  emailFailed: "We could not send the email. Please try again.",
  temporarilyUnavailable: "Sign-in is temporarily unavailable. Please try again in a minute.",
} as const;

/** One message for the failures every auth action can return. */
export function failureMessage(failure: { reason: string; retryAfter?: number }): string {
  switch (failure.reason) {
    case "rate_limited":
      return `Too many attempts. Try again in ${formatRetryAfter(failure.retryAfter)}.`;
    case "temporarily_unavailable":
      return MESSAGES.temporarilyUnavailable;
    default:
      return MESSAGES.unreachable;
  }
}

export const RESET_TTL_TEXT = "30 minutes";

export const LOGIN_NOTICES: Record<string, string> = {
  session_ended: "You were signed out because your password changed or your sessions were ended.",
  signed_out_everywhere: "You have been signed out of all devices.",
};

export const SIGN_IN_CODE_TTL_TEXT = "10 minutes";

export const LOGIN_ERRORS: Record<string, string> = {
  google_cancelled: "Google sign-in was cancelled.",
  google_failed: "We could not sign you in with Google. Please try again.",
  google_email_unverified: "Your Google account's email is not verified, so it cannot be used to sign in.",
  google_conflict: "This email is already linked to a different Google account.",
  google_unavailable: "Google sign-in is not available right now.",
  rate_limited: "Too many sign-in attempts. Please wait a few minutes.",
};