"use client";

// The added filters as chips: a click changes one, its x removes it. An employee must match all of them.

import { useT } from "@/hooks/useI18n";
import { columnLabel, filterValueText, OPERATOR_LABEL, type FieldsByKey } from "@/lib/employeeDirectory";
import type { DirectoryFilter } from "@/types/employeeDirectory";

interface Props {
  filters: DirectoryFilter[];
  fields: FieldsByKey;
  onEdit: (index: number) => void;
  onRemove: (index: number) => void;
  onClearAll: () => void;
}

export default function DirectoryFilterChips({ filters, fields, onEdit, onRemove, onClearAll }: Props) {
  const t = useT();
  if (filters.length === 0) return null;
  return (
    <div className="dir-chips" role="group" aria-label={t("Filters")}>
      {filters.map((filter, index) => {
        const name = t(columnLabel(filter.field, fields));
        return (
          <span key={`${index}-${filter.field}`} className="chip brand">
            <button type="button" title={t("Edit")} onClick={() => onEdit(index)}>
              <b>{name}</b> {t(OPERATOR_LABEL[filter.op])} {filterValueText(filter, fields.get(filter.field), t)}
            </button>
            <button type="button" aria-label={t("Remove {name}", { name })} onClick={() => onRemove(index)}><i className="ti ti-x" aria-hidden="true" /></button>
          </span>
        );
      })}
      <button className="rvbtn ghost" type="button" onClick={onClearAll}>{t("Clear all")}</button>
    </div>
  );
}
