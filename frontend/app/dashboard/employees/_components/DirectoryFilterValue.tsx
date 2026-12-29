"use client";

// The value of one added filter: text, a number, a date, a from/to pair, or ticks in the field's dropdown values.

import { useState } from "react";
import DateInput from "@/components/shared/DateInput";
import { useT } from "@/hooks/useI18n";
import { needsValue } from "@/lib/employeeDirectory";
import type { DirectoryField, DirectoryFilter, DirectoryFilterValue } from "@/types/employeeDirectory";

const SEARCH_FROM = 9;       // a shorter list is quicker to read than to search
const MAX_TEXT = 200;

interface Props {
  field: DirectoryField;
  filter: DirectoryFilter;
  onChange: (value: DirectoryFilterValue) => void;
}

function ChoiceList({ field, value, onChange }: { field: DirectoryField; value: string[]; onChange: Props["onChange"] }) {
  const t = useT();
  const [query, setQuery] = useState("");
  const term = query.trim().toLowerCase();
  const shown = field.options.filter(option => option.label.toLowerCase().includes(term) || t(option.label).toLowerCase().includes(term));
  return (
    <fieldset className="dir-choices" aria-label={t("Value")}>
      {field.options.length >= SEARCH_FROM && (
        <input className="finput" type="search" value={query} placeholder={t("Search…")} aria-label={t("Search")} onChange={event => setQuery(event.target.value)} />
      )}
      <div>
        {shown.map(option => (
          <label key={option.value}>
            <input
              type="checkbox" className="h-4 w-4 accent-[var(--primary)]" checked={value.includes(option.value)}
              onChange={event => onChange(event.target.checked ? [...value, option.value] : value.filter(item => item !== option.value))}
            />
            <span>{t(option.label)}</span>
          </label>
        ))}
        {shown.length === 0 && <p className="hint">{field.options.length === 0 ? t("No data available") : t("No matches.")}</p>}
      </div>
    </fieldset>
  );
}

export default function DirectoryFilterValue({ field, filter, onChange }: Props) {
  const t = useT();
  if (!needsValue(filter.op)) return null;
  if (field.kind === "choice") return <ChoiceList field={field} value={Array.isArray(filter.value) ? filter.value : []} onChange={onChange} />;

  const input = (value: string, label: string, change: (value: string) => void) => (field.kind === "date"
    ? <DateInput className="finput" value={value} ariaLabel={label} onChange={change} />
    : (
      <input
        className="finput" type={field.kind === "number" ? "number" : "text"} step="any" maxLength={MAX_TEXT} value={value} aria-label={label}
        onChange={event => change(event.target.value)}
      />
    ));

  if (filter.op !== "between") return <div className="f"><label>{t("Value")}</label>{input(typeof filter.value === "string" ? filter.value : "", t("Value"), onChange)}</div>;
  const [from = "", to = ""] = Array.isArray(filter.value) ? filter.value : [];
  return (
    <div className="dir-between">
      <div className="f"><label>{t("From")}</label>{input(from, t("From"), value => onChange([value, to]))}</div>
      <div className="f"><label>{t("To")}</label>{input(to, t("To"), value => onChange([from, value]))}</div>
    </div>
  );
}
