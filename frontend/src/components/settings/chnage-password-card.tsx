"use client";

import { useRef, useState, useTransition, type FormEvent } from "react";

import { FormAlert } from "@/components/auth/form-alert";
import { PasswordField } from "@/components/auth/password-field";
import { SubmitButton } from "@/components/auth/submit-button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { changePassword } from "@/lib/actions/auth";
import { failureMessage, MESSAGES } from "@/lib/messages";
import {
  hasErrors,
  PASSWORD_MIN,
  validateChangePassword,
  type ChangePasswordField,
  type FieldErrors,
} from "@/lib/validation/auth";

type Notice = { variant: "error" | "success"; message: string } | null;

export function ChangePasswordCard() {
  const formRef = useRef<HTMLFormElement>(null);
  const [pending, startTransition] = useTransition();
  const [errors, setErrors] = useState<FieldErrors<ChangePasswordField>>({});
  const [notice, setNotice] = useState<Notice>(null);

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const input = {
      currentPassword: String(data.get("currentPassword") ?? ""),
      newPassword: String(data.get("newPassword") ?? ""),
    };
    setNotice(null);
    const clientErrors = validateChangePassword(input);
    setErrors(clientErrors);
    if (hasErrors(clientErrors)) return;

    startTransition(async () => {
      try {
        const result = await changePassword(input);
        if (result.ok) {
          formRef.current?.reset();
          setNotice({ variant: "success", message: "Password changed. Your other devices were signed out." });
        } else if (result.reason === "invalid") {
          setErrors(result.fieldErrors);
        } else if (result.reason === "unauthorized") {
          window.location.assign("/session-ended");
        } else {
          setNotice({ variant: "error", message: failureMessage(result) });
        }
      } catch {
        setNotice({ variant: "error", message: MESSAGES.unreachable });
      }
    });
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Change password</CardTitle>
        <CardDescription>Changing your password signs out every other device.</CardDescription>
      </CardHeader>
      <CardContent>
        <form ref={formRef} onSubmit={onSubmit} noValidate className="space-y-5">
          <FormAlert variant={notice?.variant ?? "error"} message={notice?.message ?? null} />
          <PasswordField
            label="Current password"
            name="currentPassword"
            autoComplete="current-password"
            disabled={pending}
            error={errors.currentPassword}
            onChange={() => setErrors((e) => ({ ...e, currentPassword: undefined }))}
          />
          <PasswordField
            label="New password"
            name="newPassword"
            autoComplete="new-password"
            disabled={pending}
            hint={`At least ${PASSWORD_MIN} characters.`}
            error={errors.newPassword}
            onChange={() => setErrors((e) => ({ ...e, newPassword: undefined }))}
          />
          <SubmitButton pending={pending} className="sm:w-auto sm:px-8">
            Update password
          </SubmitButton>
        </form>
      </CardContent>
    </Card>
  );
}