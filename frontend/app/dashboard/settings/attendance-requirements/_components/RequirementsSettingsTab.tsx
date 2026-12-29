"use client";

// The rules: one row per requirement (Off / Warn / Block with its date) and one Save. Switching anything to Block asks first,
// saying how many people are missing it today, because it stops them marking attendance (and so affects pay).
import { useState } from "react";
import ConfirmModal from "@/components/ConfirmModal";
import { useCustomRequirements } from "@/hooks/useCustomRequirements";
import { useT } from "@/hooks/useI18n";
import type { useRequirementsSettings } from "@/hooks/useRequirementsSettings";
import { formatDate } from "@/lib/formatDate";
import { isoDateFromToday, MIN_BLOCK_NOTICE_DAYS } from "@/lib/requirementDates";
import type { RequirementSetting, RequirementSettingInput } from "@/types/attendanceRequirements";
import CustomRequirementModal from "./CustomRequirementModal";
import RequirementRow from "./RequirementRow";

type Draft = Pick<RequirementSetting, "mode" | "blockFrom" | "deadline">;
interface RequirementsSettingsTabProps { settings: ReturnType<typeof useRequirementsSettings> }

const sameDraft = (a: Draft, b: Draft) => a.mode === b.mode && a.blockFrom === b.blockFrom && a.deadline === b.deadline;

export default function RequirementsSettingsTab({ settings }: RequirementsSettingsTabProps) {
  const t = useT();
  const [edits, setEdits] = useState<Record<string, Draft>>({});
  const [isConfirming, setIsConfirming] = useState(false);
  // null = closed; "new" = creating; a setting = editing that custom requirement.
  const [editing, setEditing] = useState<RequirementSetting | "new" | null>(null);
  const [archiving, setArchiving] = useState<RequirementSetting | null>(null);
  const { items, isSaving } = settings;
  const custom = useCustomRequirements(settings.refetch, editing !== null);

  const current = (item: RequirementSetting): Draft => edits[item.key] ?? item;
  const changed = items.filter(item => !sameDraft(current(item), item));
  // Rows that start (or move) a block: these are the ones that stop people marking attendance.
  const newBlocks = changed.filter(item => current(item).mode === "block");
  // A Block needs a start date at least 3 days ahead (the server enforces the same, and says so if it refuses).
  const earliestBlock = isoDateFromToday(MIN_BLOCK_NOTICE_DAYS);
  const hasBlockWithoutDate = items.some(item => current(item).mode === "block" && (current(item).blockFrom ?? "") < earliestBlock);

  async function save() {
    const payload: RequirementSettingInput[] = items.map(item => {
      const draft = current(item);
      return { key: item.key, mode: draft.mode, blockFrom: draft.mode === "block" ? draft.blockFrom : null, deadline: draft.mode === "warn" ? draft.deadline : null };
    });
    const isSaved = await settings.save(payload);
    if (isSaved) { setEdits({}); setIsConfirming(false); }
  }

  if (settings.loading && items.length === 0) return <p style={{ fontSize: 13 }}>{t("Loading…")}</p>;
  if (settings.error) return <p role="alert" style={{ fontSize: 13, color: "var(--error)" }}>{t("Could not load the requirements.")}</p>;

  return (
    <div className="card">
      <div className="card-body">
        {settings.canEdit && (
          <div style={{ display: "flex", justifyContent: "flex-end", marginBottom: 6 }}>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditing("new")}><i className="ti ti-plus" aria-hidden="true" /> {t("Add requirement")}</button>
          </div>
        )}
        <p style={{ margin: "0 0 8px", fontSize: 12.5, color: "var(--on-variant)" }}>
          <i className="ti ti-info-circle" aria-hidden="true" /> {t("Off: not checked. Warn: employees see a reminder and can still mark attendance. Block: clock-in is paused until they finish.")}
        </p>
        {items.map(item => (
          <RequirementRow key={item.key} setting={item} value={current(item)} isBusy={isSaving || !settings.canEdit} onChange={next => setEdits(all => ({ ...all, [item.key]: next }))} onEdit={() => setEditing(item)} onArchive={() => setArchiving(item)} />
        ))}
        {settings.notGated.length > 0 && (
          <p style={{ margin: "8px 0 0", fontSize: 12.5, color: "var(--on-variant)" }}>
            <i className="ti ti-info-circle" aria-hidden="true" /> {t("Not blocked by these rules: {items}", { items: settings.notGated.join(", ") })}
          </p>
        )}
        {hasBlockWithoutDate && <p role="alert" style={{ fontSize: 12.5, color: "var(--error)" }}>{t("Choose a date at least 3 days from today for every requirement set to Block.")}</p>}
        <div style={{ display: "flex", justifyContent: "flex-end", marginTop: 14 }}>
          <button
            className="btn btn-filled" disabled={!settings.canEdit || changed.length === 0 || hasBlockWithoutDate || isSaving}
            onClick={() => (newBlocks.length > 0 ? setIsConfirming(true) : void save())}
          >
            {isSaving ? t("Saving…") : t("Save changes")}
          </button>
        </div>
      </div>
      {editing !== null && (
        <CustomRequirementModal
          existing={editing === "new" ? null : editing} options={custom.options} optionsList={custom.optionsList} isSaving={custom.isSaving} onClose={() => setEditing(null)}
          onSave={async input => {
            const isSaved = editing === "new" || !editing.id ? await custom.create(input) : await custom.update(editing.id, input);
            if (isSaved) setEditing(null);
          }}
        />
      )}
      {archiving && (
        <ConfirmModal
          title={t("Archive this requirement?")} danger saving={custom.isSaving}
          body={t("Employees will no longer see it and it stops applying. Its history is kept.")}
          confirmLabel={t("Archive")}
          onConfirm={async () => { if (archiving.id && await custom.archive(archiving.id)) setArchiving(null); }} onCancel={() => setArchiving(null)}
        />
      )}
      {isConfirming && (
        <ConfirmModal
          title={t("Pause attendance for people who are missing these?")} danger saving={isSaving}
          body={`${newBlocks.map(item => t("{count} people are currently missing {label}. From {date} they cannot clock in online (web, mobile or voice).", { count: item.unmetCount, label: item.label, date: formatDate(current(item).blockFrom) })).join(" ")} ${t("Clock-out is always allowed. Blocked attempts are recorded so HR can add the time through an attendance correction.")}`}
          confirmLabel={t("Save and pause attendance")} onConfirm={() => void save()} onCancel={() => setIsConfirming(false)}
        />
      )}
    </div>
  );
}
