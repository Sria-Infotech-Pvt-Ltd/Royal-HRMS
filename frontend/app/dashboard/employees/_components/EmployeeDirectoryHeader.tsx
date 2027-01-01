"use client";

import { useT } from "@/hooks/useI18n";
import DraftsPopover from "./DraftsPopover";

interface Props {
  totalHeadcount: number;
  canCreate: boolean;
  /** employees.edit — the artifact reserves AI Assist for the HR persona. */
  canUseAiAssist: boolean;
  /** employees.export — Payroll Admin and HR have it; a Reporting Manager does not. */
  canExport: boolean;
  onResumeDraft: (hireActionId: string) => void;
  onOpenAiAssist: () => void;
  /** Opens the Excel export dialog. */
  onExport: () => void;
  /** Opens the spreadsheet import; for the same people as Hire employee (employees.create). */
  onBulkImport: () => void;
  onHireEmployee: () => void;
  /** employees.edit: opens the bulk "Assign managers" action. */
  canAssignManagers?: boolean;
  onAssignManagers?: () => void;
}

export default function EmployeeDirectoryHeader({
  totalHeadcount, canCreate, canUseAiAssist, canExport, onResumeDraft, onOpenAiAssist, onExport, onBulkImport, onHireEmployee, canAssignManagers, onAssignManagers,
}: Props) {
  const t = useT();
  return (
    <div className="pagehead">
      <div style={{ minWidth: 0, flex: "1 1 0" }}>
        <h1>{t("Employee")} <em className="hl">{t("directory")}</em></h1>
        <p className="lede">
          {t("Everyone on the payroll, and everyone on their way onto it. Hire a new employee, track onboarding, and see who is still missing the details that gate a payroll run.")}
        </p>
        <div className="headacts" style={{ gap: 10 }}>
          {canCreate && <DraftsPopover onResume={onResumeDraft} />}
          {canUseAiAssist && (
            <button
              className="btn btn-ghost" style={{ display: "flex", alignItems: "center", gap: 6, position: "relative" }}
              onClick={onOpenAiAssist} suppressHydrationWarning
            >
              <i className="ti ti-sparkles" style={{ fontSize: 15 }} /> {t("AI Assist")}
              <span style={{ width: 6, height: 6, borderRadius: "50%", background: "var(--success)", position: "absolute", top: 4, right: 4 }} />
            </button>
          )}
          {canExport && (
            <button
              className="btn btn-ghost" style={{ display: "flex", alignItems: "center", gap: 6 }}
              onClick={onExport} suppressHydrationWarning
            >
              <i className="ti ti-file-spreadsheet" style={{ fontSize: 15 }} /> {t("Export Excel")}
            </button>
          )}
          {canAssignManagers && onAssignManagers && (
            <button className="btn btn-ghost" style={{ display: "flex", alignItems: "center", gap: 6 }} onClick={onAssignManagers} suppressHydrationWarning>
              <i className="ti ti-users-group" style={{ fontSize: 15 }} /> {t("Assign managers")}
            </button>
          )}
          {canCreate && (
            <button
              type="button" className="btn btn-ghost" style={{ display: "flex", alignItems: "center", gap: 6 }}
              onClick={onBulkImport} title={t("Bulk import employees from a spreadsheet")} suppressHydrationWarning
            >
              <i className="ti ti-file-upload" style={{ fontSize: 15 }} /> {t("Bulk Import")}
            </button>
          )}
          {canCreate && (
            <button onClick={onHireEmployee} suppressHydrationWarning
              className="btn btn-filled" style={{ display: "flex", alignItems: "center", gap: 6 }}>
              <i className="ti ti-plus" style={{ fontSize: 15 }} />
              {t("Hire employee")}
            </button>
          )}
        </div>
      </div>
      <div className="bignum" style={{ flexShrink: 0 }}>
        <div className="saved" style={{ gap: 6, fontSize: 12, color: "var(--success)" }}>
          <i style={{ width: 6, height: 6, background: "var(--success)" }} /> {t("All changes saved")}
        </div>
        <div className="n" style={{ fontWeight: 800, color: "var(--on-bg)" }}>{totalHeadcount}</div>
        <div className="l" style={{ fontSize: 11, letterSpacing: "0.04em", color: "var(--on-variant)" }}>{t("CURRENTLY EMPLOYED")}</div>
      </div>
    </div>
  );
}
