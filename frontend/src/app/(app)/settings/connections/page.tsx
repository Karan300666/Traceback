import type { Metadata } from "next";
import Link from "next/link";

import { FormAlert } from "@/components/auth/form-alert";
import { SourceGlyph } from "@/components/home/story-panels";
import { DisconnectButton } from "@/components/settings/disconnect-button";
import { JiraSitePicker } from "@/components/settings/jira-site-picker";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { JiraSite } from "@/lib/actions/connections";
import { ATLASSIAN_APPS_URL, CONNECT_ERRORS, CONNECTABLE_PROVIDERS, PROVIDER_INFO } from "@/lib/connections";
import { PRIVACY_PATH } from "@/lib/legal";
import { safeHttpUrl } from "@/lib/safe-url";
import { authedGet, isBackendDown } from "@/lib/server/api";
import { getSession } from "@/lib/server/session";
import { redirectToUnavailable } from "@/lib/server/unavailable";

export const metadata: Metadata = { title: "Connections" };

interface ConnectionRow {
  provider: string;
  status: "active" | "needs_reconnect" | "needs_site";
  account: string | null;
  connected_at: string;
  site: JiraSite | null;
}

const JIRA_DISCONNECT_NOTE = (
  <>
    Atlassian does not let apps revoke their own access, so also remove Traceback from{" "}
    <a href={ATLASSIAN_APPS_URL} target="_blank" rel="noopener noreferrer" className="underline underline-offset-4">
      your Atlassian connected apps
    </a>
    .
  </>
);

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

function first(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

export default async function ConnectionsPage({ searchParams }: { searchParams: SearchParams }) {
  const params = await searchParams;
  const session = await getSession();
  const result = session ? await authedGet<ConnectionRow[]>("/connections", session.accessToken) : null;
  if (result && !result.ok && isBackendDown(result.status)) await redirectToUnavailable();
  const rows = result?.ok ? result.data : [];
  const byProvider = new Map(rows.map((row) => [row.provider, row]));

  // Several Jira sites: list them here (server side, live from Atlassian) for the picker.
  const needsSite = session && byProvider.get("jira")?.status === "needs_site";
  const sitesResult = needsSite ? await authedGet<JiraSite[]>("/connections/jira/sites", session.accessToken) : null;
  const jiraSites = sitesResult?.ok ? sitesResult.data : [];

  const providerParam = first(params.provider);
  const providerName =
    providerParam && providerParam in PROVIDER_INFO
      ? PROVIDER_INFO[providerParam as keyof typeof PROVIDER_INFO].name
      : "The source";
  const error = first(params.error);
  const banner =
    first(params.status) === "connected"
      ? { variant: "success" as const, message: `${providerName} is connected.` }
      : error
        ? { variant: "error" as const, message: CONNECT_ERRORS[error] ?? "The connection did not complete. Please try again." }
        : null;

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-3xl font-semibold">Connections</h1>
        <p className="text-muted-foreground">Choose which apps Traceback can search when you ask a question.</p>
      </div>

      <section aria-labelledby="data-note-title" className="rounded-xl border bg-muted/40 p-4 text-sm text-muted-foreground">
        <h2 id="data-note-title" className="font-medium text-foreground">
          What Traceback reads, and where it goes
        </h2>
        <ul className="mt-2 list-disc space-y-1 pl-5">
          <li>
            Only when you ask a question, Traceback searches your connected apps live, read-only: emails in Gmail
            (subject, sender, date, text), the Notion pages you choose to share, and issues on your Jira site.
          </li>
          <li>
            Your question and the relevant excerpts are sent to OpenAI to write the answer. The excerpts an answer cites
            are saved with the conversation so you can check them later.
          </li>
          <li>Nothing is sold, used for ads or used to train AI models. Disconnect any time below.</li>
        </ul>
        <p className="mt-2">
          Details in the{" "}
          <Link href={PRIVACY_PATH} className="font-medium text-foreground underline underline-offset-4">
            Privacy Policy
          </Link>
          .
        </p>
      </section>

      <FormAlert variant={banner?.variant ?? "error"} message={banner?.message ?? null} />
      {result && !result.ok && (
        <p className="text-sm text-muted-foreground">Your connections could not be loaded right now.</p>
      )}

      {CONNECTABLE_PROVIDERS.map((provider) => {
        const info = PROVIDER_INFO[provider];
        const row = byProvider.get(provider);
        const siteHref = row?.site ? safeHttpUrl(row.site.url) : undefined;
        return (
          <Card key={provider}>
            <CardHeader className="flex flex-row items-start gap-4 space-y-0">
              <SourceGlyph source={provider} className="size-10" />
              <div className="flex-1 space-y-1">
                <CardTitle className="flex items-center gap-2">
                  {info.name}
                  {row?.status === "active" && <Badge variant="secondary">Connected</Badge>}
                  {row?.status === "needs_reconnect" && <Badge variant="destructive">Needs reconnecting</Badge>}
                  {row?.status === "needs_site" && <Badge variant="outline">Choose a site</Badge>}
                </CardTitle>
                <CardDescription>
                  {row?.site ? (
                    <>
                      Searching{" "}
                      {siteHref ? (
                        <a href={siteHref} target="_blank" rel="noopener noreferrer" className="underline underline-offset-4">
                          {row.site.name}
                        </a>
                      ) : (
                        row.site.name
                      )}
                    </>
                  ) : row?.account ? (
                    `Connected as ${row.account}`
                  ) : (
                    info.description
                  )}
                </CardDescription>
              </div>
            </CardHeader>
            <CardContent className="flex flex-wrap items-center justify-end gap-2">
              {row?.status === "needs_site" &&
                (jiraSites.length > 0 ? (
                  <JiraSitePicker sites={jiraSites} />
                ) : (
                  <p className="w-full text-sm text-muted-foreground">
                    Your Jira sites could not be loaded right now. Reload the page, or reconnect Jira.
                  </p>
                ))}
              {row && (
                <DisconnectButton
                  provider={provider}
                  name={info.name}
                  note={provider === "jira" ? JIRA_DISCONNECT_NOTE : undefined}
                />
              )}
              {(!row || row.status === "needs_reconnect") && (
                <Button
                  render={<a href={`/connect/${provider}`} />}
                  nativeButton={false}
                  size="sm"
                >
                  {/* A plain link: a prefetch must never start an OAuth flow. */}
                  {row ? "Reconnect" : "Connect"}
                </Button>
              )}
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}