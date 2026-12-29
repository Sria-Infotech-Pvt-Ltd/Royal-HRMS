import type { DirectoryFilter, DirectorySort, DirectoryToolbar } from "@/types/employeeDirectory";

/** A field that can be ticked, in the export dialog and in the column chooser. */
export interface FieldChoice {
  key: string;
  label: string;
  is_locked?: boolean;
}

export interface FieldChoiceCategory<Field extends FieldChoice = FieldChoice> {
  key: string;
  label: string;
  fields: Field[];
}

/** Employee Directory > Export Excel (GET /employees/export/fields/). */
export interface EmployeeExportField {
  key: string;
  label: string;
  /** Ticked when the dialog opens. */
  is_default: boolean;
  /** Government IDs, bank numbers, health and pay data. */
  is_sensitive: boolean;
  /** The viewer lacks the permission this field needs; the server refuses it. */
  is_locked: boolean;
}

export type EmployeeExportCategory = FieldChoiceCategory<EmployeeExportField>;

export interface EmployeeExportCatalogue {
  categories: EmployeeExportCategory[];
  /** Employees the viewer may export, before any filter. The dialog shows the filtered count the table already has. */
  employee_count: number;
}

/** Which employees go in the file, and in which order: exactly the ones the table lists, on every page. */
export interface EmployeeExportRequest {
  toolbar: DirectoryToolbar;
  filters: DirectoryFilter[];
  sort: DirectorySort | null;
}
