"use client";

// The dropdown lists of one form step, loaded together: every list is independent, so one that fails leaves only its own
// dropdown empty, and one list can be loaded again (a new record was just added to it) without touching the others. The answer
// is kept for a few minutes, so going back and forth between the steps of a form does not ask for the same lists again.

import { useCallback, useEffect, useState } from "react";
import { onMasterDataCreated } from "@/lib/masterDataEvents";
import type { MasterListState } from "@/components/masterData/MasterDataHint";

type Lists<T> = { [K in keyof T]: unknown[] };

export interface LookupSource<T extends Lists<T>> {
  empty: T;
  loaders: { [K in keyof T]: () => Promise<T[K]> };
  kept: { lists: T; expiresAt: number } | null;
}

const KEEP_MS = 5 * 60 * 1000;

/** Call once per module. A new master record can belong to any of the lists, so what was kept is dropped when one is added. */
export function createLookupSource<T extends Lists<T>>(empty: T, loaders: LookupSource<T>["loaders"]): LookupSource<T> {
  const source: LookupSource<T> = { empty, loaders, kept: null };
  onMasterDataCreated(() => { source.kept = null; });
  return source;
}

interface LoadState<T> {
  lists: T;
  isLoading: boolean;
  failed: (keyof T)[];
}

const isFresh = <T extends Lists<T>>(source: LookupSource<T>): boolean => source.kept !== null && source.kept.expiresAt > Date.now();

export function useLookupSet<T extends Lists<T>>(source: LookupSource<T>) {
  const [state, setState] = useState<LoadState<T>>({ lists: source.empty, isLoading: true, failed: [] });

  const loadOne = useCallback(<K extends keyof T>(key: K): Promise<boolean> =>
    source.loaders[key]().then(
      rows => {
        setState(current => ({ ...current, lists: { ...current.lists, [key]: rows }, failed: current.failed.filter(entry => entry !== key) }));
        return true;
      },
      () => {
        setState(current => (current.failed.includes(key) ? current : { ...current, failed: [...current.failed, key] }));
        return false;
      },
    ), [source]);

  useEffect(() => {
    if (source.kept && isFresh(source)) {
      setState({ lists: source.kept.lists, isLoading: false, failed: [] });
      return;
    }
    let isCurrent = true;
    // Object.keys only knows strings; these are exactly the keys the source was made with.
    const keys = Object.keys(source.loaders) as (keyof T)[];
    Promise.all(keys.map(key => loadOne(key))).then(results => {
      if (!isCurrent) return;
      setState(current => {
        // Only a complete answer is kept: a list that failed must be asked for again next time.
        if (results.every(Boolean)) source.kept = { lists: current.lists, expiresAt: Date.now() + KEEP_MS };
        return { ...current, isLoading: false };
      });
    });
    return () => { isCurrent = false; };
  }, [source, loadOne]);

  const stateOf = (key: keyof T): MasterListState => ({
    loading: state.isLoading,
    error: state.failed.includes(key) ? "failed" : null,
    refetch: () => { void loadOne(key); },
  });
  return { lists: state.lists, stateOf };
}
