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

export interface EmployeeExportCategory {
  key: string;
  label: string;
  fields: EmployeeExportField[];
}

export interface EmployeeExportCatalogue {
  categories: EmployeeExportCategory[];
  /** Employees with submitted or completed onboarding that match the directory's current filters. */
  employee_count: number;
}
