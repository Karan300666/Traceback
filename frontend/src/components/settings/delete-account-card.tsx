"use client";

import { useState, useTransition, type FormEvent } from "react";

import { CodeField } from "@/components/auth/code-field";
import { FormAlert } from "@/components/auth/form-alert";
import { PasswordField } from "@/components/auth/password-field";
import { FormField } from "@/components/common/form-field";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { useCountdown } from "@/hooks/use-countdown";
import { deleteAccount, requestAccountDeletionCode } from "@/lib/actions/auth";
import { failureMessage, MESSAGES, SIGN_IN_CODE_TTL_TEXT } from "@/lib/messages";

type Notice = { variant: "error" | "success"; message: string } | null;
type Errors = { confirmEmail?: string; currentPassword?: string; code?: string };

const RESEND_SECONDS = 60;

interface DeleteAccountCardProps {
  email: string;
  hasPassword: boolean;
}

export function DeleteAccountCard({ email, hasPassword }: DeleteAccountCardProps) {
  const [open, setOpen] = useState(false);
  const [typedEmail, setTypedEmail] = useState("");
  const [errors, setErrors] = useState<Errors>({});
  const [notice, setNotice] = useState<Notice>(null);
  const [codeSent, setCodeSent] = useState(false);
  const [deleting, startDelete] = useTransition();
  const [sending, startSend] = useTransition();
  const cooldown = useCountdown();
  const emailMatches = typedEmail.trim() === email;
  const busy = deleting || sending;

  function onOpenChange(next: boolean) {
    if (!next && deleting) return; // stay open until the request finishes
    setOpen(next);
    if (!next) {
      setTypedEmail("");
      setErrors({});
      setNotice(null);
    }
  }

  function sendCode() {
    setNotice(null);
    startSend(async () => {
      try {
        const result = await requestAccountDeletionCode();
        if (result.ok) {
          setCodeSent(true);
          cooldown.start(RESEND_SECONDS);
          setNotice({
            variant: "success",
            message: `We sent a code to ${email}. It expires in ${SIGN_IN_CODE_TTL_TEXT}.`,
          });
        } else if (result.reason === "unauthorized") {
          window.location.assign("/session-ended");
        } else if (result.reason === "email_failed") {
          setNotice({ variant: "error", message: MESSAGES.emailFailed });
        } else if (result.reason === "has_password") {
          setNotice({ variant: "error", message: "Reload the page: this account confirms with its password." });
        } else {
          setNotice({ variant: "error", message: failureMessage(result) });
        }
      } catch {
        setNotice({ variant: "error", message: MESSAGES.unreachable });
      }
    });
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!emailMatches) return;
    const data = new FormData(event.currentTarget);
    const input = {
      confirmEmail: typedEmail,
      currentPassword: String(data.get("currentPassword") ?? ""),
      code: String(data.get("code") ?? ""),
    };
    if (hasPassword && !input.currentPassword) {
      setErrors({ currentPassword: "Enter your current password." });
      return;
    }
    if (!hasPassword && !/^\d{6}$/.test(input.code)) {
      setErrors({ code: "Enter the 6-digit code from your email." });
      return;
    }
    setErrors({});
    setNotice(null);
    startDelete(async () => {
      try {
        const failure = await deleteAccount(input); // redirects home on success
        if (!failure) return;
        switch (failure.reason) {
          case "email_mismatch":
            setErrors({ confirmEmail: "This does not match your account's email." });
            break;
          case "password_required":
            setErrors({ currentPassword: "Enter your current password." });
            break;
          case "wrong_password":
            setErrors({ currentPassword: "Your current password is incorrect." });
            break;
          case "code_required":
            setErrors({ code: "Enter the 6-digit code from your email." });
            break;
          case "wrong_code":
            setErrors({ code: "That code is incorrect or has expired." });
            break;
          case "unauthorized":
            window.location.assign("/session-ended");
            break;
          default:
            setNotice({ variant: "error", message: failureMessage(failure) });
        }
      } catch {
        setNotice({ variant: "error", message: MESSAGES.unreachable });
      }
    });
  }

  return (
    <Card className="border-destructive/40 ring-destructive/30">
      <CardHeader>
        <CardTitle className="text-destructive">Danger zone</CardTitle>
        <CardDescription>
          Delete your account and everything Traceback holds for you. This happens immediately and cannot be undone.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <Dialog open={open} onOpenChange={onOpenChange}>
          <DialogTrigger render={<Button variant="destructive" />}>Delete account</DialogTrigger>
          <DialogContent className="sm:max-w-md" showCloseButton={!deleting}>
            <form onSubmit={onSubmit} noValidate className="grid gap-5">
              <DialogHeader>
                <DialogTitle>Delete your account?</DialogTitle>
                <DialogDescription render={<div />}>
                  <p>This permanently deletes, right away:</p>
                  <ul className="mt-2 list-disc space-y-1 pl-5">
                    <li>your conversations and messages,</li>
                    <li>everything Traceback remembers about you,</li>
                    <li>your connections to Gmail, Notion and Jira (we ask Google and Notion to revoke access),</li>
                    <li>your sign-in methods, and every device you are signed in on.</li>
                  </ul>
                  <p className="mt-2 font-medium text-foreground">There is no undo and no export.</p>
                </DialogDescription>
              </DialogHeader>

              <FormAlert variant={notice?.variant ?? "error"} message={notice?.message ?? null} />

              <FormField
                label={`Type ${email} to confirm`}
                name="confirmEmail"
                type="email"
                autoComplete="off"
                spellCheck={false}
                value={typedEmail}
                disabled={deleting}
                error={errors.confirmEmail}
                onChange={(event) => {
                  setTypedEmail(event.currentTarget.value);
                  setErrors((e) => ({ ...e, confirmEmail: undefined }));
                }}
              />

              {hasPassword ? (
                <PasswordField
                  label="Current password"
                  name="currentPassword"
                  autoComplete="current-password"
                  disabled={deleting}
                  error={errors.currentPassword}
                  onChange={() => setErrors((e) => ({ ...e, currentPassword: undefined }))}
                />
              ) : (
                <div className="grid gap-3">
                  <div className="flex items-center justify-between gap-3">
                    <p className="text-sm text-muted-foreground">
                      {codeSent ? "Enter the code we emailed you." : "We will email you a 6-digit code."}
                    </p>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={sendCode}
                      disabled={busy || cooldown.active}
                    >
                      {sending ? "Sending" : cooldown.active ? `Resend in ${cooldown.seconds}s` : codeSent ? "Resend code" : "Send code"}
                    </Button>
                  </div>
                  <CodeField
                    label="6-digit code"
                    name="code"
                    disabled={deleting}
                    error={errors.code}
                    className="h-11 text-xl"
                    onChange={() => setErrors((e) => ({ ...e, code: undefined }))}
                  />
                </div>
              )}

              <DialogFooter>
                <DialogClose render={<Button variant="outline" />} disabled={deleting}>
                  Cancel
                </DialogClose>
                <Button
                  type="submit"
                  variant="destructive"
                  disabled={!emailMatches || busy}
                  className="bg-destructive text-white hover:bg-destructive/90 dark:bg-destructive dark:hover:bg-destructive/90"
                >
                  {deleting ? "Deleting" : "Delete my account"}
                </Button>
              </DialogFooter>
            </form>
          </DialogContent>
        </Dialog>
      </CardContent>
    </Card>
  );
}
