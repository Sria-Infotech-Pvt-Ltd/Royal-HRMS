// Selection rules for the Employee Directory's Excel export dialog. Locked fields can never be selected.

import type { CheckState } from "@/lib/permissionMatrixView";
import type { EmployeeExportCategory, EmployeeExportField } from "@/types/employeeExport";

export function selectableFields(categories: EmployeeExportCategory[]): EmployeeExportField[] {
  return categories.flatMap(category => category.fields).filter(field => !field.is_locked);
}

/** Categories narrowed to the fields matching the search (by field or category name); empty categories are left out. */
export function matchingCategories(
  categories: EmployeeExportCategory[], query: string, translate: (text: string) => string,
): EmployeeExportCategory[] {
  const term = query.trim().toLowerCase();
  const matches = (text: string) => text.toLowerCase().includes(term) || translate(text).toLowerCase().includes(term);
  return categories
    .map(category => (!term || matches(category.label) ? category : { ...category, fields: category.fields.filter(field => matches(field.label)) }))
    .filter(category => category.fields.length > 0);
}

/** The selection with `keys` switched on or off. */
export function withKeys(selected: ReadonlySet<string>, keys: string[], isOn: boolean): Set<string> {
  const next = new Set(selected);
  for (const key of keys) {
    if (isOn) next.add(key); else next.delete(key);
  }
  return next;
}

export function checkState(selected: ReadonlySet<string>, keys: string[]): CheckState {
  const count = keys.filter(key => selected.has(key)).length;
  if (count === 0) return "none";
  return count === keys.length ? "all" : "some";
}
