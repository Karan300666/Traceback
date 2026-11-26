"use client";

import { useState, useTransition } from "react";

import { FormAlert } from "@/components/auth/form-alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { sendSetPasswordLink } from "@/lib/actions/auth";
import { failureMessage, MESSAGES, RESET_TTL_TEXT } from "@/lib/messages";

type Notice = { variant: "error" | "success"; message: string } | null;

export function SetPasswordCard() {
  const [pending, startTransition] = useTransition();
  const [notice, setNotice] = useState<Notice>(null);

  function onClick() {
    setNotice(null);
    startTransition(async () => {
      try {
        const result = await sendSetPasswordLink();
        setNotice(
          result.ok
            ? { variant: "success", message: `Check your inbox for a link to set a password. It expires in ${RESET_TTL_TEXT}.` }
            : { variant: "error", message: failureMessage(result) },
        );
      } catch {
        setNotice({ variant: "error", message: MESSAGES.unreachable });
      }
    });
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Password</CardTitle>
        <CardDescription>
          You sign in with Google or an email code. To also sign in with a password, we will email you a link to set one.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <FormAlert variant={notice?.variant ?? "error"} message={notice?.message ?? null} />
        <Button variant="outline" onClick={onClick} disabled={pending}>
          {pending ? "Sending" : "Email me a link"}
        </Button>
      </CardContent>
    </Card>
  );
}