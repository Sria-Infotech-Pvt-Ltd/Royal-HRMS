"use client";

// The pre-run report: what to look at before slips are made. Employee codes and counts only; payment details are only counted.

import { useT } from "@/hooks/useI18n";
import type { PreRunReport } from "@/types/payrollSetup";
import styles from "./setup.module.css";

interface PreRunReportViewProps { report: PreRunReport }

function CodeList({ title, count, codes, isBlocking }: { title: string; count: number; codes: string[]; isBlocking?: boolean }) {
  return (
    <div className={styles.reportItem}>
      <b>{title}</b> <span className={`chip ${count === 0 ? "ok" : isBlocking ? "crit" : "warn"}`}>{count}</span>
      {count > 0 && <div className={styles.muted}>{codes.join(", ")}</div>}
    </div>
  );
}

export default function PreRunReportView({ report }: PreRunReportViewProps) {
  const t = useT();
  return (
    <div className={styles.report}>
      <div className={styles.muted}>{t("Employees in this run")}: <b>{report.employees}</b></div>
      <CodeList title={t("No submitted salary assignment (no slip can be made)")} count={report.no_assignment.count} codes={report.no_assignment.employee_codes} isBlocking />
      <CodeList title={t("Attendance not marked on past days")} count={report.unmarked_attendance.count} codes={report.unmarked_attendance.items.map(row => `${row.employee_code} (${row.days})`)} />
      <CodeList title={t("Leave applications still pending")} count={report.pending_leave.count} codes={report.pending_leave.items.map(row => `${row.employee_code} (${row.count})`)} />
      <CodeList title={t("Joined during the period")} count={report.joiners.count} codes={report.joiners.employee_codes} />
      <CodeList title={t("Leaving during the period")} count={report.leavers.count} codes={report.leavers.employee_codes} />
      <div className={styles.reportItem}>
        <b>{t("Employees without bank details")}</b> <span className={`chip ${report.missing_payment_details.count === 0 ? "ok" : "warn"}`}>{report.missing_payment_details.count}</span>
      </div>
    </div>
  );
}
