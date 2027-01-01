"use client";

import { Fragment } from "react";
import { useT } from "@/hooks/useI18n";
import { FOUND_FIELD_LABELS, isDateField } from "@/lib/documentReading";
import { formatDate } from "@/lib/formatDate";
import type { FoundField } from "@/types/documentReading";
import "./documentReading.css";

interface Props {
  fields: FoundField[];
  selected: string[];
  onChange: (selected: string[]) => void;
}

/** What was found in the document, next to what is on record. Each detail is ticked on its own. */
export default function FoundDetails({ fields, selected, onChange }: Props) {
  const t = useT();
  if (fields.length === 0) {
    return <div className="note warn" role="status" style={{ marginTop: 12 }}>{t("No details could be recognised in this document. Try a sharper photo with the whole card in it, or type the details.")}</div>;
  }
  const shown = (entry: FoundField, value: string) => (value && isDateField(entry.field) ? formatDate(value) : value);
  const toggle = (field: string) => onChange(selected.includes(field) ? selected.filter(name => name !== field) : [...selected, field]);
  return (
    <div style={{ marginTop: 16 }}>
      <div className="docread-found">
        <span className="head" /><span className="head">{t("Detail")}</span><span className="head">{t("In the document")}</span><span className="head">{t("On record now")}</span>
        {fields.map(entry => {
          const label = t(FOUND_FIELD_LABELS[entry.field] ?? entry.field.replaceAll("_", " "));
          return (
            <Fragment key={entry.field}>
              <input type="checkbox" checked={selected.includes(entry.field)} onChange={() => toggle(entry.field)} aria-label={label} />
              <span>{label}</span>
              <b className="value">{shown(entry, entry.value)}</b>
              <span className="value" style={{ color: "var(--on-variant)" }}>{entry.is_same ? t("The same") : shown(entry, entry.current) || t("Empty")}</span>
            </Fragment>
          );
        })}
      </div>
      <p className="hint" style={{ marginTop: 10 }}>{t("Please check the details against the document. Identity and bank details filled in this way are locked afterwards; correcting one needs a reason.")}</p>
    </div>
  );
}
