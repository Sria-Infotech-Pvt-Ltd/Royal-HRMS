"use client";

// "+ Add filter" (and a click on a filter chip): any field this person may use, an operator that suits it, and a value.

import { useId, useMemo, useState } from "react";
import SearchableSelect from "@/components/SearchableSelect";
import RefModal from "@/components/employees/RefModal";
import type { DirectoryLayoutState } from "@/hooks/useDirectoryLayout";
import { useT } from "@/hooks/useI18n";
import { blankValue, filterProblem, OPERATOR_LABEL, withOperator } from "@/lib/employeeDirectory";
import type { DirectoryFilter } from "@/types/employeeDirectory";
import DirectoryFilterValue from "./DirectoryFilterValue";

interface Props {
  layout: DirectoryLayoutState;
  /** The place of the filter being changed; null adds a new one. */
  index: number | null;
  onClose: () => void;
}

export default function DirectoryFilterModal({ layout, index, onClose }: Props) {
  const t = useT();
  const formId = useId();
  const { catalogue, fields, catalogueError, refetchCatalogue } = layout;
  const [filter, setFilter] = useState<DirectoryFilter | null>(index === null ? null : layout.filters[index] ?? null);
  const field = filter ? fields.get(filter.field) : undefined;
  const problem = filter ? filterProblem(filter) : "missing";
  const options = useMemo(() => (catalogue?.categories ?? []).flatMap(category => category.fields
    .filter(item => item.operators.length > 0)
    .map(item => ({ value: item.key, label: `${t(item.label)} · ${t(category.label)}` }))), [catalogue, t]);

  function chooseField(key: string) {
    const operator = fields.get(key)?.operators[0];
    if (operator && key !== filter?.field) setFilter({ field: key, op: operator, value: blankValue(operator) });
  }

  function save() {
    if (!filter || problem) return;
    layout.saveFilter({ ...filter, value: typeof filter.value === "string" ? filter.value.trim() : filter.value }, index);
    onClose();
  }

  return (
    <RefModal
      title={index === null ? t("Add") : t("Change")} accent={t("filter")} maxWidth={480} onClose={onClose}
      note={problem === "reversed" && <span role="alert" style={{ color: "var(--crit)" }}>{t("The first value must not be after the second.")}</span>}
      actions={
        <>
          <button className="rvbtn ghost" type="button" onClick={onClose}>{t("Cancel")}</button>
          <button className="rvbtn pri" type="submit" form={formId} disabled={problem !== null}>{t("Apply")}</button>
        </>
      }
    >
      {catalogueError && !catalogue && (
        <div className="alert alert-error" role="alert">
          <i className="ti ti-alert-circle" /> {catalogueError} <button className="rvbtn" type="button" onClick={refetchCatalogue}>{t("Try again")}</button>
        </div>
      )}
      <form id={formId} className="dir-filter" onSubmit={event => { event.preventDefault(); save(); }}>
        <div className="f">
          <label>{t("Field")}</label>
          <SearchableSelect value={filter?.field ?? ""} options={options} onChange={chooseField} searchPlaceholder={t("Search fields")} disabled={!catalogue} />
        </div>
        {filter && field && (
          <>
            <div className="f">
              <label htmlFor={`${formId}-op`}>{t("Condition")}</label>
              <select id={`${formId}-op`} className="finput" value={filter.op} onChange={event => {
                const operator = field.operators.find(item => item === event.target.value);
                if (operator) setFilter(withOperator(filter, operator));
              }}>
                {field.operators.map(operator => <option key={operator} value={operator}>{t(OPERATOR_LABEL[operator])}</option>)}
              </select>
            </div>
            <DirectoryFilterValue key={field.key} field={field} filter={filter} onChange={value => setFilter({ ...filter, value })} />
            {field.kind === "presence" && <p className="hint">{t("This value is stored encrypted, so it can only be checked for being filled in.")}</p>}
          </>
        )}
      </form>
    </RefModal>
  );
}
