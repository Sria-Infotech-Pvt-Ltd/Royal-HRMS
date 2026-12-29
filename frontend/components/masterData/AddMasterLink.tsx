"use client";

// "(+) Add ...": opens the page that maintains this kind of record. It opens in a new tab on purpose: the form being filled in
// stays open behind it, so nothing typed (or attached) so far is lost, and the new record appears in its list by itself.

import type { MouseEvent } from "react";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { useT } from "@/hooks/useI18n";
import { MASTER_DATA, masterAddHref, type MasterKind } from "@/lib/masterData";

interface Props {
  kind: MasterKind;
  /** Set where the record can be added on this same page: called instead of opening another one. */
  onAdd?: () => void;
}

export function useCanAddMaster(kind: MasterKind | null, onAdd?: () => void): boolean {
  const user = useCurrentUser();
  return Boolean(onAdd) || (kind !== null && masterAddHref(kind, user) !== null);
}

export default function AddMasterLink({ kind, onAdd }: Props) {
  const t = useT();
  const user = useCurrentUser();
  const href = masterAddHref(kind, user);
  const label = <><i className="ti ti-plus" aria-hidden="true" /> {t("Add {name}", { name: t(MASTER_DATA[kind].label) })}</>;

  if (onAdd) return <button type="button" className="master-add" onClick={onAdd}>{label}</button>;
  if (!href) return null;

  // Opened by script so that the new tab is allowed to close itself after saving; the plain link remains the fallback.
  function openPage(event: MouseEvent<HTMLAnchorElement>) {
    if (!href || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (window.open(href, "_blank")) event.preventDefault();
  }
  return (
    <a className="master-add" href={href} target="_blank" rel="opener" onClick={openPage} title={t("Opens in a new tab. What you have filled in here is kept.")}>
      {label}
    </a>
  );
}
