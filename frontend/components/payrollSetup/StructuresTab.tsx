"use client";

// Salary structures: every version with its status, a quick "new structure" form, and the editor for the one opened.

import { useState } from "react";
import FieldError from "@/components/shared/FieldError";
import { useSetupList, useSetupSend } from "@/hooks/usePayrollSetup";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import type { SalaryStructure } from "@/types/payrollSetup";
import StructureEditor from "./StructureEditor";
import styles from "./setup.module.css";

const STATUS_TONE: Record<SalaryStructure["status"], string> = { draft: "warn", published: "ok", retired: "" };
export const FREQUENCY_LABELS: Record<SalaryStructure["payroll_frequency"], string> = {
  monthly: "Monthly", fortnightly: "Fortnightly", biweekly: "Bi-weekly", weekly: "Weekly", daily: "Daily",
};

interface StructuresTabProps { canEdit: boolean }

export default function StructuresTab({ canEdit }: StructuresTabProps) {
  const t = useT();
  const { rows, loading, refetch } = useSetupList<SalaryStructure>(API.payroll.setup.structures);
  const { send, isSending } = useSetupSend();
  const [opened, setOpened] = useState<SalaryStructure | null>(null);
  const [draft, setDraft] = useState({ code: "", name: "" });
  const [errors, setErrors] = useState<Record<string, string>>({});

  async function create() {
    const result = await send<SalaryStructure>("post", API.payroll.setup.structures, draft);
    if (!result.ok || !result.data) { setErrors({ ...result.fieldErrors, form: result.message }); return; }
    setDraft({ code: "", name: "" });
    setErrors({});
    refetch();
    setOpened(result.data);
  }

  return (
    <div>
      {canEdit && (
        <div className={styles.toolbar}>
          <input className={`finput ${styles.search}`} value={draft.code} placeholder={t("Code, e.g. STAFF-2026")} aria-label={t("Code")}
            onChange={event => setDraft({ ...draft, code: event.target.value.toUpperCase() })} />
          <input className={`finput ${styles.search}`} value={draft.name} placeholder={t("Name")} aria-label={t("Name")}
            onChange={event => setDraft({ ...draft, name: event.target.value })} />
          <button className="btn btn-filled" type="button" onClick={create} disabled={isSending || !draft.code || !draft.name}>
            <i className="ti ti-plus" /> {t("New structure")}
          </button>
          <FieldError message={errors.code || errors.form} />
        </div>
      )}
      <div className={styles.wrap}>
        {loading ? <div className={styles.empty}>{t("Loading…")}</div> : rows.length === 0 ? (
          <div className={styles.empty}>{t("No salary structures yet.")}</div>
        ) : (
          <table className={styles.table}>
            <thead>
              <tr><th>{t("Code")}</th><th>{t("Name")}</th><th>{t("Version")}</th><th>{t("Frequency")}</th><th>{t("Components")}</th><th>{t("Status")}</th></tr>
            </thead>
            <tbody>
              {rows.map(row => (
                <tr key={row.id} className={styles.clickable} onClick={() => setOpened(row)}>
                  <td className={styles.mono}>{row.code}</td>
                  <td>{row.name}{row.copied_from_code && <span className={styles.muted}> · {t("copy of {code}", { code: row.copied_from_code })}</span>}</td>
                  <td>{row.version}</td>
                  <td>{t(FREQUENCY_LABELS[row.payroll_frequency])}</td>
                  <td>{row.rows.length}</td>
                  <td><span className={`chip ${STATUS_TONE[row.status]}`}>{t(row.status_label)}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {opened && (
        <StructureEditor key={opened.id} structure={opened} canEdit={canEdit} onClose={() => setOpened(null)}
          onChanged={copy => { refetch(); if (copy) setOpened(copy); }} />
      )}
    </div>
  );
}
