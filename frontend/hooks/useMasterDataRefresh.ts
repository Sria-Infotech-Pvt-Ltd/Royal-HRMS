"use client";

import { useEffect, useRef } from "react";
import type { MasterKind } from "@/lib/masterData";
import { onMasterDataCreated } from "@/lib/masterDataEvents";

/** Calls `reload` when a new record of this kind is saved, in this tab or in the tab opened to add it. */
export function useMasterDataRefresh(kind: MasterKind | null, reload: (() => void) | undefined): void {
  const latestReload = useRef(reload);
  useEffect(() => { latestReload.current = reload; }, [reload]);

  useEffect(() => {
    if (!kind) return;
    return onMasterDataCreated(created => { if (created === kind) latestReload.current?.(); });
  }, [kind]);
}
