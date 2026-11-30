"use client";

// Income tax slabs: one per regime per financial year, with its rows and charges. Open one to see or change it.

import { useState } from "react";
import { useSetupList } from "@/hooks/usePayrollSetup";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import type { TaxSlab } from "@/types/payrollSetup";
import TaxSlabEditor from "./TaxSlabEditor";
import styles from "./setup.module.css";

interface TaxSlabsTabProps { canEdit: boolean }

export default function TaxSlabsTab({ canEdit }: TaxSlabsTabProps) {
  const t = useT();
  const { rows, loading, refetch } = useSetupList<TaxSlab>(API.payroll.setup.taxSlabs);
  const [opened, setOpened] = useState<TaxSlab | "new" | null>(null);

  return (
    <div>
      <div className={styles.toolbar}>
        <span className={styles.grow} />
        {canEdit && <button className="btn btn-filled" type="button" onClick={() => setOpened("new")}><i className="ti ti-plus" /> {t("New tax slab")}</button>}
      </div>
      <div className={styles.wrap}>
        {loading ? <div className={styles.empty}>{t("Loading…")}</div> : rows.length === 0 ? (
          <div className={styles.empty}>{t("No income tax slabs yet.")}</div>
        ) : (
          <table className={styles.table}>
            <thead><tr><th>{t("Name")}</th><th>{t("Regime")}</th><th>{t("Financial year")}</th><th>{t("Standard exemption")}</th><th>{t("Slabs")}</th><th>{t("Charges")}</th></tr></thead>
            <tbody>
              {rows.map(row => (
                <tr key={row.id} className={styles.clickable} onClick={() => setOpened(row)}>
                  <td>{row.name || "—"}</td>
                  <td>{row.regime === "old" ? t("Old regime") : t("New regime")}</td>
                  <td>{row.financial_year_start}-{String(row.financial_year_start + 1).slice(2)}</td>
                  <td>{row.standard_exemption_amount}</td>
                  <td>{row.slabs.length}</td>
                  <td className={styles.muted}>{row.other_charges.map(charge => `${charge.name} ${charge.percent_of_tax}%`).join(", ") || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {opened && <TaxSlabEditor slab={opened === "new" ? null : opened} canEdit={canEdit} onClose={() => setOpened(null)} onSaved={refetch} />}
    </div>
  );
}
