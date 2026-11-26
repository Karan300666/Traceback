"use client";

import { MailCheck } from "lucide-react";
import { AnimatePresence } from "motion/react";
import Link from "next/link";
import { useState, useTransition, type FormEvent } from "react";

import { FormAlert } from "@/components/auth/form-alert";
import { authInputClass, authLinkClass } from "@/components/auth/styles";
import { SubmitButton } from "@/components/auth/submit-button";
import { FormField } from "@/components/common/form-field";
import { FadePanel } from "@/components/motion/fade-panel";
import { Stagger, StaggerItem } from "@/components/motion/stagger";
import { requestPasswordReset } from "@/lib/actions/auth";
import { failureMessage, MESSAGES, RESET_TTL_TEXT } from "@/lib/messages";
import { isValidEmail } from "@/lib/validation/auth";

export function ForgotPasswordForm() {
  const [pending, startTransition] = useTransition();
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [fieldError, setFieldError] = useState<string | undefined>();
  const [alert, setAlert] = useState<string | null>(null);

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const email = String(new FormData(event.currentTarget).get("email") ?? "").trim();
    setAlert(null);
    if (!isValidEmail(email)) {
      setFieldError("Enter a valid email address.");
      return;
    }
    setFieldError(undefined);
    startTransition(async () => {
      try {
        const result = await requestPasswordReset(email);
        if (result.ok) setSentTo(email);
        else if (result.reason === "invalid_email") setFieldError("Enter a valid email address.");
        else setAlert(failureMessage(result));
      } catch {
        setAlert(MESSAGES.unreachable);
      }
    });
  }

  return (
    <FadePanel>
      <AnimatePresence mode="wait">
        {sentTo ? (
          <FadePanel key="sent">
            <Stagger className="space-y-8">
              <StaggerItem>
                <div className="grid size-14 place-items-center rounded-2xl border border-brand/60 bg-brand/10">
                  <MailCheck className="size-6 text-brand" />
                </div>
              </StaggerItem>
              <StaggerItem className="space-y-2">
                <h1 className="text-4xl font-semibold">Check your inbox</h1>
                <p className="text-muted-foreground">
                  If an account exists for <span className="font-medium text-foreground">{sentTo}</span>, we sent a link
                  to reset your password. It expires in {RESET_TTL_TEXT}.
                </p>
              </StaggerItem>
              <StaggerItem>
                <p className="text-sm text-muted-foreground">
                  Did not get it? Check your spam folder, or{" "}
                  <button type="button" className={authLinkClass} onClick={() => setSentTo(null)}>
                    try again
                  </button>
                  .
                </p>
              </StaggerItem>
            </Stagger>
          </FadePanel>
        ) : (
          <FadePanel key="form">
            <Stagger className="space-y-8">
              <StaggerItem className="space-y-2">
                <h1 className="text-4xl font-semibold">Reset your password</h1>
                <p className="text-muted-foreground">Enter your email, and we will send you a link to choose a new one.</p>
              </StaggerItem>
              <form onSubmit={onSubmit} noValidate className="space-y-5">
                <FormAlert variant="error" message={alert} />
                <StaggerItem>
                  <FormField
                    label="Email"
                    name="email"
                    type="email"
                    autoComplete="email"
                    required
                    disabled={pending}
                    error={fieldError}
                    onChange={() => setFieldError(undefined)}
                    className={authInputClass}
                  />
                </StaggerItem>
                <StaggerItem>
                  <SubmitButton pending={pending}>Send reset link</SubmitButton>
                </StaggerItem>
              </form>
              <StaggerItem>
                <p className="text-center text-sm text-muted-foreground">
                  Remembered it?&nbsp;
                  <Link href="/login" className={authLinkClass}>
                    Log in
                  </Link>
                </p>
              </StaggerItem>
            </Stagger>
          </FadePanel>
        )}
      </AnimatePresence>
    </FadePanel>
  );
}