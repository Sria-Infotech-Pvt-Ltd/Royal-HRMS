"use client";

import { useState } from "react";
import ConfirmModal from "@/components/ConfirmModal";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import { usePermission } from "@/hooks/usePermission";
import { useSalarySetup } from "@/hooks/useSalarySetup";
import { API } from "@/lib/api/endpoints";
import type { SalaryStructureListItem } from "@/types/payroll";
import type { SalaryEditChanges, SalarySetupFilter, SalarySetupRow } from "@/types/salarySetup";
import SalaryAssignModal from "./SalaryAssignModal";
import SalarySetupTable from "./SalarySetupTable";

const FILTERS: { value: SalarySetupFilter; label: string }[] = [
  { value: "all", label: "Everyone" },
  { value: "missing", label: "CTC missing" },
  { value: "configured", label: "CTC configured" },
  { value: "blocked", label: "Not payroll ready" },
  { value: "ready", label: "Payroll ready" },
  { value: "inactive", label: "Payroll inactive" },
];

export default function SalarySetupTab() {
  const t = useT();
  const { list, summary, search, setSearch, status, changeStatus, branch, changeBranch, page, setPage, save, correctEffectiveFrom, setPayrollActive, refresh } = useSalarySetup();
  const canEdit = usePermission("payroll.edit");
  const structureList = useFetch<SalaryStructureListItem[]>(API.payroll.structures);
  const [editing, setEditing] = useState<SalarySetupRow | null>(null);
  const [opensHistory, setOpensHistory] = useState(false);
  const [message, setMessage] = useState<{ text: string; isError: boolean } | null>(null);
  const [statusChange, setStatusChange] = useState<SalarySetupRow | null>(null);
  const [statusSaving, setStatusSaving] = useState(false);

  const rows = list.data?.results ?? [];
  const totals = summary.data;
  const branches = totals?.branches ?? [];

  function flash(text: string, isError = false, shownFor = isError ? 5000 : 3500) {
    setMessage({ text, isError });
    setTimeout(() => setMessage(null), shownFor);
  }

  function openEditor(row: SalarySetupRow, withHistory: boolean) {
    setOpensHistory(withHistory);
    setEditing(row);
  }

  async function saveEdits(changes: SalaryEditChanges) {
    if (!editing) return;
    const messages: string[] = [];
    if (changes.payrollActive !== null) messages.push(await setPayrollActive(editing.uuid, changes.payrollActive));
    if (changes.salary) messages.push((await save({ employee: editing.uuid, ...changes.salary })).message);
    if (changes.correctedEffectiveFrom && editing.salary) {
      messages.push(await correctEffectiveFrom(editing.salary.id, changes.correctedEffectiveFrom));
    }
    setEditing(null);
    flash(messages.join(" "), false, 10000);   // it can name a past salary, recomputed months and arrears: time to read it
  }

  function closeAfterDelete(text: string) {
    setEditing(null);
    refresh();
    flash(text, false, 10000);
  }

  async function confirmStatusChange() {
    if (!statusChange) return;
    setStatusSaving(true);
    try {
      flash(await setPayrollActive(statusChange.uuid, !statusChange.payroll_active));
    } catch (err: unknown) {
      const reason = (err as { message?: unknown } | null)?.message;   // clientApi's normalised error shape
      flash(typeof reason === "string" && reason ? reason : t("Something went wrong. Please try again."), true);
    } finally {
      setStatusSaving(false);
      setStatusChange(null);
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="stats-grid" style={{ marginBottom: 0 }}>
        <div className="stat-card"><div className="stat-label">{t("Total Employees")}</div><div className="stat-value">{totals?.total ?? "—"}</div><div className="stat-sub">{totals?.payroll_inactive ? t("{count} inactive for payroll", { count: totals.payroll_inactive }) : t("Active in system")}</div></div>
        <div className="stat-card">
          <div className="stat-label">{t("CTC Configured")}</div>
          <div className="stat-value" style={{ color: "var(--success)" }}>{totals?.configured ?? "—"}</div>
          <div className="stat-sub">{totals?.scheduled ? t("{count} start later", { count: totals.scheduled }) : t("Have a salary record")}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">{t("CTC Missing")}</div>
          <div className="stat-value" style={{ color: (totals?.missing ?? 0) > 0 ? "var(--warn)" : "var(--success)" }}>{totals?.missing ?? "—"}</div>
          <div className="stat-sub">{t("Employees need setup")}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">{t("Payroll Ready")}</div>
          <div className="stat-value" style={{ color: "var(--success)" }}>{totals?.payroll_ready ?? "—"}</div>
          <div className="stat-sub">{totals ? t("{count} not ready", { count: totals.blocked }) : ""}</div>
        </div>
      </div>

      {totals && totals.blocked > 0 && (
        <div className="alert alert-info" style={{ marginBottom: 0 }}>
          <i className="ti ti-info-circle" />
          <span>
            {t("Payroll ready needs: {requirements}. Blocked: {noRecord} without a current salary record, {noStructure} without a salary structure, {noBank} without bank details.", {
              requirements: totals.requirements.join("; "),
              noRecord: totals.blocked_by.no_salary_record,
              noStructure: totals.blocked_by.no_salary_structure,
              noBank: totals.blocked_by.no_bank_details,
            })}
          </span>
        </div>
      )}

      {/* The server lists, counts and assigns salaries for permanent employees only (services_salary_setup_eligibility). */}
      <div className="alert alert-info" style={{ marginBottom: 0 }}>
        <i className="ti ti-info-circle" />
        <span>{t("Salary Setup is available for permanent employees only.")}</span>
      </div>

      {message && <div className={`alert ${message.isError ? "alert-error" : "alert-success"}`}><i className={`ti ${message.isError ? "ti-alert-circle" : "ti-circle-check"}`} />{message.text}</div>}
      {list.error && <div className="alert alert-error" role="alert">{list.error}</div>}

      <div className="card">
        <div className="card-header">
          <div className="card-title"><i className="ti ti-currency-rupee" /> {t("Employee Salary Configuration")}</div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <select className="field-input field-select" style={{ width: 180 }} value={branch} onChange={event => changeBranch(event.target.value)} aria-label={t("Filter by branch")}>
              <option value="">{t("All branches")}</option>
              {branches.map(name => <option key={name} value={name}>{name}</option>)}
            </select>
            <select className="field-input field-select" style={{ width: 170 }} value={status} onChange={event => changeStatus(event.target.value as SalarySetupFilter)} aria-label={t("Filter employees")}>
              {FILTERS.map(filter => <option key={filter.value} value={filter.value}>{t(filter.label)}</option>)}
            </select>
            <div style={{ position: "relative" }}>
              <i className="ti ti-search" style={{ position: "absolute", left: 10, top: "50%", transform: "translateY(-50%)", color: "var(--on-variant)", fontSize: 14 }} />
              <input type="text" placeholder={t("Search employees…")} value={search} onChange={event => setSearch(event.target.value)} className="field-input" style={{ paddingLeft: 32, width: 220 }} aria-label={t("Search employees")} />
            </div>
          </div>
        </div>

        {list.loading && <div style={{ padding: 24, textAlign: "center", color: "var(--on-variant)" }}><i className="ti ti-loader-2 animate-spin" /> {t("Loading…")}</div>}
        {!list.loading && rows.length === 0 && <div style={{ padding: 24, textAlign: "center", color: "var(--on-variant)", fontSize: 13 }}>{t("No eligible permanent employees found.")}</div>}
        {rows.length > 0 && (
          <SalarySetupTable rows={rows} onEdit={row => openEditor(row, false)} onShowHistory={row => openEditor(row, true)} onTogglePayrollActive={canEdit ? setStatusChange : undefined} />
        )}

        {list.data && list.data.total_pages > 1 && (
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "12px 20px", borderTop: "1px solid var(--outline-v)" }}>
            <span style={{ fontSize: 12, color: "var(--on-variant)" }}>{t("Page {page} of {pages} · {count} employees", { page: list.data.page, pages: list.data.total_pages, count: list.data.count })}</span>
            <div style={{ display: "flex", gap: 6 }}>
              <button className="btn btn-ghost btn-sm" type="button" disabled={page <= 1} onClick={() => setPage(page - 1)}><i className="ti ti-chevron-left" /> {t("Prev")}</button>
              <button className="btn btn-ghost btn-sm" type="button" disabled={page >= list.data.total_pages} onClick={() => setPage(page + 1)}>{t("Next")} <i className="ti ti-chevron-right" /></button>
            </div>
          </div>
        )}
      </div>

      {statusChange && (
        <ConfirmModal
          title={statusChange.payroll_active
            ? t("Leave {name} out of payroll?", { name: statusChange.full_name })
            : t("Include {name} in payroll again?", { name: statusChange.full_name })}
          body={statusChange.payroll_active
            ? t("{name} will not be calculated in payroll until made active again. A draft payslip is removed when the payroll is recomputed; approved or paid payroll does not change.", { name: statusChange.full_name })
            : t("{name} will be calculated in payroll again. Recompute an open payroll to add them to it.", { name: statusChange.full_name })}
          confirmLabel={statusSaving ? t("Saving…") : statusChange.payroll_active ? t("Deactivate") : t("Activate")}
          danger={statusChange.payroll_active}
          saving={statusSaving}
          onConfirm={confirmStatusChange}
          onCancel={() => setStatusChange(null)}
        />
      )}
      {editing && <SalaryAssignModal employee={editing} structures={structureList.data ?? []} structureList={structureList} canChangePayrollStatus={canEdit} opensHistory={opensHistory} onClose={() => setEditing(null)} onSave={saveEdits} onHistoryDeleted={closeAfterDelete} />}
    </div>
  );
}
