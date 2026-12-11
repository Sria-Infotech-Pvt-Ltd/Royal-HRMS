"use client";

// The top of the editor: where the sheet is in its life (Draft → Submitted → Approved; "Sent back" replaces Submitted when the
// approver returned it), a ring of this week's hours against the target with the billable split, and the autosave state.

import { useT } from "@/hooks/useI18n";
import { formatHours } from "@/lib/timesheet";
import type { TimesheetStatus } from "@/types/timesheet";

export type SaveState = "idle" | "saving" | "saved" | "failed";

interface Props {
  status: TimesheetStatus;
  total: number;
  billable: number;
  target: number;
  saveState: SaveState;
  isReadOnly: boolean;
}

const STEPS: Array<{ key: "draft" | "submitted" | "approved"; label: string }> = [
  { key: "draft", label: "Fill in" }, { key: "submitted", label: "With approver" }, { key: "approved", label: "Approved" },
];

function stepIndex(status: TimesheetStatus): number {
  return status === "approved" ? 2 : status === "submitted" ? 1 : 0;
}

export default function TimesheetProgress({ status, total, billable, target, saveState, isReadOnly }: Props) {
  const t = useT();
  const current = stepIndex(status);
  const percent = target > 0 ? Math.min(100, Math.round((total / target) * 100)) : 0;
  return (
    <section className="ts-summary">
      <div className="ts-ring" style={{ ["--pct" as string]: percent, ["--ring" as string]: total >= target ? "var(--ok)" : "var(--brand)" }}
        role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent} aria-label={t("Hours against the weekly target")}>
        <div className="ts-ring-text"><b>{percent}%</b><span>{formatHours(total)} / {formatHours(target)}</span></div>
      </div>
      <div>
        <ol aria-label={t("Timesheet progress")} className="ts-steps">
          {STEPS.map((step, index) => {
            const isDone = index < current || (status === "approved" && index === 2);
            const isHere = index === current && !isDone;
            const label = status === "returned" && index === 0 ? "Sent back: fix and resubmit" : step.label;
            return (
              <li key={step.key} className="ts-step" aria-current={isHere ? "step" : undefined} data-state={isDone ? "done" : isHere ? "here" : "next"}>
                {isDone ? "✓ " : `${index + 1}. `}{t(label)}
              </li>
            );
          })}
          {!isReadOnly && saveState !== "idle" && (
            <li role="status" className="ts-save" data-failed={saveState === "failed"}>
              {saveState === "saving" ? t("Saving…") : saveState === "saved" ? t("Draft saved") : t("Could not autosave. Use Save draft.")}
            </li>
          )}
        </ol>
        <div className="ts-stats">
          <div className="ts-stat"><span>{t("Billable")}</span><b>{formatHours(billable)}</b></div>
          <div className="ts-stat"><span>{t("Non-billable")}</span><b>{formatHours(total - billable)}</b></div>
        </div>
      </div>
    </section>
  );
}
