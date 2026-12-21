"use client";

// The cycle-wide part of the self-review, below the per-goal cards: key achievements, strengths, development areas,
// support needed, next-cycle goal, comments for the reviewer, and the overall self-rating.

import { useT } from "@/hooks/useI18n";
import type { SelfReflection } from "@/hooks/useMyAppraisal";
import { ratingText } from "@/lib/performanceHub";
import { ratingOptions, type RatingScaleData } from "@/types/appraisal";

interface Props {
  value: SelfReflection;
  scale: RatingScaleData | null;
  disabled: boolean;
  onChange: (field: keyof SelfReflection, value: string) => void;
}

type TextField = Exclude<keyof SelfReflection, "self_rating">;

const FIELDS: { key: TextField; label: string; placeholder: string }[] = [
  { key: "key_achievements",  label: "Key achievements",            placeholder: "Results you delivered this cycle" },
  { key: "key_strengths",     label: "Key strengths",               placeholder: "Impact you are proud of" },
  { key: "development_areas", label: "Development areas",           placeholder: "What would you improve?" },
  { key: "support_needed",    label: "Support needed",              placeholder: "Coaching, tools or training needed" },
  { key: "next_cycle_goal",   label: "Next-cycle development goal", placeholder: "One measurable development goal" },
  { key: "employee_comments", label: "Comments for your reviewer",  placeholder: "Anything else your reviewer should know" },
];

export default function AppraisalReflectionFields({ value, scale, disabled, onChange }: Props) {
  const t = useT();
  return (
    <div className="form-row cols-2 mb-16">
      {FIELDS.map(field => (
        <div key={field.key} className="field-group">
          <label className="field-label">{t(field.label)}</label>
          <textarea className="field-input" rows={2} disabled={disabled} maxLength={4000} placeholder={t(field.placeholder)} value={value[field.key]} onChange={event => onChange(field.key, event.target.value)} />
        </div>
      ))}
      <div className="field-group">
        <label className="field-label">{t("Overall self-rating")}</label>
        <select className="field-input field-select" disabled={disabled} value={value.self_rating} onChange={event => onChange("self_rating", event.target.value)}>
          <option value="">{t("Choose rating")}</option>
          {ratingOptions(scale).map(option => <option key={option.value} value={option.value}>{ratingText(option.value, scale)}</option>)}
        </select>
      </div>
    </div>
  );
}
