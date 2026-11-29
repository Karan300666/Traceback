/** Logfire ingest base URL for a write token (the region is part of the token). No secrets here. */

const LOGFIRE_REGIONS: Record<string, string> = {
    us: "https://logfire-us.pydantic.dev",
    eu: "https://logfire-eu.pydantic.dev",
};

export function logfireBaseUrl(token: string): string {
    const region = /^pylf_v\d+_([a-z]+)_/.exec(token)?.[1] ?? "us";
    return LOGFIRE_REGIONS[region] ?? LOGFIRE_REGIONS.us;
}
