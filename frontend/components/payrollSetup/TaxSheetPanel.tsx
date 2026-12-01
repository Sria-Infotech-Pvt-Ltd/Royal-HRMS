"use client";

// The income tax computation behind one slip: projected income, exemptions, taxable income, annual tax, what was already deducted,
// the months left and this month's tax. The server shows it only to payroll.view and the slip's own employee.

import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import type { TaxSheet } from "@/types/payrollSetup";
import styles from "./setup.module.css";

interface TaxSheetPanelProps { slipId: string }

export default function TaxSheetPanel({ slipId }: TaxSheetPanelProps) {
  const t = useT();
  const { data, loading, error } = useFetch<{ sheet: TaxSheet }>(API.payroll.setup.taxSheet(slipId));
  if (loading) return <div className={styles.muted}>{t("Loading…")}</div>;
  if (error || !data) return <div className={styles.muted}>{t("This slip has no income tax computation.")}</div>;
  const sheet = data.sheet;
  const rows: [string, string][] = [
    [t("Regime"), sheet.regime === "old" ? t("Old regime") : t("New regime")],
    [t("Months left (this one included)"), String(sheet.remaining_months)],
    [t("Income from the previous employer"), sheet.previous_employer_income],
    [t("Earned so far this year"), sheet.earned_so_far],
    [t("Projected income for the year"), sheet.projected_income],
    [t("Exemptions"), sheet.exemptions_total],
    [t("Standard deduction"), sheet.standard_deduction],
    [t("Taxable income"), sheet.taxable_income],
    [t("Tax on the slabs"), sheet.slab_tax],
    [t("Rebate"), sheet.rebate],
    [t("Surcharge"), sheet.surcharge],
    [t("Health and education cess"), sheet.cess],
    [t("Tax for the year"), sheet.annual_tax],
    [t("Tax already deducted"), sheet.tax_already_deducted],
    [t("Tax for this month"), sheet.this_month_tax],
  ];
  return (
    <div>
      <div className="sechead">{t("INCOME TAX COMPUTATION")}</div>
      <table className={styles.table}>
        <tbody>{rows.map(([label, value]) => <tr key={label}><td>{label}</td><td style={{ textAlign: "right" }}>{value}</td></tr>)}</tbody>
      </table>
    </div>
  );
}
