"use client";

import { useState, useTransition, type ReactNode } from "react";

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
import { disconnectSource } from "@/lib/actions/connections";
import { MESSAGES } from "@/lib/messages";

export function DisconnectButton({ provider, name, note }: { provider: string; name: string; note?: ReactNode }) {
  const [pending, startTransition] = useTransition();
  const [error, setError] = useState<string | null>(null);

  function onConfirm() {
    setError(null);
    startTransition(async () => {
      try {
        const result = await disconnectSource(provider);
        if (!result.ok) {
          if (result.reason === "unauthorized") window.location.assign("/session-ended");
          else setError("Could not disconnect. Please try again.");
        }
      } catch {
        setError(MESSAGES.unreachable);
      }
    });
  }

  return (
    <div className="flex flex-col items-end gap-1">
      <AlertDialog>
        <AlertDialogTrigger
          render={<Button variant="ghost" size="sm" disabled={pending} />}
          nativeButton={false}
        >
          {pending ? "Disconnecting" : "Disconnect"}
        </AlertDialogTrigger>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Disconnect {name}?</AlertDialogTitle>
            <AlertDialogDescription>
              Traceback will stop searching {name} and remove its access. You can connect it again at any time.
            </AlertDialogDescription>
            {note && <div className="text-sm text-muted-foreground">{note}</div>}
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={onConfirm}>Disconnect</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  );
}