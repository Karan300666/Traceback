/**
 * Facts for /privacy and /terms that the code cannot know. Each comes from a server-side
 * environment variable of the same name (not secret). An unset value is shown on the page as a
 * visible "[NAME not set]" marker, never as an invented value. The pages are static: rebuild
 * after changing one.
 */
export const LEGAL_FACTS = {
  /** Who runs Traceback (a person's or company's legal name). */
  OPERATOR_NAME: process.env.OPERATOR_NAME,
  /** Postal address, or at least city and country, of the operator. */
  OPERATOR_ADDRESS: process.env.OPERATOR_ADDRESS,
  /** Where privacy questions, requests and grievances go. */
  PRIVACY_CONTACT_EMAIL: process.env.PRIVACY_CONTACT_EMAIL,
  /** The companies that host the web app and the API, e.g. "Vercel (web app) and X (API)". */
  HOSTING_PROVIDERS: process.env.HOSTING_PROVIDERS,
  /** Where stored data lives, e.g. the Neon and Upstash regions. */
  DATA_REGION: process.env.DATA_REGION,
  /** How long database backups / point-in-time history are kept (Neon plan setting). */
  BACKUP_RETENTION: process.env.BACKUP_RETENTION,
  /** How long Logfire keeps traces (Logfire plan setting). */
  LOG_RETENTION: process.env.LOG_RETENTION,
} as const;

export type LegalFact = keyof typeof LEGAL_FACTS;

export function legalFact(name: LegalFact): string | null {
  const value = LEGAL_FACTS[name]?.trim();
  return value ? value : null;
}

/** Bump the version and date whenever either page changes in substance. */
export const PRIVACY_VERSION = "1.0";
export const PRIVACY_UPDATED = "2026-12-02";
export const TERMS_VERSION = "1.0";
export const TERMS_UPDATED = "2026-12-02";

export const PRIVACY_PATH = "/privacy";
export const TERMS_PATH = "/terms";
