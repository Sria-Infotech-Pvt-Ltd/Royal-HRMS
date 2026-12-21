"use client";

// Salary structure assignments: who is on which structure from when, with base and variable, draft / submitted /
// cancelled. Filter by employee or status; open one to submit or cancel it; create a new one.

import { useState } from "react";
import { formatDate } from "@/lib/formatDate";
import { useSetupList } from "@/hooks/usePayrollSetup";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import type { StructureAssignment } from "@/types/payrollSetup";
import AssignmentEditor from "./AssignmentEditor";
import styles from "./setup.module.css";

const STATUS_TONE: Record<StructureAssignment["status"], string> = { draft: "warn", submitted: "ok", cancelled: "" };

interface AssignmentsTabProps { canEdit: boolean }

export default function AssignmentsTab({ canEdit }: AssignmentsTabProps) {
  const t = useT();
  const [employee, setEmployee] = useState("");
  const [status, setStatus] = useState("");
  const [opened, setOpened] = useState<StructureAssignment | "new" | null>(null);
  const query: Record<string, string> = {};
  if (employee.trim()) query.employee = employee.trim();
  if (status) query.status = status;
  const { rows, loading, refetch } = useSetupList<StructureAssignment>(API.payroll.setup.assignments, query);

  return (
    <div>
      <div className={styles.toolbar}>
        <input className={`finput ${styles.search}`} value={employee} onChange={event => setEmployee(event.target.value)}
          placeholder={t("Employee ID")} aria-label={t("Employee ID")} />
        <select className="finput" style={{ width: 170, height: 38 }} value={status} onChange={event => setStatus(event.target.value)} aria-label={t("Status")}>
          <option value="">{t("All statuses")}</option>
          <option value="draft">{t("Draft")}</option>
          <option value="submitted">{t("Submitted")}</option>
          <option value="cancelled">{t("Cancelled")}</option>
        </select>
        <span className={styles.grow} />
        {canEdit && <button className="btn btn-filled" type="button" onClick={() => setOpened("new")}><i className="ti ti-plus" /> {t("New assignment")}</button>}
      </div>
      <div className={styles.wrap}>
        {loading ? <div className={styles.empty}>{t("Loading…")}</div> : rows.length === 0 ? (
          <div className={styles.empty}>{t("No assignments match.")}</div>
        ) : (
          <table className={styles.table}>
            <thead>
              <tr><th>{t("Employee")}</th><th>{t("Structure")}</th><th>{t("From date")}</th><th>{t("Base")}</th><th>{t("Variable")}</th><th>{t("Status")}</th></tr>
            </thead>
            <tbody>
              {rows.map(row => (
                <tr key={row.id} className={styles.clickable} onClick={() => setOpened(row)}>
                  <td>{row.employee_name} <span className={styles.muted}>{row.employee_code}</span></td>
                  <td className={styles.mono}>{row.structure_code ?? "—"}</td>
                  <td>{formatDate(row.from_date)}</td>
                  <td>{row.base}</td>
                  <td>{row.variable}</td>
                  <td><span className={`chip ${STATUS_TONE[row.status]}`}>{t(row.status_label)}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {opened && <AssignmentEditor assignment={opened === "new" ? null : opened} canEdit={canEdit} onClose={() => setOpened(null)} onSaved={refetch} />}
    </div>
  );
}
