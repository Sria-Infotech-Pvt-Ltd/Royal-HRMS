"use client";

// Run Payroll > Employees: who this payroll leaves out, and why. Three different cases, never mixed:
//   - their salary starts after this month: nothing is owed and nothing needs doing, so it is a plain grey note;
//   - their account is disabled in the Employee Directory: they are not paid until it is enabled, so it is a warning;
//   - no salary at all: HR has to set one, so it is a warning.

import { useState, type ReactNode } from "react";
import { useT } from "@/hooks/useI18n";
import { formatDate } from "@/lib/formatDate";
import type { EligibleEmployee } from "@/types/payroll";

interface NoticeProps {
  tone: "note" | "warning";
  message: string;
  /** The names, shown on request (or straight away while a search is looking for someone in the list). */
  names: ReactNode;
  isForcedOpen: boolean;
}

function LeftOutNotice({ tone, message, names, isForcedOpen }: NoticeProps) {
  const t = useT();
  const [isOpen, setIsOpen] = useState(false);
  const isShown = isOpen || isForcedOpen;
  const isWarning = tone === "warning";
  const noteStyle = { background: "var(--bg-low)", color: "var(--on-variant)", border: "1px solid var(--outline-v)" };

  return (
    <div className={isWarning ? "alert alert-warn" : "alert"} style={{ margin: "12px 20px 0", ...(isWarning ? {} : noteStyle) }}>
      <i className={isWarning ? "ti ti-alert-triangle" : "ti ti-info-circle"} aria-hidden="true" />
      <div style={{ flex: 1 }}>
        <div style={{ display: "flex", justifyContent: "space-between", gap: 10 }}>
          <span>{message}</span>
          <button className="btn btn-ghost btn-sm" type="button" onClick={() => setIsOpen(open => !open)} aria-expanded={isShown}>
            {isShown ? t("Hide") : t("Show")}
          </button>
        </div>
        {isShown && <div style={{ marginTop: 6, fontSize: 12 }}>{names}</div>}
      </div>
    </div>
  );
}

interface Props {
  /** The payroll month, for example "April 2026". */
  monthLabel: string;
  isSearching: boolean;
  startsLaterCount: number;
  shownStartsLater: EligibleEmployee[];
  withoutCtcCount: number;
  shownWithoutCtc: EligibleEmployee[];
  accountDisabledCount: number;
  shownAccountDisabled: EligibleEmployee[];
}

const nameOf = (employee: EligibleEmployee) => `${employee.full_name} (${employee.employee_id})`;

export default function PayrollLeftOutNotices({
  monthLabel, isSearching, startsLaterCount, shownStartsLater, withoutCtcCount, shownWithoutCtc, accountDisabledCount, shownAccountDisabled,
}: Props) {
  const t = useT();
  return (
    <>
      {startsLaterCount > 0 && (
        <LeftOutNotice
          tone="note"
          message={t("{count} left out: no salary for {month}. Their salary starts later, so there is nothing to do.", { count: startsLaterCount, month: monthLabel })}
          isForcedOpen={isSearching && shownStartsLater.length > 0}
          names={shownStartsLater.length === 0 ? "—" : shownStartsLater.map(employee => (
            <div key={employee.id}>{nameOf(employee)} · {t("Salary starts {date}", { date: formatDate(employee.salary_starts_on) })}</div>
          ))}
        />
      )}
      {accountDisabledCount > 0 && (
        <LeftOutNotice
          tone="warning"
          message={t("{count} left out: their account is disabled. Enable it in the Employee Directory to pay them.", { count: accountDisabledCount })}
          isForcedOpen={isSearching && shownAccountDisabled.length > 0}
          names={shownAccountDisabled.map(nameOf).join(", ") || "—"}
        />
      )}
      {withoutCtcCount > 0 && (
        <LeftOutNotice
          tone="warning"
          message={t("{count} not included — no CTC configured. Set it in Payroll → Salary Setup to include them.", { count: withoutCtcCount })}
          isForcedOpen={isSearching && shownWithoutCtc.length > 0}
          names={shownWithoutCtc.map(nameOf).join(", ") || "—"}
        />
      )}
    </>
  );
}
