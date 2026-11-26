"use client";

import { useState, useTransition, type FormEvent } from "react";

import { CodeField } from "@/components/auth/code-field";
import { FormAlert } from "@/components/auth/form-alert";
import { authInputClass } from "@/components/auth/styles";
import { SubmitButton } from "@/components/auth/submit-button";
import { FormField } from "@/components/common/form-field";
import { verifyEmailCode } from "@/lib/actions/auth";
import { failureMessage, MESSAGES } from "@/lib/messages";

interface CodeVerifyFormProps {
  /** When known (right after signup), the email field is not shown. */
  email?: string;
  onVerified: () => void;
}

export function CodeVerifyForm({ email, onVerified }: CodeVerifyFormProps) {
  const [pending, startTransition] = useTransition();
  const [error, setError] = useState<string | null>(null);

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const input = { email: email ?? String(data.get("email") ?? ""), code: String(data.get("code") ?? "") };

    if (!/^\d{6}$/.test(input.code)) {
      setError("Enter the 6-digit code from your email.");
      return;
    }
    setError(null);
    startTransition(async () => {
      try {
        const result = await verifyEmailCode(input);
        if (result.ok) {
          onVerified();
          return;
        }
        setError(
          result.reason === "invalid"
            ? "That code is incorrect or has expired. Use the newest email, or request a new code."
            : failureMessage(result),
        );
      } catch {
        setError(MESSAGES.unreachable);
      }
    });
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4">
      <FormAlert variant="error" message={error} />
      {!email && (
        <FormField
          label="Email"
          name="email"
          type="email"
          autoComplete="email"
          required
          disabled={pending}
          className={authInputClass}
        />
      )}
      <CodeField label="6-digit code" name="code" required disabled={pending} />
      <SubmitButton pending={pending}>Verify</SubmitButton>
    </form>
  );
}