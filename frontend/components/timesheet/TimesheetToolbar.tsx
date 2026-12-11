"use client";

// Week-wide one-click tools above the grid: copy last week's hours, clear the week. Row-level helpers live on each row.

import { useT } from "@/hooks/useI18n";

interface Props {
  isCopying: boolean;
  message: string | null;
  onCopyLastWeek: () => void;
  onClear: () => void;
}

export default function TimesheetToolbar({ isCopying, message, onCopyLastWeek, onClear }: Props) {
  const t = useT();
  return (
    <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", margin: "10px 0" }}>
      <button type="button" className="rvbtn" disabled={isCopying} onClick={onCopyLastWeek}>
        <i className="ti ti-copy" aria-hidden="true" /> {isCopying ? t("Copying…") : t("Copy last week")}
      </button>
      <button type="button" className="rvbtn ghost" onClick={onClear}>{t("Clear week")}</button>
      {message && <span role="status" style={{ fontSize: 12, color: "var(--muted)" }}>{message}</span>}
    </div>
  );
}
