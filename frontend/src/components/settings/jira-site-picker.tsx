"use client";

import { useState, useTransition } from "react";

import { Button } from "@/components/ui/button";
import { chooseJiraSite, type JiraSite } from "@/lib/actions/connections";
import { CONNECT_ERRORS } from "@/lib/connections";
import { MESSAGES } from "@/lib/messages";
import { goToSessionEnded } from "@/lib/session-ended";

/** Shown when the Atlassian account has several Jira sites: the user picks the one to search. */
export function JiraSitePicker({ sites }: { sites: JiraSite[] }) {
  const [selected, setSelected] = useState(sites[0]?.id ?? "");
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    startTransition(async () => {
      try {
        const result = await chooseJiraSite(selected);
        if (result.ok) return; // the page revalidates and shows the chosen site
        if (result.reason === "unauthorized") goToSessionEnded();
        else if (result.reason === "unknown_site") setError(CONNECT_ERRORS.unknown_site);
        else setError("The site could not be saved. Please try again.");
      } catch {
        setError(MESSAGES.unreachable);
      }
    });
  }

  return (
    <form onSubmit={onSubmit} className="w-full space-y-3">
      <fieldset className="space-y-2" disabled={pending}>
        <legend className="mb-2 text-sm font-medium">
          Your Atlassian account has several Jira sites. Choose the one Traceback should search.
        </legend>
        {sites.map((site) => (
          <label
            key={site.id}
            className="flex cursor-pointer items-center gap-3 rounded-lg border p-3 text-sm has-[:checked]:border-primary"
          >
            <input
              type="radio"
              name="jira-site"
              value={site.id}
              checked={selected === site.id}
              onChange={() => setSelected(site.id)}
            />
            <span className="font-medium">{site.name}</span>
            <span className="truncate text-muted-foreground">{site.url.replace(/^https?:\/\//, "")}</span>
          </label>
        ))}
      </fieldset>
      <div className="flex items-center justify-end gap-3">
        {error && <p className="text-xs text-destructive">{error}</p>}
        <Button type="submit" size="sm" disabled={pending || !selected}>
          {pending ? "Saving" : "Use this site"}
        </Button>
      </div>
    </form>
  );
}
