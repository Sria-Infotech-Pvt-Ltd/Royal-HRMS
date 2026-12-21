"use client";

import { useRouter } from "next/navigation";
import { canOpenRoute, type RouteAccessInput, type RouteOpener } from "@/lib/routeAccess";

/**
 * Turns a page address into a click handler, but only when proxy.ts would let this person open it; otherwise the item is
 * not a link (it would only bounce them back to /dashboard). Pass the server-provided session, so the server HTML and
 * the first browser render agree on what is a link.
 */
export function useRouteLink(access: RouteAccessInput): RouteOpener {
  const router = useRouter();
  return href => (canOpenRoute(access, href) ? () => router.push(href) : undefined);
}
