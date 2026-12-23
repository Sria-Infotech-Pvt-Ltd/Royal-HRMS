"use client";

import { useT } from "@/hooks/useI18n";
import { isoDateFromToday, MIN_BLOCK_NOTICE_DAYS } from "@/lib/requirementDates";
import type { RequirementMode, RequirementSetting } from "@/types/attendanceRequirements";

const MODES: { id: RequirementMode; label: string }[] = [
  { id: "off", label: "Off (not checked)" },
  { id: "warn", label: "Warn" },
  { id: "block", label: "Block" },
];

// Location consent is the employee's own choice, so it can never be made a condition of marking attendance.
const NEVER_BLOCKED = new Set(["smart_geo_ready"]);

interface RequirementRowProps {
  setting: RequirementSetting;
  /** The row as it stands on screen, with HR's unsaved changes. */
  value: Pick<RequirementSetting, "mode" | "blockFrom" | "deadline">;
  isBusy: boolean;
  onChange: (next: Pick<RequirementSetting, "mode" | "blockFrom" | "deadline">) => void;
  /** For a requirement HR created: change its wording / who it applies to, or archive it. */
  onEdit?: () => void;
  onArchive?: () => void;
}

export default function RequirementRow({ setting, value, isBusy, onChange, onEdit, onArchive }: RequirementRowProps) {
  const t = useT();
  const modeId = `req-mode-${setting.key}`;
  const dateId = `req-date-${setting.key}`;
  const isBlock = value.mode === "block";
  const isWarn = value.mode === "warn";
  const modes = NEVER_BLOCKED.has(setting.key) ? MODES.filter(mode => mode.id !== "block") : MODES;

  return (
    <div style={{ display: "grid", gap: 12, gridTemplateColumns: "minmax(180px, 1.4fr) 140px minmax(160px, 1fr)", alignItems: "end", padding: "12px 0", borderTop: "1px solid var(--outline-v)" }}>
      <div>
        <div style={{ fontWeight: 600, fontSize: 14 }}>
          {setting.label}{setting.isCustom && <span className="badge badge-neutral" style={{ marginLeft: 8 }}>{t("Custom")}</span>}
        </div>
        <div style={{ fontSize: 12, color: "var(--on-variant)" }}>{t("Applies to {applies}, missing {missing}", { applies: setting.appliesToCount, missing: setting.unmetCount })}</div>
        {setting.isCustom && onEdit && onArchive && (
          <div style={{ display: "flex", gap: 6, marginTop: 4 }}>
            <button type="button" className="btn btn-ghost btn-sm" disabled={isBusy} onClick={onEdit}><i className="ti ti-edit" aria-hidden="true" /> {t("Edit")}</button>
            <button type="button" className="btn btn-ghost btn-sm" disabled={isBusy} onClick={onArchive} style={{ color: "var(--error)" }}><i className="ti ti-archive" aria-hidden="true" /> {t("Archive")}</button>
          </div>
        )}
        {NEVER_BLOCKED.has(setting.key) && <div style={{ fontSize: 12, color: "var(--on-variant)" }}>{t("Location consent cannot be required to mark attendance")}</div>}
      </div>
      <div>
        <label className="field-label" htmlFor={modeId}>{t("When missing")}</label>
        <select id={modeId} className="field-input" value={value.mode} disabled={isBusy} onChange={event => onChange({ ...value, mode: event.target.value as RequirementMode })}>
          {modes.map(mode => <option key={mode.id} value={mode.id}>{t(mode.label)}</option>)}
        </select>
      </div>
      <div>
        {(isBlock || isWarn) && (
          <>
            <label className="field-label" htmlFor={dateId}>{isBlock ? t("Pause attendance from") : t("Finish by")}</label>
            <input
              id={dateId} className="field-input" type="date" disabled={isBusy} min={isBlock ? isoDateFromToday(MIN_BLOCK_NOTICE_DAYS) : undefined}
              value={(isBlock ? value.blockFrom : value.deadline) ?? ""}
              onChange={event => onChange(isBlock ? { ...value, blockFrom: event.target.value || null } : { ...value, deadline: event.target.value || null })}
            />
          </>
        )}
      </div>
    </div>
  );
}
