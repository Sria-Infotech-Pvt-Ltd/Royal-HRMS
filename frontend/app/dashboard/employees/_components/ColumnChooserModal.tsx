"use client";

// Employee Directory > Columns: tick the Employee Master fields to show and put them in order. Only fields this person may see
// are offered; the server refuses any other.

import { useMemo, useState } from "react";
import RefModal from "@/components/employees/RefModal";
import type { DirectoryLayoutState } from "@/hooks/useDirectoryLayout";
import { useT } from "@/hooks/useI18n";
import { STANDARD_COLUMNS, withColumns } from "@/lib/employeeDirectory";
import { matchingCategories } from "@/lib/employeeExportSelection";
import ChosenColumnList from "./ChosenColumnList";
import ExportFieldCategory from "./ExportFieldCategory";

interface Props {
  layout: DirectoryLayoutState;
  onClose: () => void;
}

export default function ColumnChooserModal({ layout, onClose }: Props) {
  const t = useT();
  const { catalogue, fields, isCatalogueLoading, catalogueError, refetchCatalogue } = layout;
  const [columns, setColumns] = useState(layout.columns);
  const [query, setQuery] = useState("");
  const choices = useMemo(() => (catalogue?.categories ?? [])
    .map(category => ({ ...category, fields: category.fields.filter(field => !catalogue?.pinned.includes(field.key)) }))
    .filter(category => category.fields.length > 0), [catalogue]);
  const choiceCount = choices.reduce((sum, category) => sum + category.fields.length, 0);
  const shown = matchingCategories(choices, query, t);
  const selected = useMemo(() => new Set(columns), [columns]);
  const limit = catalogue?.max_columns ?? columns.length;
  const isTooMany = columns.length > limit;

  return (
    <RefModal
      title={t("Choose")} accent={t("columns")} maxWidth={900} onClose={onClose}
      note={isTooMany
        ? <span role="alert" style={{ color: "var(--crit)" }}>{t("Choose up to {count} columns.", { count: limit })}</span>
        : <span aria-live="polite">{t("{count} of {total} fields selected", { count: columns.length, total: choiceCount })}</span>}
      actions={
        <>
          <button className="rvbtn" type="button" onClick={() => setColumns(catalogue?.default_columns ?? STANDARD_COLUMNS)}>{t("Reset to default")}</button>
          <button className="rvbtn ghost" type="button" onClick={onClose}>{t("Cancel")}</button>
          <button className="rvbtn pri" type="button" disabled={isTooMany} onClick={() => { layout.setColumns(columns); onClose(); }}>{t("Apply")}</button>
        </>
      }
    >
      {isCatalogueLoading && !catalogue && <p className="hint" role="status"><i className="ti ti-loader-2 animate-spin" aria-hidden="true" /> {t("Loading…")}</p>}
      {catalogueError && !catalogue && (
        <div className="alert alert-error" role="alert">
          <i className="ti ti-alert-circle" /> {catalogueError} <button className="rvbtn" type="button" onClick={refetchCatalogue}>{t("Try again")}</button>
        </div>
      )}
      <div className="dir-chooser">
        <div className="dir-chooser-fields">
          <input className="finput" type="search" value={query} placeholder={t("Search fields")} aria-label={t("Search fields")} onChange={event => setQuery(event.target.value)} />
          {shown.map(category => (
            <ExportFieldCategory
              key={category.key} category={category} selected={selected} isDisabled={false}
              onToggle={(keys, isShown) => setColumns(current => withColumns(current, keys, isShown))}
            />
          ))}
          {catalogue && shown.length === 0 && <p className="hint" role="status">{t("No fields match your search.")}</p>}
        </div>
        <ChosenColumnList columns={columns} fields={fields} onChange={setColumns} />
      </div>
    </RefModal>
  );
}
