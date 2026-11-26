"use client";

import { LoaderCircle, MailX } from "lucide-react";
import { AnimatePresence } from "motion/react";
import Link from "next/link";
import { useState, useTransition } from "react";

import { AnimatedCheck } from "@/components/auth/animated-check";
import { CodeVerifyForm } from "@/components/auth/code-verify-form";
import { FormAlert } from "@/components/auth/form-alert";
import { VerifiedRedirect } from "@/components/auth/verified-redirect";
import { FadePanel } from "@/components/motion/fade-panel";
import { Stagger, StaggerItem } from "@/components/motion/stagger";
import { Button } from "@/components/ui/button";
import { useCountdown } from "@/hooks/use-countdown";
import { resendVerification } from "@/lib/actions/auth";
import { failureMessage, MESSAGES, VERIFICATION_TTL_TEXT } from "@/lib/messages";

const RESEND_COOLDOWN_SECONDS = 60;

type Notice = { variant: "error" | "success"; message: string } | null;

interface SignupSuccessProps {
  email: string;
  emailSent: boolean;
  onReset: () => void;
}

export function SignupSuccess({ email, emailSent, onReset }: SignupSuccessProps) {
  const [verified, setVerified] = useState(false);
  const [pending, startTransition] = useTransition();
  const cooldown = useCountdown(emailSent ? RESEND_COOLDOWN_SECONDS : 0);
  const [notice, setNotice] = useState<Notice>(
    emailSent
      ? null
      : { variant: "error", message: "Your account was saved, but we could not send the email. Use Resend below." },
  );

  function onResend() {
    setNotice(null);
    startTransition(async () => {
      try {
        const result = await resendVerification(email);
        if (result.ok) {
          setNotice({ variant: "success", message: "A new email is on its way. It replaces the earlier link and code." });
          cooldown.start(RESEND_COOLDOWN_SECONDS);
        } else if (result.reason === "rate_limited") {
          cooldown.start(result.retryAfter ?? RESEND_COOLDOWN_SECONDS);
          setNotice({ variant: "error", message: failureMessage(result) });
        } else if (result.reason === "invalid_email") {
          setNotice({ variant: "error", message: MESSAGES.emailFailed });
        } else {
          setNotice({ variant: "error", message: failureMessage(result) });
        }
      } catch {
        setNotice({ variant: "error", message: MESSAGES.unreachable });
      }
    });
  }

  const resendLabel = pending ? (
    <span className="inline-flex items-center gap-2">
      <LoaderCircle className="size-4 animate-spin" />
      Sending
    </span>
  ) : cooldown.active ? (
    `Resend in ${cooldown.seconds}s`
  ) : (
    "Resend email"
  );

  return (
    <AnimatePresence mode="wait">
      {verified ? (
        <FadePanel key="verified">
          <VerifiedRedirect />
        </FadePanel>
      ) : (
        <FadePanel key="waiting">
          <Stagger className="space-y-6">
            <StaggerItem>
              {emailSent ? (
                <AnimatedCheck />
              ) : (
                <div className="grid size-14 place-items-center rounded-2xl border border-destructive/40 bg-destructive/5">
                  <MailX className="size-6 text-destructive" />
                </div>
              )}
            </StaggerItem>

            <StaggerItem className="space-y-2">
              <h1 className="text-4xl font-semibold">{emailSent ? "Check your inbox" : "Almost there"}</h1>
              <p className="text-muted-foreground">
                We {emailSent ? "sent" : "need to send"} a link and a 6-digit code to{" "}
                <span className="font-medium text-foreground">{email}</span>. Enter the code here, or open the link on
                any device. Both expire in {VERIFICATION_TTL_TEXT}.
              </p>
            </StaggerItem>

            <FormAlert variant={notice?.variant ?? "error"} message={notice?.message ?? null} />

            <StaggerItem>
              <CodeVerifyForm email={email} onVerified={() => setVerified(true)} />
            </StaggerItem>

            <StaggerItem className="flex flex-col gap-3">
              <Button
                variant="outline"
                className="h-12 rounded-xl text-base"
                onClick={onResend}
                disabled={pending || cooldown.active}
              >
                {resendLabel}
              </Button>
              <Button variant="ghost" className="h-11 rounded-xl text-muted-foreground" onClick={onReset}>
                Use a different email
              </Button>
            </StaggerItem>

            <StaggerItem>
              <p className="text-sm text-muted-foreground">
                Did not get it? Check your spam folder. Always use the newest email, because each one replaces the
                last. Already verified on another device?{" "}
                <Link href="/login" className="font-medium text-foreground underline underline-offset-4">
                  Log in
                </Link>
                .
              </p>
            </StaggerItem>
          </Stagger>
        </FadePanel>
      )}
    </AnimatePresence>
  );
}