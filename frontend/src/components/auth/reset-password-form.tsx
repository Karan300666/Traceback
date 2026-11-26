"use client";

import { AnimatePresence } from "motion/react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState, useTransition, type FormEvent } from "react";

import { FormAlert } from "@/components/auth/form-alert";
import { PasswordField } from "@/components/auth/password-field";
import { authInputClass } from "@/components/auth/styles";
import { SubmitButton } from "@/components/auth/submit-button";
import { VerifiedRedirect } from "@/components/auth/verified-redirect";
import { FadePanel } from "@/components/motion/fade-panel";
import { Stagger, StaggerItem } from "@/components/motion/stagger";
import { Button } from "@/components/ui/button";
import { resetPassword } from "@/lib/actions/auth";
import { failureMessage, MESSAGES } from "@/lib/messages";
import { PASSWORD_MIN, validatePassword } from "@/lib/validation/auth";

type Step = "form" | "done" | "invalid";

function ResetPasswordContent() {
  const searchParams = useSearchParams();
  const [token] = useState(() => searchParams.get("token"));
  const [step, setStep] = useState<Step>(token ? "form" : "invalid");
  const [fieldError, setFieldError] = useState<string | undefined>();
  const [alert, setAlert] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  useEffect(() => {
    if (token) window.history.replaceState(null, "", "/reset-password");
  }, [token]);

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const password = String(new FormData(event.currentTarget).get("password") ?? "");
    setAlert(null);
    const rule = validatePassword(password);
    if (rule) {
      setFieldError(rule);
      return;
    }
    setFieldError(undefined);
    startTransition(async () => {
      try {
        const result = await resetPassword({ token, password });
        if (result.ok) setStep("done");
        else if (result.reason === "invalid") setStep("invalid");
        else if (result.reason === "invalid_password") setFieldError(result.message);
        else setAlert(failureMessage(result));
      } catch {
        setAlert(MESSAGES.unreachable);
      }
    });
  }

  return (
    <AnimatePresence mode="wait">
      {step === "form" && (
        <FadePanel key="form">
          <Stagger className="space-y-8">
            <StaggerItem className="space-y-2">
              <h1 className="text-4xl font-semibold">Choose a new password</h1>
              <p className="text-muted-foreground">Every device signed in to your account will be signed out.</p>
            </StaggerItem>
            <form onSubmit={onSubmit} noValidate className="space-y-5">
              <FormAlert variant="error" message={alert} />
              <StaggerItem>
                <PasswordField
                  label="New password"
                  name="password"
                  autoComplete="new-password"
                  required
                  disabled={pending}
                  hint={`At least ${PASSWORD_MIN} characters.`}
                  error={fieldError}
                  onChange={() => setFieldError(undefined)}
                  className={authInputClass}
                />
              </StaggerItem>
              <StaggerItem>
                <SubmitButton pending={pending}>Set new password</SubmitButton>
              </StaggerItem>
            </form>
          </Stagger>
        </FadePanel>
      )}

      {step === "done" && (
        <FadePanel key="done">
          <VerifiedRedirect
            title="Password updated"
            body="You're signed in here, and every other device was signed out."
          />
        </FadePanel>
      )}

      {step === "invalid" && (
        <FadePanel key="invalid">
          <Stagger className="space-y-8">
            <StaggerItem className="space-y-2">
              <h1 className="text-4xl font-semibold">This link no longer works</h1>
              <p className="text-muted-foreground">
                Reset links work once and expire after 30 minutes. Request a new one to continue.
              </p>
            </StaggerItem>
            <StaggerItem>
              <Button
                render={<Link href="/forgot-password" replace />}
                nativeButton={false}
                className="h-12 w-full rounded-xl text-base"
              >
                Request a new link
              </Button>
            </StaggerItem>
          </Stagger>
        </FadePanel>
      )}
    </AnimatePresence>
  );
}

export function ResetPasswordForm() {
  return (
    <FadePanel>
      <Suspense fallback={null}>
        <ResetPasswordContent />
      </Suspense>
    </FadePanel>
  );
}