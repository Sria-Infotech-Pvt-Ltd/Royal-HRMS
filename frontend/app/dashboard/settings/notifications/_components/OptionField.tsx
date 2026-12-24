"use client";

import { useId, useState } from "react";
import { useT } from "@/hooks/useI18n";
import type { NotificationOption } from "@/types/notificationCatalog";

interface Props {
  option: NotificationOption;
  isQuiet: boolean;
  isSaving: boolean;
  onSave: (value: number | string) => void;
}

export default function OptionField({ option, isQuiet, isSaving, onSave }: Props) {
  const t = useT();
  const id = useId();
  const [draft, setDraft] = useState(String(option.value));
  const isNumber = option.kind === "int";
  const parsed = Number(draft);
  const isValid = isNumber
    ? draft.trim() !== "" && Number.isInteger(parsed) && (option.min === null || parsed >= option.min) && (option.max === null || parsed <= option.max)
    : draft.trim() !== "";
  const isEdited = draft !== String(option.value);
  const isOffDefault = option.default !== null && String(option.value) !== String(option.default);
  const isDisabled = !option.canEdit || isSaving;
  const nudge = (by: number) => setDraft(String(Math.min(option.max ?? Infinity, Math.max(option.min ?? -Infinity, (Number.isFinite(parsed) ? parsed : 0) + by))));

  return (
    <div className={`nt-field${isQuiet ? " is-quiet" : ""}`}>
      <label className="nt-label" htmlFor={id}>
        {isEdited && <span className="nt-dot" title={t("Edited")} aria-label={t("Edited")} />}
        {t(option.label)}
      </label>
      <div className="nt-stepper">
        {isNumber && <button type="button" className="nt-step" aria-label={t("Decrease")} disabled={isDisabled} onClick={() => nudge(-1)}><i className="ti ti-minus" /></button>}
        <div className="nt-input-wrap">
          <input
            id={id} className={`nt-input${isEdited && !isValid ? " is-bad" : ""}`} type={isNumber ? "number" : "text"} inputMode={isNumber ? "numeric" : undefined}
            min={option.min ?? undefined} max={option.max ?? undefined} value={draft} disabled={isDisabled} onChange={event => setDraft(event.target.value)}
            aria-describedby={`${id}-help`} aria-invalid={isEdited && !isValid}
          />
          {option.unit && <span className="nt-unit">{t(option.unit)}</span>}
        </div>
        {isNumber && <button type="button" className="nt-step" aria-label={t("Increase")} disabled={isDisabled} onClick={() => nudge(1)}><i className="ti ti-plus" /></button>}
      </div>
      <div id={`${id}-help`} className="nt-help">
        {isNumber && option.min !== null && option.max !== null
          ? t("Allowed {min} to {max}. Default {default}.", { min: option.min, max: option.max, default: String(option.default ?? "") })
          : t("Default {default}.", { default: String(option.default ?? "") })}
      </div>
      {isEdited && !isValid && isNumber && <div className="nt-error" role="alert">{t("Enter a whole number from {min} to {max}.", { min: option.min ?? 0, max: option.max ?? 0 })}</div>}
      {option.canEdit && (isEdited || isOffDefault) && (
        <div className="nt-actions">
          {isEdited && <button type="button" className="btn btn-filled btn-sm" disabled={!isValid || isSaving} onClick={() => onSave(isNumber ? parsed : draft.trim())}>{t("Save")}</button>}
          {isOffDefault && option.default !== null && <button type="button" className="btn btn-ghost btn-sm" disabled={isSaving} onClick={() => onSave(option.default as number | string)}>{t("Reset to default")}</button>}
        </div>
      )}
    </div>
  );
}
