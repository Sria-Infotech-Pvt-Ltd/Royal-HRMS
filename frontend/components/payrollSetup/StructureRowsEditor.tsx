"use client";

// The rows of a salary structure, in the order they are calculated: earnings, then deductions. Each row is a component
// with an optional formula / condition / amount that overrides the component's own for this structure only. A row's
// formula may use only components above it; moving a row checks that again.

import { useT } from "@/hooks/useI18n";
import { knownBefore, moveRow, orderRows, renumber } from "@/lib/payrollSetup";
import type { SalaryComponent, StructureRow } from "@/types/payrollSetup";
import FormulaField from "./FormulaField";
import styles from "./setup.module.css";

interface StructureRowsEditorProps {
  rows: StructureRow[];
  components: SalaryComponent[];
  isLocked: boolean;
  onChange: (rows: StructureRow[]) => void;
}

export default function StructureRowsEditor({ rows, components, isLocked, onChange }: StructureRowsEditorProps) {
  const t = useT();
  const byCode = new Map(components.map(component => [component.abbreviation, component]));
  const typeOf = (abbreviation: string) => byCode.get(abbreviation)?.type;
  const used = new Set(rows.map(row => row.abbreviation));
  const update = (index: number, patch: Partial<StructureRow>) => onChange(rows.map((row, at) => (at === index ? { ...row, ...patch } : row)));
  const remove = (index: number) => onChange(renumber(rows.filter((_, at) => at !== index), typeOf));
  const firstDeduction = rows.findIndex(row => ["deduction", "statutory"].includes(typeOf(row.abbreviation) ?? ""));

  return (
    <div>
      <div className={`${styles.rowEditor} ${styles.rowHead}`}>
        <span /><span>{t("Component")}</span><span>{t("Formula for this structure")}</span><span>{t("Condition")}</span><span>{t("Fixed amount")}</span><span />
      </div>
      {rows.length === 0 && <div className={styles.empty}>{t("No components yet. Add the first one below.")}</div>}
      {rows.map((row, index) => {
        const component = byCode.get(row.abbreviation);
        const known = knownBefore(rows, index);
        return (
          <div key={`${row.abbreviation}-${index}`}>
            {(index === 0 || index === firstDeduction) && (
              <div className={styles.groupLabel}>{index === firstDeduction ? t("DEDUCTIONS") : t("EARNINGS")}</div>
            )}
            <div className={styles.rowEditor}>
              <span className={styles.move}>
                <button type="button" aria-label={t("Move up")} disabled={isLocked} onClick={() => onChange(moveRow(rows, index, -1, typeOf))}>▲</button>
                <button type="button" aria-label={t("Move down")} disabled={isLocked} onClick={() => onChange(moveRow(rows, index, 1, typeOf))}>▼</button>
              </span>
              <span>
                <b className={styles.mono}>{row.abbreviation}</b>
                <span className={styles.muted} style={{ display: "block" }}>{component?.name ?? t("Unknown component")}</span>
              </span>
              <FormulaField id={`row-formula-${index}`} label={t("Formula for {name}", { name: row.abbreviation })} hideLabel value={row.formula} known={known} disabled={isLocked}
                placeholder={component?.formula || t("Use the component's own")} onChange={formula => update(index, { formula })} />
              <FormulaField id={`row-condition-${index}`} label={t("Condition for {name}", { name: row.abbreviation })} hideLabel value={row.condition} known={known} disabled={isLocked}
                placeholder={component?.condition || t("Always")} onChange={condition => update(index, { condition })} />
              <input className="finput" inputMode="decimal" value={row.amount ?? ""} disabled={isLocked} aria-label={t("Fixed amount")}
                placeholder={component?.default_amount ?? ""} onChange={event => update(index, { amount: event.target.value || null })} />
              {!isLocked && <button type="button" className="btn btn-ghost btn-sm" onClick={() => remove(index)} aria-label={t("Remove {name}", { name: row.abbreviation })}><i className="ti ti-trash" /></button>}
            </div>
          </div>
        );
      })}
      {!isLocked && (
        <div style={{ marginTop: 12, maxWidth: 360 }}>
          <select className="finput" value="" aria-label={t("Add a component")}
            onChange={event => {
              const code = event.target.value;
              if (code) onChange(renumber(orderRows([...rows, { abbreviation: code, formula: "", condition: "", amount: null, sequence: 999 }], typeOf), typeOf));
            }}>
            <option value="">{t("+ Add a component…")}</option>
            {components.filter(component => component.is_active && !used.has(component.abbreviation)).map(component => (
              <option key={component.id} value={component.abbreviation}>{component.abbreviation} · {component.name}</option>
            ))}
          </select>
        </div>
      )}
    </div>
  );
}
