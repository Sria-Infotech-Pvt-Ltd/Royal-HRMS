"use client";

// One category of fields in the Excel export dialog and the column chooser: a heading that switches the whole category, then its fields as checkboxes.

import TriStateCheckbox from "@/components/TriStateCheckbox";
import { useT } from "@/hooks/useI18n";
import { checkState } from "@/lib/employeeExportSelection";
import type { FieldChoiceCategory } from "@/types/employeeExport";

interface Props {
  category: FieldChoiceCategory;
  selected: ReadonlySet<string>;
  isDisabled: boolean;
  onToggle: (keys: string[], isOn: boolean) => void;
}

export default function ExportFieldCategory({ category, selected, isDisabled, onToggle }: Props) {
  const t = useT();
  const openKeys = category.fields.filter(field => !field.is_locked).map(field => field.key);
  const state = checkState(selected, openKeys);
  const selectedCount = openKeys.filter(key => selected.has(key)).length;
  return (
    <section className="rvcard" aria-label={t(category.label)}>
      <div style={{ display: "flex", alignItems: "center", gap: 9, marginBottom: 10 }}>
        <TriStateCheckbox
          state={state} label={t(category.label)} isDisabled={isDisabled || openKeys.length === 0}
          onChange={() => onToggle(openKeys, state !== "all")}
        />
        <b style={{ fontSize: 13 }}>{t(category.label)}</b>
        <span style={{ marginLeft: "auto", fontSize: 11.5, color: "var(--muted)" }}>{selectedCount}/{category.fields.length}</span>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(200px, 1fr))", gap: "8px 14px" }}>
        {category.fields.map(field => (
          <label
            key={field.key} title={field.is_locked ? t("Permission required") : undefined}
            style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12.5, minWidth: 0, cursor: field.is_locked ? "not-allowed" : "pointer", color: field.is_locked ? "var(--faint)" : "var(--ink-2)" }}
          >
            <input
              type="checkbox" className="h-4 w-4 accent-[var(--primary)]" checked={selected.has(field.key)} disabled={isDisabled || field.is_locked}
              onChange={event => onToggle([field.key], event.target.checked)}
            />
            <span style={{ overflowWrap: "anywhere" }}>{t(field.label)}</span>
            {field.is_locked && <> <i className="ti ti-lock" role="img" aria-label={t("Permission required")} /></>}
          </label>
        ))}
      </div>
    </section>
  );
}
