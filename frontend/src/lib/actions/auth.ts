"use server";

import { cookies } from "next/headers";
import { redirect, RedirectType } from "next/navigation";

import { safeNextPath } from "@/lib/safe-redirect";
import { authedDelete, authedPost, internalPost, type ApiResult } from "@/lib/server/api";
import {
  clearSessionCookies,
  getSession,
  REFRESH_COOKIE,
  setSessionCookies,
  type TokenResponse,
} from "@/lib/server/session";
import {
  hasErrors,
  isValidEmail,
  validateChangePassword,
  validateLogin,
  validatePassword,
  validateSignup,
  type ChangePasswordField,
  type FieldErrors,
  type SignupField,
} from "@/lib/validation/auth";
import { getCurrentUser } from "@/lib/server/user"

type Failure<R extends string> = { ok: false; reason: R; retryAfter?: number };
type Common = "rate_limited" | "temporarily_unavailable" | "unavailable";

export type SignupResult =
  | { ok: true; emailSent: boolean }
  | { ok: false; reason: "invalid"; fieldErrors: FieldErrors<SignupField> }
  | Failure<Common>;
export type VerifyEmailResult = { ok: true } | Failure<"invalid" | Common>;
export type ResendVerificationResult = { ok: true } | Failure<"invalid_email" | Common>;
export type LoginResult =
  | { ok: true; redirectTo: string }
  | Failure<"invalid" | "invalid_credentials" | "email_not_verified" | Common>;

const TOKEN_PATTERN = /^[A-Za-z0-9_-]{10,200}$/;
const CODE_PATTERN = /^\d{6}$/;
const asString = (value: unknown): string => (typeof value === "string" ? value : "");

function commonFailure(result: ApiResult<unknown>): Failure<Common> {
  if (result.status === 429) return { ok: false, reason: "rate_limited", retryAfter: !result.ok ? result.retryAfter : undefined };
  if (result.status === 503) return { ok: false, reason: "temporarily_unavailable" };
  return { ok: false, reason: "unavailable" };
}

export async function signup(input: { name: unknown; email: unknown; password: unknown }): Promise<SignupResult> {
  const data = { name: asString(input.name), email: asString(input.email), password: asString(input.password) };
  const fieldErrors = validateSignup(data);
  if (hasErrors(fieldErrors)) return { ok: false, reason: "invalid", fieldErrors };

  const result = await internalPost("/auth/signup", {
    name: data.name.trim(),
    email: data.email.trim(),
    password: data.password,
  });
  if (result.ok) return { ok: true, emailSent: true };
  if (result.status === 502) return { ok: true, emailSent: false };
  if (result.status === 422) {
    return { ok: false, reason: "invalid", fieldErrors: { email: "Enter a valid email address." } };
  }
  return commonFailure(result);
}

export async function verifyEmail(token: unknown): Promise<VerifyEmailResult> {
  const value = asString(token);
  if (!TOKEN_PATTERN.test(value)) return { ok: false, reason: "invalid" };

  const result = await internalPost<TokenResponse>("/auth/verify-email", { token: value });
  if (result.ok) {
    await setSessionCookies(result.data);
    return { ok: true };
  }
  if (result.status === 400 || result.status === 422) return { ok: false, reason: "invalid" };
  return commonFailure(result);
}

export async function verifyEmailCode(input: { email: unknown; code: unknown }): Promise<VerifyEmailResult> {
  const email = asString(input.email).trim();
  const code = asString(input.code).replace(/\s/g, "");
  if (!isValidEmail(email) || !CODE_PATTERN.test(code)) return { ok: false, reason: "invalid" };

  const result = await internalPost<TokenResponse>("/auth/verify-email/code", { email, code });
  if (result.ok) {
    await setSessionCookies(result.data);
    return { ok: true };
  }
  if (result.status === 400 || result.status === 422) return { ok: false, reason: "invalid" };
  return commonFailure(result);
}

export async function resendVerification(email: unknown): Promise<ResendVerificationResult> {
  const value = asString(email).trim();
  if (!isValidEmail(value)) return { ok: false, reason: "invalid_email" };

  const result = await internalPost("/auth/resend-verification", { email: value });
  if (result.ok) return { ok: true };
  if (result.status === 422) return { ok: false, reason: "invalid_email" };
  return commonFailure(result);
}

