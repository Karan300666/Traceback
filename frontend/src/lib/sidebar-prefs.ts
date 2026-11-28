/** Desktop chat-history panel: resizable width (px), remembered in a cookie. */

export const SIDEBAR_WIDTH_COOKIE = "sidebar_width";
/** Set by the shared sidebar component when it opens or collapses ("true" / "false"). */
export const SIDEBAR_STATE_COOKIE = "sidebar_state";

export const SIDEBAR_WIDTH_DEFAULT = 256; // 16rem, the component's own default
export const SIDEBAR_WIDTH_MIN = 224;
export const SIDEBAR_WIDTH_MAX = 480;
/** Dragging narrower than this collapses the panel instead (like Claude). */
export const SIDEBAR_COLLAPSE_BELOW = 160;
export const SIDEBAR_KEYBOARD_STEP = 16;

const ONE_YEAR = 60 * 60 * 24 * 365;

export function clampSidebarWidth(width: number): number {
  if (!Number.isFinite(width)) return SIDEBAR_WIDTH_DEFAULT;
  return Math.round(Math.min(SIDEBAR_WIDTH_MAX, Math.max(SIDEBAR_WIDTH_MIN, width)));
}

/** Width from the cookie value, or the default when missing or invalid. */
export function parseSidebarWidth(value: string | undefined): number {
  return value ? clampSidebarWidth(Number(value)) : SIDEBAR_WIDTH_DEFAULT;
}

export function saveSidebarWidth(width: number): void {
  document.cookie = `${SIDEBAR_WIDTH_COOKIE}=${clampSidebarWidth(width)}; path=/; max-age=${ONE_YEAR}; samesite=lax`;
}
