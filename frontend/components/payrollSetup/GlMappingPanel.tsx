"use client";

// GL mapping: the account each salary component posts to (an earning's expense account, a deduction's liability account). A component in use
// with no account stops the accrual from posting; those are marked here.

import { useState } from "react";
import { useSetupList, useSetupSend } from "@/hooks/usePayrollSetup";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import type { GlMappingRow } from "@/types/payrollAccounting";
import styles from "./setup.module.css";

interface GlMappingPanelProps { canEdit: boolean }

export default function GlMappingPanel({ canEdit }: GlMappingPanelProps) {
  const t = useT();
  const { rows, loading, refetch } = useSetupList<GlMappingRow>(API.payroll.setup.glMappings);
  const { send, isSending } = useSetupSend();
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [problems, setProblems] = useState<string[]>([]);
  const [saved, setSaved] = useState("");
  const missing = rows.filter(row => row.is_missing).length;

  async function save(row: GlMappingRow) {
    const result = await send("post", API.payroll.setup.glMappings, { component_code: row.component_code, account_code: drafts[row.component_code] ?? row.account_code });
    setProblems(result.ok ? [] : result.problems.length ? result.problems : [result.message]);
    setSaved(result.ok ? row.component_code : "");
    if (result.ok) { setDrafts(({ [row.component_code]: _gone, ...rest }) => rest); refetch(); }
  }

  return (
    <div>
      <p className="hint" style={{ marginBottom: 10 }}>
        {t("An earning posts to an expense account, a deduction to a liability account.")} {missing > 0 ? t("{count} components have no account yet.", { count: missing }) : t("Every component has an account.")}
      </p>
      {problems.length > 0 && <div className={styles.problems} role="alert" style={{ marginBottom: 12 }}><ul>{problems.map(problem => <li key={problem}>{problem}</li>)}</ul></div>}
      {saved && <p className="hint" role="status">{t("Account saved for")} {saved}</p>}
      <div className={styles.wrap}>
        {loading ? <div className={styles.empty}>{t("Loading…")}</div> : (
          <table className={styles.table}>
            <thead><tr><th>{t("Component")}</th><th>{t("Name")}</th><th>{t("Type")}</th><th>{t("Account")}</th><th /></tr></thead>
            <tbody>{rows.map(row => (
              <tr key={row.component_code}>
                <td className={styles.mono}>{row.component_code}</td><td>{row.name}</td>
                <td>{row.account_kind === "expense" ? t("Expense account") : t("Liability account")}</td>
                <td>
                  <input className="finput" style={{ width: 200, height: 34 }} value={drafts[row.component_code] ?? row.account_code} disabled={!canEdit} maxLength={40}
                    aria-label={`${t("Account for")} ${row.component_code}`} onChange={event => setDrafts({ ...drafts, [row.component_code]: event.target.value })} />
                  {row.is_missing && <span className="chip warn" style={{ marginLeft: 6 }}>{t("Missing")}</span>}
                </td>
                <td>{canEdit && <button className="btn btn-ghost btn-sm" type="button" disabled={isSending} aria-label={`${t("Save account for")} ${row.component_code}`} onClick={() => save(row)}>{t("Save")}</button>}</td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </div>
    </div>
  );
}
