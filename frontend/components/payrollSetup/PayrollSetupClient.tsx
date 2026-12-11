"use client";

// Payroll setup (new engine): salary components, structures, assignments, payroll periods, tax slabs and settings.
// Anyone with payroll.view can look; payroll.edit can change. The current payroll runs are untouched by this screen.

import Link from "next/link";
import { useUrlTab } from "@/hooks/useUrlTab";
import { usePermission } from "@/hooks/usePermission";
import { useT } from "@/hooks/useI18n";
import AccountingTab from "./AccountingTab";
import AdditionalSalaryTab from "./AdditionalSalaryTab";
import AssignmentsTab from "./AssignmentsTab";
import BankFileTab from "./BankFileTab";
import ComponentsTab from "./ComponentsTab";
import CtcConversionTab from "./CtcConversionTab";
import OpeningBalancesTab from "./OpeningBalancesTab";
import PayrollEntryTab from "./PayrollEntryTab";
import PeriodsTab from "./PeriodsTab";
import ReportsTab from "./ReportsTab";
import SettingsTab from "./SettingsTab";
import ShadowTab from "./ShadowTab";
import SlipsTab from "./SlipsTab";
import TaxInputsTab from "./TaxInputsTab";
import StructuresTab from "./StructuresTab";
import TaxSlabsTab from "./TaxSlabsTab";

const TABS = [
  { key: "components", label: "Salary components" },
  { key: "structures", label: "Salary structures" },
  { key: "assignments", label: "Assignments" },
  { key: "periods", label: "Payroll periods" },
  { key: "tax", label: "Income tax slabs" },
  { key: "slips", label: "Salary slips" },
  { key: "entries", label: "Payroll entry" },
  { key: "taxinputs", label: "Tax inputs" },
  { key: "opening", label: "Opening balances" },
  { key: "accounting", label: "Accounting" },
  { key: "bank", label: "Bank file" },
  { key: "reports", label: "Reports" },
  { key: "additional", label: "Additional salary" },
  { key: "shadow", label: "Shadow comparison" },
  { key: "conversion", label: "CTC conversion" },
  { key: "settings", label: "Settings" },
] as const;
type TabKey = (typeof TABS)[number]["key"];
const TAB_KEYS: readonly TabKey[] = TABS.map(item => item.key);

export default function PayrollSetupClient() {
  const t = useT();
  const canEdit = usePermission("payroll.edit");
  // The open tab lives in the address (?tab=slips) so a refresh stays on it.
  const [tab, setTab] = useUrlTab<TabKey>(TAB_KEYS, "components");

  return (
    <div className="page">
      <div className="pagehead">
        <div>
          <div className="crumb"><Link href="/dashboard/payroll">{t("Payroll")}</Link> / <b>{t("Setup")}</b></div>
          <h1>{t("Payroll setup")}</h1>
          <p className="lede">{t("Components, structures and tax rules for the new payroll engine.")}</p>
        </div>
      </div>
      <div className="seg" role="group" aria-label={t("Payroll setup")} style={{ flexWrap: "wrap" }}>
        {TABS.map(item => (
          <button key={item.key} type="button" aria-pressed={tab === item.key} onClick={() => setTab(item.key)}>
            {t(item.label)}
          </button>
        ))}
      </div>
      <div>
        {tab === "components" && <ComponentsTab canEdit={canEdit} />}
        {tab === "structures" && <StructuresTab canEdit={canEdit} />}
        {tab === "assignments" && <AssignmentsTab canEdit={canEdit} />}
        {tab === "periods" && <PeriodsTab canEdit={canEdit} />}
        {tab === "tax" && <TaxSlabsTab canEdit={canEdit} />}
        {tab === "slips" && <SlipsTab canEdit={canEdit} />}
        {tab === "entries" && <PayrollEntryTab canEdit={canEdit} />}
        {tab === "taxinputs" && <TaxInputsTab canEdit={canEdit} />}
        {tab === "opening" && <OpeningBalancesTab canEdit={canEdit} />}
        {tab === "accounting" && <AccountingTab canEdit={canEdit} />}
        {tab === "bank" && <BankFileTab canEdit={canEdit} />}
        {tab === "reports" && <ReportsTab />}
        {tab === "additional" && <AdditionalSalaryTab canEdit={canEdit} />}
        {tab === "shadow" && <ShadowTab canEdit={canEdit} />}
        {tab === "conversion" && <CtcConversionTab canEdit={canEdit} />}
        {tab === "settings" && <SettingsTab canEdit={canEdit} />}
      </div>
    </div>
  );
}