export async function login(input: { email: unknown; password: unknown; next: unknown }): Promise<LoginResult> {
  const email = asString(input.email).trim();
  const password = asString(input.password);
  if (hasErrors(validateLogin({ email, password }))) return { ok: false, reason: "invalid" };

  const result = await internalPost<TokenResponse>("/auth/login", { email, password });
  if (result.ok) {
    await setSessionCookies(result.data);
    return { ok: true, redirectTo: safeNextPath(asString(input.next)) ?? "/chat" };
  }
  if (result.status === 401 || result.status === 422) return { ok: false, reason: "invalid_credentials" };
  if (result.status === 403) return { ok: false, reason: "email_not_verified" };
  return commonFailure(result);
}

export async function logout(): Promise<void> {
  const refresh = (await cookies()).get(REFRESH_COOKIE)?.value;
  if (refresh) {
    await internalPost("/auth/logout", { refresh_token: refresh }); // best effort
  }
  await clearSessionCookies();
  redirect("/login");
}

export type ForgotPasswordResult = { ok: true } | Failure<"invalid_email" | Common>;
export type ResetPasswordResult =
  | { ok: true }
  | { ok: false; reason: "invalid_password"; message: string }
  | Failure<"invalid" | Common>;
export type ChangePasswordResult =
  | { ok: true }
  | { ok: false; reason: "invalid"; fieldErrors: FieldErrors<ChangePasswordField> }
  | Failure<"unauthorized" | Common>;

export async function requestPasswordReset(email: unknown): Promise<ForgotPasswordResult> {
  const value = asString(email).trim();
  if (!isValidEmail(value)) return { ok: false, reason: "invalid_email" };

  const result = await internalPost("/auth/password/forgot", { email: value });
  if (result.ok) return { ok: true };
  if (result.status === 422) return { ok: false, reason: "invalid_email" };
  return commonFailure(result);
}

export async function resetPassword(input: { token: unknown; password: unknown }): Promise<ResetPasswordResult> {
  const token = asString(input.token);
  const password = asString(input.password);
  if (!TOKEN_PATTERN.test(token)) return { ok: false, reason: "invalid" };
  const rule = validatePassword(password);
  if (rule) return { ok: false, reason: "invalid_password", message: rule };

  const result = await internalPost<TokenResponse>("/auth/password/reset", { token, password });
  if (result.ok) {
    await setSessionCookies(result.data);
    return { ok: true };
  }
  if (result.status === 400) return { ok: false, reason: "invalid" };
  if (result.status === 422) {
    return { ok: false, reason: "invalid_password", message: "Use 8 or more characters." };
  }
  return commonFailure(result);
}

export async function changePassword(input: {
  currentPassword: unknown;
  newPassword: unknown;
}): Promise<ChangePasswordResult> {
  const data = { currentPassword: asString(input.currentPassword), newPassword: asString(input.newPassword) };
  const fieldErrors = validateChangePassword(data);
  if (hasErrors(fieldErrors)) return { ok: false, reason: "invalid", fieldErrors };

  const session = await getSession();
  if (!session) return { ok: false, reason: "unauthorized" };

  const result = await authedPost(
    "/auth/password/change",
    { current_password: data.currentPassword, new_password: data.newPassword },
    session.accessToken,
  );
  if (result.ok) return { ok: true };
  if (result.status === 400) {
    return { ok: false, reason: "invalid", fieldErrors: { currentPassword: "Your current password is incorrect." } };
  }
  if (result.status === 409) {
    return {
      ok: false,
      reason: "invalid",
      fieldErrors: { newPassword: "Your new password must be different from your current one." },
    };
  }
  if (result.status === 422) {
    return { ok: false, reason: "invalid", fieldErrors: { newPassword: "Use 8 or more characters." } };
  }
  if (result.status === 401) return { ok: false, reason: "unauthorized" };
  return commonFailure(result);
}

/** Ends every session, including this one. Redirects on success, returns a failure otherwise. */
export async function logoutEverywhere(): Promise<Failure<Common>> {
  const session = await getSession();
  if (session) {
    const result = await authedPost("/auth/logout-all", {}, session.accessToken);
    // 401 means this session was already ended: just finish signing out here.
    if (!result.ok && result.status !== 401) return commonFailure(result);
  }
  await clearSessionCookies();
  redirect("/login?reason=signed_out_everywhere");
}

