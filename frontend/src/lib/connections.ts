export const CONNECTABLE_PROVIDERS = ["gmail", "notion"] as const;
export type ConnectableProvider = (typeof CONNECTABLE_PROVIDERS)[number];

export function isConnectableProvider(value: string): value is ConnectableProvider {
  return (CONNECTABLE_PROVIDERS as readonly string[]).includes(value);
}

export const PROVIDER_INFO: Record<ConnectableProvider | "jira", { name: string; description: string }> = {
  gmail: { name: "Gmail", description: "Search your email. Read-only access." },
  notion: { name: "Notion", description: "Search pages you share with Traceback. Read-only access." },
  jira: { name: "Jira", description: "Search tickets and their status." },
};

export const CONNECT_ERRORS: Record<string, string> = {
  denied: "You cancelled the connection.",
  invalid_state: "That connection attempt expired or was started elsewhere. Please try again.",
  token_exchange_failed: "The provider did not accept the connection. Please try again.",
  missing_scope: "Please allow read access to your email on Google's screen.",
  no_refresh_token: "Google did not grant lasting access. Please try again.",
  profile_failed: "We connected, but could not read your account details. Please try again.",
  not_configured: "This connection is not available right now.",
  rate_limited: "Too many connection attempts. Please wait a few minutes.",
  session: "Your session ended. Log in and try again.",
};