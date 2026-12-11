"use client";

import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";

/** The tab named in the address (`?tab=attendance`), or the default when it is missing or not one of the known tabs. */
export function tabFromParam<T extends string>(raw: string | null | undefined, allowed: readonly T[], defaultTab: T): T {
  return allowed.find(candidate => candidate === raw) ?? defaultTab;
}

/** The query string with the tab set (or removed, for the default tab). Every other parameter is kept as it was. */
export function withTabParam(search: string, param: string, value: string | null): string {
  const params = new URLSearchParams(search);
  if (value === null) params.delete(param);
  else params.set(param, value);
  const next = params.toString();
  return next ? `?${next}` : "";
}

/**
 * A page's selected tab, kept in the address bar so a refresh (or a copied link) stays on the same tab.
 *
 * The default tab keeps the address clean (no parameter). Picking a tab replaces the current history entry instead of adding
 * one, so Back still leaves the page rather than stepping through every tab. Following a link or using Back that changes the
 * parameter switches the tab too. Other query parameters on the address are left alone.
 */
export function useUrlTab<T extends string>(
  allowed: readonly T[],
  defaultTab: T,
  param = "tab",
): readonly [T, (next: T) => void] {
  const searchParams = useSearchParams();
  const fromAddress = tabFromParam(searchParams?.get(param), allowed, defaultTab);
  const [tab, setTabState] = useState<T>(fromAddress);

  // The address changed from outside (a link, Back/Forward): follow it.
  useEffect(() => {
    setTabState(fromAddress);
  }, [fromAddress]);

  const setTab = useCallback((next: T) => {
    setTabState(next);
    const search = withTabParam(window.location.search, param, next === defaultTab ? null : next);
    window.history.replaceState(null, "", `${window.location.pathname}${search}${window.location.hash}`);
  }, [defaultTab, param]);

  return [tab, setTab] as const;
}