export type SignInCodeRequestResult = { ok: true } | Failure<"invalid_email" | Common>;
export type SignInCodeVerifyResult = { ok: true; redirectTo: string } | Failure<"invalid" | Common>;

export async function requestSignInCode(email: unknown): Promise<SignInCodeRequestResult> {
  const value = asString(email).trim();
  if (!isValidEmail(value)) return { ok: false, reason: "invalid_email" };

  const result = await internalPost("/auth/sign-in-code", { email: value });
  if (result.ok) return { ok: true };
  if (result.status === 422) return { ok: false, reason: "invalid_email" };
  return commonFailure(result);
}

export async function verifySignInCode(input: {
  email: unknown;
  code: unknown;
  next: unknown;
}): Promise<SignInCodeVerifyResult> {
  const email = asString(input.email).trim();
  const code = asString(input.code).replace(/\s/g, "");
  if (!isValidEmail(email) || !CODE_PATTERN.test(code)) return { ok: false, reason: "invalid" };

  const result = await internalPost<TokenResponse>("/auth/sign-in-code/verify", { email, code });
  if (result.ok) {
    await setSessionCookies(result.data);
    return { ok: true, redirectTo: safeNextPath(asString(input.next)) ?? "/chat" };
  }
  if (result.status === 400 || result.status === 422) return { ok: false, reason: "invalid" };
  return commonFailure(result);
}

/** Lets an account without a password set one by proving its email. */
export async function sendSetPasswordLink(): Promise<{ ok: true } | Failure<"unauthorized" | Common>> {
  const current = await getCurrentUser();
  if (current.status !== "ok") {
    return { ok: false, reason: current.status === "unauthorized" ? "unauthorized" : "unavailable" };
  }
  const result = await internalPost("/auth/password/forgot", { email: current.user.email });
  if (result.ok) return { ok: true };
  return commonFailure(result);
}

export type DeletionCodeResult = { ok: true } | Failure<"unauthorized" | "has_password" | "email_failed" | Common>;
export type DeleteAccountResult = Failure<
  "email_mismatch" | "password_required" | "code_required" | "wrong_password" | "wrong_code" | "unauthorized" | Common
>;

/** Accounts without a password confirm deletion with a 6-digit code sent by email. */
export async function requestAccountDeletionCode(): Promise<DeletionCodeResult> {
  const session = await getSession();
  if (!session) return { ok: false, reason: "unauthorized" };

  const result = await authedPost("/auth/account/deletion-code", {}, session.accessToken);
  if (result.ok) return { ok: true };
  if (result.status === 401) return { ok: false, reason: "unauthorized" };
  if (result.status === 409) return { ok: false, reason: "has_password" };
  if (result.status === 502) return { ok: false, reason: "email_failed" };
  return commonFailure(result);
}

/** Deletes the account for good. Redirects home on success, returns a failure otherwise. */
export async function deleteAccount(input: {
  confirmEmail: unknown;
  currentPassword: unknown;
  code: unknown;
}): Promise<DeleteAccountResult> {
  const session = await getSession();
  if (!session) return { ok: false, reason: "unauthorized" };
  const current = await getCurrentUser();
  if (current.status !== "ok") {
    return { ok: false, reason: current.status === "unauthorized" ? "unauthorized" : "unavailable" };
  }
  if (asString(input.confirmEmail).trim() !== current.user.email) return { ok: false, reason: "email_mismatch" };

  let body: { current_password: string } | { code: string };
  if (current.user.has_password) {
    const password = asString(input.currentPassword);
    if (!password) return { ok: false, reason: "password_required" };
    body = { current_password: password };
  } else {
    const code = asString(input.code).replace(/\s/g, "");
    if (!CODE_PATTERN.test(code)) return { ok: false, reason: "code_required" };
    body = { code };
  }

  const result = await authedDelete("/auth/account", session.accessToken, body);
  // 404: the account is already gone (e.g. a second click); finish signing out here too.
  if (!result.ok && result.status !== 404) {
    if (result.status === 400) {
      return { ok: false, reason: current.user.has_password ? "wrong_password" : "wrong_code" };
    }
    if (result.status === 422) {
      return { ok: false, reason: current.user.has_password ? "password_required" : "code_required" };
    }
    if (result.status === 401) return { ok: false, reason: "unauthorized" };
    return commonFailure(result);
  }
  await clearSessionCookies();
  redirect("/?notice=account_deleted", RedirectType.replace); // Back must not return to Settings
}
