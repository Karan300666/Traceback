"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition, type FormEvent } from "react";

import { CodeField } from "@/components/auth/code-field";
import { FormAlert } from "@/components/auth/form-alert";
import { authInputClass, authLinkClass } from "@/components/auth/styles";
import { SubmitButton } from "@/components/auth/submit-button";
import { FormField } from "@/components/common/form-field";
import { Stagger, StaggerItem } from "@/components/motion/stagger";
import { useCountdown } from "@/hooks/use-countdown";
import { requestSignInCode, verifySignInCode } from "@/lib/actions/auth";
import { failureMessage, MESSAGES, SIGN_IN_CODE_TTL_TEXT } from "@/lib/messages";
import { isValidEmail } from "@/lib/validation/auth";

type Notice = { variant: "error" | "success"; message: string } | null;

interface EmailCodeSignInProps {
  next: string | null;
  onUsePassword: () => void;
}

export function EmailCodeSignIn({ next, onUsePassword }: EmailCodeSignInProps) {
  const router = useRouter();
  const [email, setEmail] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice>(null);
  const [signedIn, setSignedIn] = useState(false);
  const [pending, startTransition] = useTransition();
  const cooldown = useCountdown();
  const busy = pending || signedIn;

  function send(address: string) {
    setNotice(null);
    startTransition(async () => {
      try {
        const result = await requestSignInCode(address);
        if (result.ok) {
          setEmail(address);
          cooldown.start(60);
          setNotice({
            variant: "success",
            message: `If an account exists for ${address}, we sent a code. It expires in ${SIGN_IN_CODE_TTL_TEXT}.`,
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

  function onRequest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const address = String(new FormData(event.currentTarget).get("email") ?? "").trim();
    if (!isValidEmail(address)) {
      setNotice({ variant: "error", message: "Enter a valid email address." });
      return;
    }
    send(address);
  }

  function onVerify(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const code = String(new FormData(event.currentTarget).get("code") ?? "");
    if (!email || !/^\d{6}$/.test(code)) {
      setNotice({ variant: "error", message: "Enter the 6-digit code from your email." });
      return;
    }
    setNotice(null);
    startTransition(async () => {
      try {
        const result = await verifySignInCode({ email, code, next });
        if (result.ok) {
          setSignedIn(true);
          setNotice({ variant: "success", message: "Signed in. Taking you to your workspace." });
          router.replace(result.redirectTo);
        } else if (result.reason === "invalid") {
          setNotice({ variant: "error", message: "That code is incorrect or has expired." });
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
        <h1 className="text-4xl font-semibold">Sign in with a code</h1>
        <p className="text-muted-foreground">
          {email ? "Enter the 6-digit code from your email." : "We will email you a one-time code. No password needed."}
        </p>
      </StaggerItem>

      <FormAlert variant={notice?.variant ?? "error"} message={notice?.message ?? null} />

      {email ? (
        <form onSubmit={onVerify} noValidate className="space-y-4">
          <CodeField label="6-digit code" name="code" required disabled={busy} autoFocus />
          <SubmitButton pending={busy}>Sign in</SubmitButton>
          <div className="flex flex-wrap justify-between gap-2 text-sm">
            <button
              type="button"
              className={authLinkClass}
              disabled={busy || cooldown.active}
              onClick={() => send(email)}
            >
              {cooldown.active ? `Resend in ${cooldown.seconds}s` : "Resend code"}
            </button>
            <button type="button" className={authLinkClass} disabled={busy} onClick={() => setEmail(null)}>
              Use a different email
            </button>
          </div>
        </form>
      ) : (
        <form onSubmit={onRequest} noValidate className="space-y-4">
          <FormField
            label="Email"
            name="email"
            type="email"
            autoComplete="email"
            required
            disabled={busy}
            className={authInputClass}
          />
          <SubmitButton pending={busy}>Email me a code</SubmitButton>
        </form>
      )}

      <StaggerItem>
        <p className="text-center text-sm text-muted-foreground">
          <button type="button" className={authLinkClass} onClick={onUsePassword}>
            Sign in with a password instead
          </button>
        </p>
      </StaggerItem>
    </Stagger>
  );
}