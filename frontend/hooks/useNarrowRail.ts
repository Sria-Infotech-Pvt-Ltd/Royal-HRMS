"use client";

import { useCallback, useState } from "react";

const STORAGE_KEY = "hire-steps-narrow";

function readPreference(): boolean {
  if (typeof window === "undefined") return false;
  try { return window.localStorage.getItem(STORAGE_KEY) === "1"; } catch { return false; }
}

/** Whether the step list of the hire and edit screens is folded to its icons. Remembered in this browser. */
export function useNarrowRail() {
  const [isNarrow, setIsNarrow] = useState(readPreference);
  const toggle = useCallback(() => setIsNarrow(wasNarrow => {
    try { window.localStorage.setItem(STORAGE_KEY, wasNarrow ? "0" : "1"); } catch { /* storage unavailable: it opens wide next time */ }
    return !wasNarrow;
  }), []);
  return { isNarrow, toggle };
}
