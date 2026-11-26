"use client";

import { AnimatePresence } from "motion/react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useRef, useState, useTransition, type FormEvent } from "react";

import { EmailCodeSignIn } from "@/components/auth/email-code-sign-in";
import { FormAlert } from "@/components/auth/form-alert";
import { AuthDivider, GoogleButton } from "@/components/auth/google-button";
import { PasswordField } from "@/components/auth/password-field";
import { authInputClass, authLinkClass } from "@/components/auth/styles";
import { SubmitButton } from "@/components/auth/submit-button";
import { FormField } from "@/components/common/form-field";
import { FadePanel } from "@/components/motion/fade-panel";
import { Stagger, StaggerItem } from "@/components/motion/stagger";
import { login } from "@/lib/actions/auth";
import { failureMessage, LOGIN_ERRORS, LOGIN_NOTICES, MESSAGES } from "@/lib/messages";
import { hasErrors, validateLogin, type FieldErrors, type LoginField } from "@/lib/validation/auth";

type Notice = { variant: "error" | "success"; message: string } | null;
const FIELD_ORDER: LoginField[] = ["email", "password"];

function initialNotice(reason: string | null, error: string | null): Notice {
  if (error && LOGIN_ERRORS[error]) return { variant: "error", message: LOGIN_ERRORS[error] };
  if (reason && LOGIN_NOTICES[reason]) return { variant: "success", message: LOGIN_NOTICES[reason] };
  return null;
}

function PasswordSignIn({ next, onUseCode }: { next: string | null; onUseCode: () => void }) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const formRef = useRef<HTMLFormElement>(null);
  const [pending, startTransition] = useTransition();
  const [errors, setErrors] = useState<FieldErrors<LoginField>>({});
  const [notice, setNotice] = useState<Notice>(() =>
    initialNotice(searchParams.get("reason"), searchParams.get("error")),
  );
  const [unverified, setUnverified] = useState(false);
  const [signedIn, setSignedIn] = useState(false);
  const busy = pending || signedIn;

  function clearError(field: LoginField) {
    return () => setErrors((previous) => (previous[field] ? { ...previous, [field]: undefined } : previous));
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const email = String(data.get("email") ?? "");
    const password = String(data.get("password") ?? "");

    const clientErrors = validateLogin({ email, password });
    setErrors(clientErrors);
    setNotice(null);
    setUnverified(false);
    if (hasErrors(clientErrors)) {
      const first = FIELD_ORDER.find((field) => clientErrors[field]);
      if (first) (formRef.current?.elements.namedItem(first) as HTMLElement | null)?.focus();
      return;
    }

    startTransition(async () => {
      try {
        const result = await login({ email, password, next });
        if (result.ok) {
          setSignedIn(true);
          setNotice({ variant: "success", message: "Signed in. Taking you to your workspace." });
          router.replace(result.redirectTo);
          return;
        }
        if (result.reason === "invalid" || result.reason === "invalid_credentials") {
          setNotice({ variant: "error", message: "Incorrect email or password." });
        } else if (result.reason === "email_not_verified") {
          setUnverified(true);
          setNotice({ variant: "error", message: "Verify your email before logging in. Check your inbox for our email." });
        } else {
          setNotice({ variant: "error", message: failureMessage(result) });
        }
      } catch {
        setNotice({ variant: "error", message: MESSAGES.unreachable });
      }
    });
  }

  return (
    <Stagger className="space-y-6">
      <StaggerItem className="space-y-2">
        <h1 className="text-4xl font-semibold">Welcome back</h1>
        <p className="text-muted-foreground">
          {next ? "Log in to continue where you left off." : "Log in to continue to your workspace."}
        </p>
      </StaggerItem>

      <FormAlert variant={notice?.variant ?? "error"} message={notice?.message ?? null} />

      <StaggerItem>
        <GoogleButton next={next} />
      </StaggerItem>
      <AuthDivider />

      <form ref={formRef} onSubmit={onSubmit} noValidate className="space-y-5">
        {unverified && (
          <p className="text-sm text-muted-foreground">
            Lost the email?{" "}
            <Link href="/verify-email" className={authLinkClass}>
              Verify with a code
            </Link>
          </p>
        )}
        <StaggerItem>
          <FormField
            label="Email"
            name="email"
            type="email"
            autoComplete="email"
            required
            disabled={busy}
            error={errors.email}
            onChange={clearError("email")}
            className={authInputClass}
          />
        </StaggerItem>
        <StaggerItem>
          <PasswordField
            label="Password"
            name="password"
            autoComplete="current-password"
            required
            disabled={busy}
            error={errors.password}
            onChange={clearError("password")}
            className={authInputClass}
          />
        </StaggerItem>
        <div className="-mt-2 flex justify-end">
          <Link
            href="/forgot-password"
            className="text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
          >
            Forgot password?
          </Link>
        </div>
        <StaggerItem>
          <SubmitButton pending={busy}>Log in</SubmitButton>
        </StaggerItem>
      </form>

      <StaggerItem className="space-y-3 text-center text-sm text-muted-foreground">
        <p>
          <button type="button" className={authLinkClass} onClick={onUseCode}>
            Email me a sign-in code instead
          </button>
        </p>
        <p>
          No account yet?&nbsp;
          <Link href="/signup" className={authLinkClass}>
            Create one
          </Link>
        </p>
      </StaggerItem>
    </Stagger>
  );
}

function LoginFormContent() {
  const next = useSearchParams().get("next");
  const [mode, setMode] = useState<"password" | "code">("password");

  return (
    <AnimatePresence mode="wait">
      {mode === "password" ? (
        <FadePanel key="password">
          <PasswordSignIn next={next} onUseCode={() => setMode("code")} />
        </FadePanel>
      ) : (
        <FadePanel key="code">
          <EmailCodeSignIn next={next} onUsePassword={() => setMode("password")} />
        </FadePanel>
      )}
    </AnimatePresence>
  );
}

export function LoginForm() {
  return (
    <FadePanel>
      <Suspense fallback={null}>
        <LoginFormContent />
      </Suspense>
    </FadePanel>
  );
}