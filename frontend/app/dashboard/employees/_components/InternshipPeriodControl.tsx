"use client";

// For an intern with no internship period yet: HR types how many months it runs. The end date, the warnings and the offer letter
// follow from it. Renders nothing for anyone else.

import { usePromptDialog } from "@/components/DialogProvider";
import { useToast } from "@/components/ToastProvider";
import { useT } from "@/hooks/useI18n";
import { useInternship } from "@/hooks/useInternship";
import type { Employee } from "../_data";

interface Props {
  employee: Employee;
  onChanged?: () => void;
}

const MAX_MONTHS = 24;

export default function InternshipPeriodControl({ employee, onChanged }: Props) {
  const t = useT();
  const ask = usePromptDialog();
  const { showToast } = useToast();
  const { canDecide, isBusy, setPeriod } = useInternship(onChanged);

  if (!canDecide || employee.employeeType !== "Intern" || employee.hasInternshipPeriod) return null;

  async function onSetPeriod() {
    const answer = await ask({
      title: t("Set internship period"),
      inputLabel: t("Internship length in months (1 to {max})", { max: MAX_MONTHS }),
      confirmLabel: t("Save"),
    });
    if (answer === null) return;
    const months = Number.parseInt(answer, 10);
    if (!Number.isInteger(months) || months < 1 || months > MAX_MONTHS) {
      showToast(t("Enter a whole number of months between 1 and {max}.", { max: MAX_MONTHS }), "error");
      return;
    }
    const outcome = await setPeriod(employee.code, months);
    showToast(outcome.message, outcome.isOk ? "success" : "error");
  }

  return (
    <div style={{ padding: "10px 16px", display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
      <span style={{ fontSize: 12.5 }}>{t("No internship period is set for this intern yet.")}</span>
      <button className="btn btn-primary btn-sm" disabled={isBusy} onClick={onSetPeriod}>{t("Set internship period")}</button>
    </div>
  );
}
