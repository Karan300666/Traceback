import "server-only";

import { headers } from "next/headers";
import { redirect } from "next/navigation";

import { PATH_HEADER, unavailableUrl } from "@/lib/unavailable";

/**
 * Send the user to /unavailable when a server-side page load finds the backend down
 * (isBackendDown). The page they were loading comes from the proxy's header and is checked
 * again with safeNextPath before it is used.
 */
export async function redirectToUnavailable(): Promise<never> {
  const from = (await headers()).get(PATH_HEADER);
  redirect(unavailableUrl(from));
}
