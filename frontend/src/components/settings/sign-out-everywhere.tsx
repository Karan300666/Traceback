"use client";

import { useState, useTransition } from "react";

import { FormAlert } from "@/components/auth/form-alert";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { logoutEverywhere } from "@/lib/actions/auth";
import { failureMessage } from "@/lib/messages";

export function SignOutEverywhereCard() {
  const [pending, startTransition] = useTransition();
  const [error, setError] = useState<string | null>(null);

  function onConfirm() {
    setError(null);
    startTransition(async () => {
      const failure = await logoutEverywhere(); // redirects on success
      if (failure) setError(failureMessage(failure));
    });
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Log out of all devices</CardTitle>
        <CardDescription>
          Ends every session, including this one. Use it if you signed in on a device you no longer have.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <FormAlert variant="error" message={error} />
        <AlertDialog>
          <AlertDialogTrigger
            render={<Button variant="outline" />}
            nativeButton={false}
            disabled={pending}
          >
            {pending ? "Signing out" : "Log out everywhere"}
          </AlertDialogTrigger>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>Log out of all devices?</AlertDialogTitle>
              <AlertDialogDescription>
                You will be signed out here too, and need to log in again on every device.
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Cancel</AlertDialogCancel>
              <AlertDialogAction onClick={onConfirm}>Log out everywhere</AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </CardContent>
    </Card>
  );
}