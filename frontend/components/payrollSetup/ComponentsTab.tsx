"use client";

// Salary components: search, see each component's type, formula and flags, and open one to change it.

import { useState } from "react";
import { useSetupList } from "@/hooks/usePayrollSetup";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import type { SalaryComponent } from "@/types/payrollSetup";
import ComponentEditor from "./ComponentEditor";
import styles from "./setup.module.css";

interface ComponentsTabProps { canEdit: boolean }

export default function ComponentsTab({ canEdit }: ComponentsTabProps) {
  const t = useT();
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<SalaryComponent | "new" | null>(null);
  const { rows, loading, refetch } = useSetupList<SalaryComponent>(API.payroll.setup.components, search ? { q: search } : {});
  const known = rows.map(row => row.abbreviation);

  return (
    <div>
      <div className={styles.toolbar}>
        <input className={`finput ${styles.search}`} type="search" value={search} onChange={event => setSearch(event.target.value)}
          placeholder={t("Search by name or abbreviation")} aria-label={t("Search")} />
        <span className={styles.grow} />
        {canEdit && <button className="btn btn-filled" type="button" onClick={() => setEditing("new")}><i className="ti ti-plus" /> {t("New component")}</button>}
      </div>
      <div className={styles.wrap}>
        {loading ? <div className={styles.empty}>{t("Loading…")}</div> : rows.length === 0 ? (
          <div className={styles.empty}>{t("No salary components yet.")}</div>
        ) : (
          <table className={styles.table}>
            <thead>
              <tr><th>{t("Abbreviation")}</th><th>{t("Name")}</th><th>{t("Type")}</th><th>{t("Formula or amount")}</th><th>{t("Flags")}</th><th>{t("Status")}</th></tr>
            </thead>
            <tbody>
              {rows.map(row => (
                <tr key={row.id} className={styles.clickable} onClick={() => setEditing(row)}>
                  <td className={styles.mono}>{row.abbreviation}</td>
                  <td>{row.name}</td>
                  <td>{row.type === "deduction" || row.type === "statutory" ? t("Deduction") : t("Earning")}</td>
                  <td className={styles.mono}>{row.variable_based_on_taxable_salary ? t("Income tax projection") : row.amount_based_on_formula ? row.formula : row.default_amount ?? "—"}</td>
                  <td className={styles.muted}>
                    {[row.depends_on_payment_days && t("Prorated"), row.is_tax_applicable && t("Taxable"), row.is_statistical && t("Statistical"), row.condition && t("Conditional")]
                      .filter(Boolean).join(" · ") || "—"}
                  </td>
                  <td><span className={`chip ${row.is_active ? "ok" : ""}`}>{row.is_active ? t("Active") : t("Inactive")}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {editing && (
        <ComponentEditor component={editing === "new" ? null : editing} knownAbbreviations={known} canEdit={canEdit}
          onClose={() => setEditing(null)} onSaved={refetch} />
      )}
    </div>
  );
}
