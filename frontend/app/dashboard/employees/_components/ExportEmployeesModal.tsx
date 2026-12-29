"use client";

// Employee Directory > Export Excel: opens with the columns the table shows, then downloads one row per employee it lists
// (every page) and one column per ticked field.

import { useMemo, useState } from "react";
import RefModal from "@/components/employees/RefModal";
import { useToast } from "@/components/ToastProvider";
import { useEmployeeExport } from "@/hooks/useEmployeeExport";
import { useT } from "@/hooks/useI18n";
import { columnsToExport, matchingCategories, selectableFields, withKeys } from "@/lib/employeeExportSelection";
import type { EmployeeExportRequest } from "@/types/employeeExport";
import ExportFieldCategory from "./ExportFieldCategory";

interface Props {
  /** The table's columns, in order. */
  columns: string[];
  /** How many employees the table lists, on all pages. */
  employeeCount: number;
  request: EmployeeExportRequest;
  onClose: () => void;
}

export default function ExportEmployeesModal({ columns, employeeCount, request, onClose }: Props) {
  const t = useT();
  const { showToast } = useToast();
  const { catalogue, loading, loadError, refetch, download, isExporting, exportError } = useEmployeeExport(request);
  const [choice, setChoice] = useState<Set<string> | null>(null);   // null = not touched yet: the table's columns
  const [query, setQuery] = useState("");

  const categories = useMemo(() => catalogue?.categories ?? [], [catalogue]);
  const available = useMemo(() => selectableFields(categories), [categories]);
  const selected = useMemo(() => choice ?? columnsToExport(columns, available), [choice, columns, available]);
  const shown = matchingCategories(categories, query, t);
  const hasSensitive = available.some(field => field.is_sensitive && selected.has(field.key));

  async function handleDownload() {
    if (await download([...selected])) {
      showToast(t("Employee directory exported."), "success");
      onClose();
    }
  }

  return (
    <RefModal
      title={t("Export")} accent={t("employees")} maxWidth={860} onClose={onClose} closeDisabled={isExporting}
      subtitle={catalogue ? t("All {count} employees in the table will be exported, with the columns ticked here.", { count: employeeCount }) : undefined}
      note={catalogue && (selected.size === 0
        ? <span role="alert" style={{ color: "var(--crit)" }}>{t("Choose at least one field.")}</span>
        : <span aria-live="polite">{t("{count} of {total} fields selected", { count: selected.size, total: available.length })}</span>)}
      actions={
        <>
          <button className="rvbtn ghost" type="button" onClick={onClose} disabled={isExporting}>{t("Cancel")}</button>
          <button className="rvbtn pri" type="button" onClick={handleDownload} disabled={isExporting || !catalogue || selected.size === 0 || employeeCount === 0}>
            <i className={`ti ${isExporting ? "ti-loader-2 animate-spin" : "ti-file-spreadsheet"}`} aria-hidden="true" /> {isExporting ? t("Exporting…") : t("Export Excel")}
          </button>
        </>
      }
    >
      {loading && !catalogue && <p className="hint" role="status"><i className="ti ti-loader-2 animate-spin" aria-hidden="true" /> {t("Loading…")}</p>}
      {loadError && !catalogue && (
        <div className="alert alert-error" role="alert">
          <i className="ti ti-alert-circle" /> {loadError} <button className="rvbtn" type="button" onClick={refetch}>{t("Try again")}</button>
        </div>
      )}
      {catalogue && (
        <>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8, position: "sticky", top: -12, zIndex: 1, background: "var(--surface)", padding: "4px 0" }}>
            <input
              className="finput" type="search" value={query} placeholder={t("Search fields")} aria-label={t("Search fields")}
              style={{ flex: "1 1 220px", width: "auto" }} onChange={event => setQuery(event.target.value)}
            />
            <button className="rvbtn" type="button" disabled={isExporting} onClick={() => setChoice(withKeys(selected, available.map(field => field.key), true))}>{t("Select All")}</button>
            <button className="rvbtn" type="button" disabled={isExporting} onClick={() => setChoice(new Set())}>{t("Clear All")}</button>
          </div>
          {employeeCount === 0 && <div className="alert alert-info" role="status">{t("No employees to export. Change the directory filters and try again.")}</div>}
          {exportError && <div className="alert alert-error" role="alert"><i className="ti ti-alert-circle" /> {exportError}</div>}
          {hasSensitive && (
            <div className="alert alert-info"><i className="ti ti-shield-lock" /> {t("This file will contain sensitive personal data. Store and share it carefully.")}</div>
          )}
          {shown.map(category => (
            <ExportFieldCategory
              key={category.key} category={category} selected={selected} isDisabled={isExporting}
              onToggle={(keys, isOn) => setChoice(withKeys(selected, keys, isOn))}
            />
          ))}
          {shown.length === 0 && <p className="hint" role="status">{t("No fields match your search.")}</p>}
        </>
      )}
    </RefModal>
  );
}
