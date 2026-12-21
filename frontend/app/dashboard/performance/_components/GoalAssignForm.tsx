"use client";

// Assign a KRA / KPI to the employee for this cycle, or edit one, while the self-review is still open. The weightage of
// all goals must total 100% before the employee can submit (the server checks it then).

import { useState } from "react";
import DateInput from "@/components/shared/DateInput";
import { useT } from "@/hooks/useI18n";
import { GOAL_STATUSES } from "@/lib/performanceHub";
import type { AppraisalGoal, GoalStatus } from "@/types/appraisal";

interface GoalValues {
  kra_name: string; title: string; description: string; target_metric: string; measurement_method: string;
  weight_percent: string; start_date: string; due_date: string; status: GoalStatus;
}

interface Props {
  goal: AppraisalGoal | null;
  isBusy: boolean;
  onCancel: () => void;
  onSave: (body: object) => void;
}

const fromGoal = (goal: AppraisalGoal | null): GoalValues => ({
  kra_name: goal?.kra_name ?? "", title: goal?.title ?? "", description: goal?.description ?? "", target_metric: goal?.target_metric ?? "",
  measurement_method: goal?.measurement_method ?? "", weight_percent: goal?.weight_percent === null || goal === null ? "" : String(goal.weight_percent),
  start_date: goal?.start_date ?? "", due_date: goal?.due_date ?? "", status: goal?.status ?? "not_started",
});

type TextKey = "kra_name" | "title" | "target_metric" | "measurement_method" | "weight_percent";

export default function GoalAssignForm({ goal, isBusy, onCancel, onSave }: Props) {
  const t = useT();
  const [values, setValues] = useState<GoalValues>(() => fromGoal(goal));
  const set = <Key extends keyof GoalValues>(key: Key, value: GoalValues[Key]) => setValues(previous => ({ ...previous, [key]: value }));
  const save = () => onSave({
    ...values,
    weight_percent: values.weight_percent === "" ? null : Number(values.weight_percent),
    start_date: values.start_date || null, due_date: values.due_date || null,
  });
  const inputs: { key: TextKey; label: string; max: number }[] = [
    { key: "kra_name", label: t("KRA (KEY RESULT AREA)"), max: 150 },
    { key: "title", label: t("KPI"), max: 200 },
    { key: "target_metric", label: t("TARGET"), max: 200 },
    { key: "measurement_method", label: t("MEASUREMENT METHOD"), max: 200 },
    { key: "weight_percent", label: t("WEIGHTAGE %"), max: 3 },
  ];

  return (
    <div className="appraisal-goal">
      <div className="ess-form">
        {inputs.map(input => (
          <div key={input.key} className="ess-field">
            <label htmlFor={`goal-${input.key}`}>{input.label}</label>
            <input id={`goal-${input.key}`} value={values[input.key]} maxLength={input.max} inputMode={input.key === "weight_percent" ? "numeric" : undefined}
              onChange={event => set(input.key, input.key === "weight_percent" ? event.target.value.replace(/\D/g, "") : event.target.value)} />
          </div>
        ))}
        <div className="ess-field">
          <label htmlFor="goal-status">{t("STATUS")}</label>
          <select id="goal-status" value={values.status} onChange={event => set("status", GOAL_STATUSES.find(item => item.value === event.target.value)?.value ?? "not_started")}>
            {GOAL_STATUSES.map(item => <option key={item.value} value={item.value}>{t(item.label)}</option>)}
          </select>
        </div>
        <div className="ess-field">
          <label htmlFor="goal-start">{t("START DATE")}</label>
          <DateInput id="goal-start" value={values.start_date} onChange={isoDate => set("start_date", isoDate)} />
        </div>
        <div className="ess-field">
          <label htmlFor="goal-due">{t("TARGET DATE")}</label>
          <DateInput id="goal-due" value={values.due_date} onChange={isoDate => set("due_date", isoDate)} />
        </div>
      </div>
      <div className="ess-field" style={{ marginTop: 10 }}>
        <label htmlFor="goal-description">{t("DESCRIPTION")}</label>
        <textarea id="goal-description" value={values.description} maxLength={2000} onChange={event => set("description", event.target.value)} />
      </div>
      <div className="appraisal-actions">
        <button type="button" className="btn btn-ghost" onClick={onCancel} disabled={isBusy}>{t("Cancel")}</button>
        <button type="button" className="btn btn-filled" onClick={save} disabled={isBusy || !values.title.trim()}>{isBusy ? t("Saving…") : goal ? t("Save goal") : t("Assign goal")}</button>
      </div>
    </div>
  );
}
