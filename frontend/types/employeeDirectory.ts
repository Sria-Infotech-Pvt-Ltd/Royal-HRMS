// Employee Directory with chosen columns, added filters and saved views (backend apps/accounts/views_employee_directory.py).

export type DirectoryFieldKind = "text" | "choice" | "date" | "number" | "presence" | "none";

export type DirectoryOperator =
  | "contains" | "not_contains" | "equals" | "is_empty" | "is_not_empty" | "is" | "is_not"
  | "on" | "before" | "after" | "between" | "greater_than" | "less_than";

export interface DirectoryOption { value: string; label: string }

/** One Employee Master field this person may use. A field they may not use is not in the list at all. */
export interface DirectoryField {
  key: string;
  label: string;
  kind: DirectoryFieldKind;
  /** The filter operators the server accepts for it; none means it cannot be filtered. */
  operators: DirectoryOperator[];
  options: DirectoryOption[];
  is_sortable: boolean;
  /** Needs a permission beyond seeing the directory (personal, bank, pay and ID details). */
  is_sensitive: boolean;
  /** Only the last digits are shown. */
  is_masked: boolean;
}

export interface DirectoryCategory { key: string; label: string; fields: DirectoryField[] }

/** GET /employees/directory/fields/ */
export interface DirectoryCatalogue {
  categories: DirectoryCategory[];
  default_columns: string[];
  /** Always shown, in the first column. */
  pinned: string[];
  max_columns: number;
}

export type DirectoryFilterValue = string | string[] | null;
export interface DirectoryFilter { field: string; op: DirectoryOperator; value: DirectoryFilterValue }
export interface DirectorySort { field: string; direction: "asc" | "desc" }

/** The toolbar's own filters (search, department, status ...), under the API's names. */
export type DirectoryToolbar = Record<string, string>;

export interface DirectoryConfig {
  columns: string[];
  filters: DirectoryFilter[];
  sort: DirectorySort | null;
  toolbar: DirectoryToolbar;
}

/** GET /employees/directory/views/: private to the signed-in person. */
export interface SavedDirectoryView {
  id: string;
  name: string;
  is_default: boolean;
  config: DirectoryConfig;
  /** Parts were left out because their permission was taken away, so the list may be wider than when it was saved. */
  has_removed_parts: boolean;
}

export type DirectoryCellValue = string | number | boolean;
