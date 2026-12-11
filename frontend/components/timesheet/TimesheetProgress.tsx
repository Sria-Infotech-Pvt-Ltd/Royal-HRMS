"use client";

// The top of the editor: where the sheet is in its life (Draft → Submitted → Approved; "Sent back" replaces Submitted when the
// approver returned it), a progress bar of this week's hours against the target, and the autosave state.

import { useT } from "@/hooks/useI18n";
import { formatHours } from "@/lib/timesheet";
import type { TimesheetStatus } from "@/types/timesheet";

export type SaveState = "idle" | "saving" | "saved" | "failed";

interface Props {
  status: TimesheetStatus;
  total: number;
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

export default function TimesheetProgress({ status, total, target, saveState, isReadOnly }: Props) {
  const t = useT();
  const current = stepIndex(status);
  const percent = target > 0 ? Math.min(100, Math.round((total / target) * 100)) : 0;
  return (
    <div style={{ margin: "12px 0" }}>
      <ol aria-label={t("Timesheet progress")} style={{ display: "flex", gap: 8, listStyle: "none", padding: 0, margin: 0, flexWrap: "wrap" }}>
        {STEPS.map((step, index) => {
          const isDone = index < current || (status === "approved" && index === 2);
          const isHere = index === current && !isDone;
          const label = status === "returned" && index === 0 ? "Sent back: fix and resubmit" : step.label;
          return (
            <li key={step.key} aria-current={isHere ? "step" : undefined} data-state={isDone ? "done" : isHere ? "here" : "next"}
              style={{ fontSize: 12, fontWeight: isHere ? 700 : 500, padding: "4px 10px", borderRadius: 999, border: "1px solid var(--line)",
                background: isDone ? "var(--ok-soft, transparent)" : isHere ? "var(--accent-soft, transparent)" : "transparent",
                color: isHere || isDone ? "var(--ink)" : "var(--muted)" }}>
              {isDone ? "✓ " : `${index + 1}. `}{t(label)}
            </li>
          );
        })}
        {!isReadOnly && saveState !== "idle" && (
          <li role="status" style={{ marginLeft: "auto", fontSize: 11.5, listStyle: "none", color: saveState === "failed" ? "var(--crit)" : "var(--muted)" }}>
            {saveState === "saving" ? t("Saving…") : saveState === "saved" ? t("Draft saved") : t("Could not autosave. Use Save draft.")}
          </li>
        )}
      </ol>
      <div style={{ marginTop: 10 }}>
        <div role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent} aria-label={t("Hours against the weekly target")}
          style={{ height: 8, borderRadius: 999, background: "var(--line-soft)", overflow: "hidden" }}>
          <div style={{ width: `${percent}%`, height: "100%", background: total >= target ? "var(--ok)" : "var(--accent, var(--ink))" }} />
        </div>
        <div style={{ fontSize: 12, color: "var(--muted)", marginTop: 4 }}>
          {t("{hours} of {target} target hours", { hours: formatHours(total), target: formatHours(target) })}
        </div>
      </div>
    </div>
  );
}
