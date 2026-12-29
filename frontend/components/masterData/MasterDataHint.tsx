"use client";

// Goes under a field whose choices are master records (Company Codes, positions, leave types ...). It shows nothing while there
// are choices. With none it says so and offers "(+) Add", and when the list could not be loaded it offers to try again. A record
// added in the meantime, here or in the tab the link opened, reloads the list without touching the rest of the form.

import { useEffect } from "react";
import { useMasterDataRefresh } from "@/hooks/useMasterDataRefresh";
import { useT } from "@/hooks/useI18n";
import type { MasterKind } from "@/lib/masterData";
import AddMasterLink, { useCanAddMaster } from "./AddMasterLink";

/** How a list of choices is doing. A useFetch() result fits as it is. */
export interface MasterListState {
  loading?: boolean;
  error?: string | null;
  refetch: () => void;
  refetchQuietly?: () => void;
}

export interface MasterSource {
  kind: MasterKind;
  list: MasterListState;
  onAdd?: () => void;
}

interface Props extends MasterSource {
  /** How many records there are to choose from. */
  count: number;
}

export default function MasterDataHint({ kind, list, count, onAdd }: Props) {
  const t = useT();
  const canAdd = useCanAddMaster(kind, onAdd);
  const reload = list.refetchQuietly ?? list.refetch;
  useMasterDataRefresh(kind, reload);

  // An existing record may have been changed instead (an org unit marked as a department): while there is nothing to choose, look
  // again whenever the person comes back to this tab.
  const isEmpty = count === 0;
  useEffect(() => {
    if (!isEmpty) return;
    const lookAgain = () => { if (document.visibilityState === "visible") reload(); };
    document.addEventListener("visibilitychange", lookAgain);
    return () => document.removeEventListener("visibilitychange", lookAgain);
  }, [isEmpty, reload]);

  if (count > 0 || list.loading) return null;
  if (list.error) {
    return (
      <div className="master-hint is-error" role="status">
        <span>{t("Could not load this list.")}</span>
        <button type="button" className="master-add" onClick={list.refetch}><i className="ti ti-refresh" aria-hidden="true" /> {t("Try again")}</button>
      </div>
    );
  }
  return (
    <div className="master-hint" role="status">
      <span>{canAdd ? t("No data available") : t("No data available. Ask your administrator to add it.")}</span>
      {canAdd && <AddMasterLink kind={kind} onAdd={onAdd} />}
    </div>
  );
}
