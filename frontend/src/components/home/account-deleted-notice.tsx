"use client";

import { useSearchParams } from "next/navigation";
import { useEffect } from "react";
import { toast } from "sonner";

import { ACCOUNT_DELETED_NOTICE } from "@/lib/messages";

/** Shown once after account deletion (`/?notice=account_deleted`), then removed from the URL. */
export function AccountDeletedNotice() {
  const deleted = useSearchParams().get("notice") === "account_deleted";

  useEffect(() => {
    if (!deleted) return;
    toast.success(ACCOUNT_DELETED_NOTICE, { id: "account-deleted", duration: 10_000 });
    window.history.replaceState(null, "", window.location.pathname + window.location.hash);
  }, [deleted]);

  return null;
}
