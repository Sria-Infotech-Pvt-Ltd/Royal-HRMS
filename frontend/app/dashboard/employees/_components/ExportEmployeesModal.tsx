"use client";

import { useEffect, useRef, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { postDownloadBlobFile } from "@/lib/downloadFile";
import Modal from "@/components/Modal";
import {
  allowedFieldKeys,
  buildExportRequest,
  defaultFieldKeys,
  employeeExportFilename,
  exportRequestProblem,
  hasActiveFilters,
  setGroupFields,
  type EmployeeListFilters,
  type ExportCatalogue,
  type ExportScope,
} from "@/lib/employeeExport";

interface Props {
  selectedIds: string[];
  filters:     EmployeeListFilters;
  onClose:     () => void;
  onExported?: () => void;
}

export default function ExportEmployeesModal({ selectedIds, filters, onClose, onExported }: Props) {
  const [catalogue, setCatalogue] = useState<ExportCatalogue | null>(null);
  const [loadError, setLoadError] = useState("");
  const [scope,     setScope]     = useState<ExportScope>(
    selectedIds.length > 0 ? "selected" : hasActiveFilters(filters) ? "filtered" : "all",
  );
  const [fields,    setFields]    = useState<string[]>([]);
  const [exporting, setExporting] = useState(false);
  const [error,     setError]     = useState("");
  const inFlight = useRef(false);

  useEffect(() => {
    let cancelled = false;
    clientApi.get<{ data: ExportCatalogue }>(API.employees.export)
      .then(({ data }) => {
        if (cancelled) return;
        setCatalogue(data.data);
        setFields(defaultFieldKeys(data.data.groups));
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setLoadError((err as { message?: string })?.message || "Could not load export options.");
      });
    return () => { cancelled = true; };
  }, []);

  function toggleField(key: string) {
    setError("");
    setFields(prev => prev.includes(key) ? prev.filter(k => k !== key) : [...prev, key]);
  }

  async function doExport() {
    if (!catalogue || inFlight.current) return;
    const problem = exportRequestProblem(scope, fields, selectedIds.length);
    if (problem) { setError(problem); return; }
    inFlight.current = true;
    setExporting(true);
    setError("");
    const body = buildExportRequest(scope, fields, selectedIds, filters, catalogue.groups);
    const result = await postDownloadBlobFile(API.employees.export, body, employeeExportFilename());
    inFlight.current = false;
    setExporting(false);
    if (result.success) {
      onExported?.();
      onClose();
    } else {
      setError(result.message || "Export failed. Please try again.");
    }
  }

  const filtersActive = hasActiveFilters(filters);
  const scopeOptions: { value: ExportScope; label: string; hint: string; disabled: boolean }[] = [
    {
      value: "selected",
      label: `Selected employees (${selectedIds.length})`,
      hint: selectedIds.length
        ? "Only the rows you ticked (across pages of the current results)."
        : "Tick rows in the table to use this option.",
      disabled: selectedIds.length === 0,
    },
    {
      value: "filtered",
      label: "Employees matching current filters",
      hint: filtersActive ? "All pages, not just the one on screen." : "No filters are applied right now.",
      disabled: !filtersActive,
    },
    { value: "all", label: "All employees I can access", hint: "Everyone within your access scope.", disabled: false },
  ];

  return (
    <Modal
      title="Export Employees to Excel"
      onClose={onClose}
      size="lg"
      scrollBody
      closeDisabled={exporting}
      footer={
        <>
          <button className="btn btn-ghost" onClick={onClose} disabled={exporting} suppressHydrationWarning>
            Cancel
          </button>
          <button
            className="btn btn-filled"
            onClick={doExport}
            disabled={!catalogue || exporting || fields.length === 0}
            suppressHydrationWarning
            style={{ display: "flex", alignItems: "center", gap: 6 }}
          >
            {exporting
              ? <><i className="ti ti-loader-2 animate-spin" /> Exporting…</>
              : <><i className="ti ti-file-spreadsheet" /> Export</>}
          </button>
        </>
      }
    >
      {loadError ? (
        <p role="alert" style={{ fontSize: 13, color: "var(--error)" }}>{loadError}</p>
      ) : !catalogue ? (
        <div className="flex items-center gap-2 text-[13px] text-[var(--on-variant)]">
          <i className="ti ti-loader-2 animate-spin" style={{ color: "var(--primary)" }} /> Loading export options…
        </div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
          {/* Scope */}
          <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
            <legend className="text-[12px] font-semibold uppercase tracking-wide text-[var(--on-variant)] mb-2">
              Employees to export
            </legend>
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {scopeOptions.map(o => (
                <label key={o.value}
                  style={{ display: "flex", gap: 10, alignItems: "flex-start", opacity: o.disabled ? 0.5 : 1,
                           cursor: o.disabled ? "not-allowed" : "pointer" }}>
                  <input
                    type="radio" name="export-scope" value={o.value}
                    checked={scope === o.value} disabled={o.disabled || exporting}
                    onChange={() => { setScope(o.value); setError(""); }}
                    style={{ marginTop: 3 }}
                  />
                  <span>
                    <span className="text-[13px] font-medium text-[var(--on-bg)] block">{o.label}</span>
                    <span className="text-[12px] text-[var(--on-variant)]">{o.hint}</span>
                  </span>
                </label>
              ))}
            </div>
            <p className="text-[12px] text-[var(--on-variant)] mt-2">
              Up to {catalogue.max_rows.toLocaleString()} employees per export.
            </p>
          </fieldset>

          {/* Fields */}
          <div>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 8 }}>
              <span className="text-[12px] font-semibold uppercase tracking-wide text-[var(--on-variant)]">
                Fields ({fields.length} selected)
              </span>
              <span style={{ display: "flex", gap: 6 }}>
                <button className="btn btn-ghost btn-sm" disabled={exporting} suppressHydrationWarning
                  onClick={() => { setFields(allowedFieldKeys(catalogue.groups)); setError(""); }}>
                  Select All
                </button>
                <button className="btn btn-ghost btn-sm" disabled={exporting} suppressHydrationWarning
                  onClick={() => setFields(defaultFieldKeys(catalogue.groups))}>
                  Standard
                </button>
                <button className="btn btn-ghost btn-sm" disabled={exporting} suppressHydrationWarning
                  onClick={() => setFields([])}>
                  Clear
                </button>
              </span>
            </div>
            {!catalogue.can_view_sensitive && (
              <p className="text-[12px] text-[var(--on-variant)] mb-2">
                <i className="ti ti-lock" /> Sensitive fields (date of birth, addresses, statutory and bank details)
                need employee edit access and are not available to you.
              </p>
            )}
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(240px, 1fr))", gap: 12 }}>
              {catalogue.groups.map(group => {
                const allowed = group.fields.filter(f => f.allowed);
                const allOn = allowed.length > 0 && allowed.every(f => fields.includes(f.key));
                return (
                  <div key={group.key} className="rounded-lg border border-[var(--outline-v)]" style={{ padding: 12 }}>
                    <label style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 8,
                                    cursor: allowed.length ? "pointer" : "not-allowed" }}>
                      <input
                        type="checkbox" checked={allOn} disabled={!allowed.length || exporting}
                        onChange={e => { setFields(prev => setGroupFields(prev, group, e.target.checked)); setError(""); }}
                        aria-label={`Select all ${group.label}`}
                      />
                      <span className="text-[13px] font-semibold text-[var(--on-bg)]">{group.label}</span>
                    </label>
                    <div style={{ display: "flex", flexDirection: "column", gap: 4, paddingLeft: 4 }}>
                      {group.fields.map(f => (
                        <label key={f.key}
                          title={!f.allowed ? "Requires employee edit access" : f.masked ? "Exported masked (last 4 characters only)" : undefined}
                          style={{ display: "flex", alignItems: "center", gap: 8, opacity: f.allowed ? 1 : 0.5,
                                   cursor: f.allowed ? "pointer" : "not-allowed" }}>
                          <input
                            type="checkbox" checked={fields.includes(f.key)}
                            disabled={!f.allowed || exporting}
                            onChange={() => toggleField(f.key)}
                          />
                          <span className="text-[13px] text-[var(--on-bg)]">
                            {f.label}
                            {f.sensitive && f.allowed && !f.masked && (
                              <i className="ti ti-shield-lock" style={{ marginLeft: 4, fontSize: 12, color: "var(--warn, #b26a00)" }} />
                            )}
                            {!f.allowed && <i className="ti ti-lock" style={{ marginLeft: 4, fontSize: 12 }} />}
                            {f.sheet === "experience" && (
                              <span className="text-[11px] text-[var(--on-variant)]" style={{ marginLeft: 4 }}>
                                (Previous Experience sheet)
                              </span>
                            )}
                          </span>
                        </label>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
            <p className="text-[12px] text-[var(--on-variant)] mt-2">
              PAN, UAN, ESI and bank account numbers are always exported masked. Previous employer, designation and
              reason for leaving are written to a separate &quot;Previous Experience&quot; sheet, one row per record, linked by
              Employee ID. Salary and uploaded files are not included; use Payroll for salary reports.
            </p>
          </div>

          {error && (
            <p role="alert" style={{ fontSize: 13, color: "var(--error)" }}>{error}</p>
          )}
        </div>
      )}
    </Modal>
  );
}
