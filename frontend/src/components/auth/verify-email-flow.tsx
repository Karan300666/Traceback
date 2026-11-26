"use client";

import { MailCheck } from "lucide-react";
import { AnimatePresence } from "motion/react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState, useTransition, type FormEvent } from "react";

import { CodeVerifyForm } from "@/components/auth/code-verify-form";
import { FormAlert } from "@/components/auth/form-alert";
import { authInputClass, authLinkClass } from "@/components/auth/styles";
import { SubmitButton } from "@/components/auth/submit-button";
import { VerifiedRedirect } from "@/components/auth/verified-redirect";
import { FormField } from "@/components/common/form-field";
import { FadePanel } from "@/components/motion/fade-panel";
import { Stagger, StaggerItem } from "@/components/motion/stagger";
import { resendVerification, verifyEmail } from "@/lib/actions/auth";
import { failureMessage, MESSAGES, VERIFICATION_TTL_TEXT } from "@/lib/messages";

type Step = { name: "confirm" } | { name: "verified" } | { name: "code" } | { name: "expired" };
type Notice = { variant: "error" | "success"; message: string } | null;

function Heading({ title, body }: { title: string; body: string }) {
  return (
    <StaggerItem className="space-y-2">
      <h1 className="text-4xl font-semibold">{title}</h1>
      <p className="text-muted-foreground">{body}</p>
    </StaggerItem>
  );
}

function ResendForm() {
  const [pending, startTransition] = useTransition();
  const [notice, setNotice] = useState<Notice>(null);

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const email = String(new FormData(event.currentTarget).get("email") ?? "");
    setNotice(null);
    startTransition(async () => {
      try {
        const result = await resendVerification(email);
        if (result.ok) {
          setNotice({
            variant: "success",
            message: "If this email belongs to an account that still needs verifying, a new link and code are on their way.",
          });
        } else if (result.reason === "invalid_email") {
          setNotice({ variant: "error", message: "Enter a valid email address." });
        } else {
          setNotice({ variant: "error", message: failureMessage(result) });
        }
      } catch {
        setNotice({ variant: "error", message: MESSAGES.unreachable });
      }
    });
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4">
      <FormAlert variant={notice?.variant ?? "error"} message={notice?.message ?? null} />
      <FormField
        label="Email"
        name="email"
        type="email"
        autoComplete="email"
        required
        disabled={pending}
        className={authInputClass}
      />
      <SubmitButton pending={pending}>Send a new link and code</SubmitButton>
    </form>
  );
}

function VerifyEmailContent() {
  const searchParams = useSearchParams();
  const [token] = useState(() => searchParams.get("token"));
  const [step, setStep] = useState<Step>(() => (token ? { name: "confirm" } : { name: "code" }));
  const [showResend, setShowResend] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  // Remove the token from the address bar and history; it stays in memory.
  useEffect(() => {
    if (token) window.history.replaceState(null, "", "/verify-email");
  }, [token]);

  function onVerify(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token) return;
    setError(null);
    startTransition(async () => {
      try {
        const result = await verifyEmail(token);
        if (result.ok) setStep({ name: "verified" });
        else if (result.reason === "invalid") setStep({ name: "expired" });
        else setError(failureMessage(result));
      } catch {
        setError(MESSAGES.unreachable);
      }
    });
  }

  const loginHint = (
    <StaggerItem>
      <p className="text-center text-sm text-muted-foreground">
        Already verified?&nbsp;
        <Link href="/login" className={authLinkClass}>
          Log in
        </Link>
      </p>
    </StaggerItem>
  );

  return (
    <AnimatePresence mode="wait">
      {step.name === "confirm" && (
        <FadePanel key="confirm">
          <Stagger className="space-y-8">
            <StaggerItem>
              <div className="grid size-14 place-items-center rounded-2xl border border-brand/60 bg-brand/10">
                <MailCheck className="size-6 text-brand" />
              </div>
            </StaggerItem>
            <Heading title="Confirm your email" body="Click below to finish creating your account." />
            <form onSubmit={onVerify} className="space-y-5">
              <FormAlert variant="error" message={error} />
              <StaggerItem>
                <SubmitButton pending={pending}>Verify my email</SubmitButton>
              </StaggerItem>
            </form>
            <StaggerItem>
              <p className="text-sm text-muted-foreground">Did not sign up? You can close this page, and nothing will happen.</p>
            </StaggerItem>
          </Stagger>
        </FadePanel>
      )}

      {step.name === "verified" && (
        <FadePanel key="verified">
          <VerifiedRedirect />
        </FadePanel>
      )}

      {step.name === "code" && (
        <FadePanel key="code">
          <Stagger className="space-y-8">
            <Heading
              title="Verify your email"
              body="Enter your email and the 6-digit code we sent you. You can also open the link from the email."
            />
            <StaggerItem>
              <CodeVerifyForm onVerified={() => setStep({ name: "verified" })} />
            </StaggerItem>
            <StaggerItem className="space-y-4">
              {showResend ? (
                <ResendForm />
              ) : (
                <button type="button" onClick={() => setShowResend(true)} className={authLinkClass}>
                  Need a new code?
                </button>
              )}
            </StaggerItem>
            {loginHint}
          </Stagger>
        </FadePanel>
      )}

      {step.name === "expired" && (
        <FadePanel key="expired">
          <Stagger className="space-y-8">
            <Heading
              title="This link has expired"
              body={`Links and codes work once and expire after ${VERIFICATION_TTL_TEXT}. Request new ones below.`}
            />
            <StaggerItem>
              <ResendForm />
            </StaggerItem>
            {loginHint}
          </Stagger>
        </FadePanel>
      )}
    </AnimatePresence>
  );
}

export function VerifyEmailFlow() {
  return (
    <FadePanel>
      <Suspense fallback={null}>
        <VerifyEmailContent />
      </Suspense>
    </FadePanel>
  );
}