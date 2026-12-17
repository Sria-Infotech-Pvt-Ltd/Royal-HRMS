"use client";

// Warns HR about interns whose internship is overdue or ending soon, and lets HR decide for each one. Nothing here happens by itself:
// the list is only a warning, and each button asks first because it emails the intern's letters. Renders nothing for people without
// the Confirmation permission, or when no intern needs a decision.

import { useConfirm } from "@/components/DialogProvider";
import { useToast } from "@/components/ToastProvider";
import { useT } from "@/hooks/useI18n";
import { useInternship } from "@/hooks/useInternship";
import { formatDate } from "@/lib/formatDate";
import type { InternAttentionRow, InternshipOutcome } from "@/types/internship";

interface Props {
  onChanged?: () => void;
}

export default function InternshipBanner({ onChanged }: Props) {
  const t = useT();
  const confirm = useConfirm();
  const { showToast } = useToast();
  const { canDecide, rows, isBusy, convert, end } = useInternship(onChanged);

  if (!canDecide || rows.length === 0) return null;

  async function decide(row: InternAttentionRow, isConversion: boolean) {
    const isConfirmed = await confirm({
      title: isConversion ? t("Convert to employee") : t("End internship"),
      body: isConversion
        ? t("Convert this intern to an employee? Their offer letter and internship completion letter will be emailed to them.")
        : t("End this internship? A completion letter and a termination letter will be emailed to them."),
      confirmLabel: isConversion ? t("Convert to employee") : t("End internship"),
      danger: !isConversion,
    });
    if (!isConfirmed) return;
    const outcome: InternshipOutcome = isConversion ? await convert(row.employee_id) : await end(row.employee_id);
    showToast(outcome.message, outcome.isOk ? "success" : "error");
  }

  return (
    <div className="card" style={{ padding: "16px 22px", border: "1px solid var(--line)", borderRadius: "var(--r-card)" }}>
      <div style={{ fontWeight: 700, fontSize: 14, color: "var(--on-bg)" }}>{t("Internships needing a decision")}</div>
      <div style={{ fontSize: 12.5, color: "var(--on-variant)", marginTop: 2 }}>{t("Nothing happens automatically. Decide for each intern.")}</div>
      <ul style={{ listStyle: "none", margin: "12px 0 0", padding: 0, display: "grid", gap: 10 }}>
        {rows.map(row => (
          <li key={row.id} style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
            <div style={{ minWidth: 0 }}>
              <span style={{ fontWeight: 600 }}>{row.full_name}</span>
              <span style={{ color: "var(--on-variant)", fontSize: 12.5 }}>
                {` · ${row.employee_id} · `}{t("Ends {date}", { date: formatDate(row.end_date) })}{" · "}
                <strong>{row.status === "overdue" ? t("Overdue") : t("Ending soon")}</strong>
              </span>
            </div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <button className="btn btn-primary btn-sm" disabled={isBusy} onClick={() => decide(row, true)}>{t("Convert to employee")}</button>
              <button className="btn btn-ghost btn-sm" disabled={isBusy} onClick={() => decide(row, false)}>{t("End internship")}</button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
