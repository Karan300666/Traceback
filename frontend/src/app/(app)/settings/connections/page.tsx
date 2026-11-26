import type { Metadata } from "next";

import { FormAlert } from "@/components/auth/form-alert";
import { SourceGlyph } from "@/components/home/story-panels";
import { DisconnectButton } from "@/components/settings/disconnect-button";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { CONNECT_ERRORS, CONNECTABLE_PROVIDERS, PROVIDER_INFO } from "@/lib/connections";
import { authedGet } from "@/lib/server/api";
import { getSession } from "@/lib/server/session";

export const metadata: Metadata = { title: "Connections" };

interface ConnectionRow {
  provider: string;
  status: "active" | "needs_reconnect";
  account: string | null;
  connected_at: string;
}

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

function first(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

export default async function ConnectionsPage({ searchParams }: { searchParams: SearchParams }) {
  const params = await searchParams;
  const session = await getSession();
  const result = session ? await authedGet<ConnectionRow[]>("/connections", session.accessToken) : null;
  const rows = result?.ok ? result.data : [];
  const byProvider = new Map(rows.map((row) => [row.provider, row]));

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

      <FormAlert variant={banner?.variant ?? "error"} message={banner?.message ?? null} />
      {result && !result.ok && (
        <p className="text-sm text-muted-foreground">Your connections could not be loaded right now.</p>
      )}

      {CONNECTABLE_PROVIDERS.map((provider) => {
        const info = PROVIDER_INFO[provider];
        const row = byProvider.get(provider);
        return (
          <Card key={provider}>
            <CardHeader className="flex flex-row items-start gap-4 space-y-0">
              <SourceGlyph source={provider} className="size-10" />
              <div className="flex-1 space-y-1">
                <CardTitle className="flex items-center gap-2">
                  {info.name}
                  {row?.status === "active" && <Badge variant="secondary">Connected</Badge>}
                  {row?.status === "needs_reconnect" && <Badge variant="destructive">Needs reconnecting</Badge>}
                </CardTitle>
                <CardDescription>{row?.account ? `Connected as ${row.account}` : info.description}</CardDescription>
              </div>
            </CardHeader>
            <CardContent className="flex items-center justify-end gap-2">
              {row && <DisconnectButton provider={provider} name={info.name} />}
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

      <Card className="opacity-70">
        <CardHeader className="flex flex-row items-start gap-4 space-y-0">
          <SourceGlyph source="jira" className="size-10" />
          <div className="flex-1 space-y-1">
            <CardTitle className="flex items-center gap-2">
              {PROVIDER_INFO.jira.name}
              <Badge variant="outline">Coming soon</Badge>
            </CardTitle>
            <CardDescription>{PROVIDER_INFO.jira.description}</CardDescription>
          </div>
        </CardHeader>
      </Card>
    </div>
  );
}