// Work Status: project assignments synced from Project Budgeting. Status values are plain strings because Project
// Budgeting may add new ones without notice — the *_display fields are the labels to show.

export interface WorkStatusChange {
  event_type:   string;
  source:       string;
  triggered_by: string;
  changes:      Record<string, [string | number | null, string | number | null]>;
  at:           string;
}

/** One task inside an assignment. The server sends open tasks first, the earliest due date on top. */
export interface WorkStatusTask {
  task_id:             string;
  task_name:           string;
  /** Absent on older servers. */
  task_description?:   string;
  task_status:         string;
  task_status_display: string;
  progress_percent:    number | null;
  due_date:            string | null;
}

export type WorkTaskView = "open" | "overdue" | "completed" | "all";

/** A task in the person's own list: the same task, with the project it belongs to. */
export interface WorkTask extends WorkStatusTask {
  assignment_id:         number;
  is_overdue:            boolean;
  project_name:          string;
  project_code:          string;
  milestone_name:        string;
  assignment_end_date:   string | null;
  /** False once the assignment has ended; its unfinished tasks stay on the list. */
  is_assignment_current: boolean;
}

export interface WorkTaskPage {
  count:       number;
  page:        number;
  page_size:   number;
  total_pages: number;
  results:     WorkTask[];
  /** The size of every view, whatever is searched for. */
  counts:      Record<WorkTaskView, number>;
}

export interface WorkStatusAssignment {
  assignment_id:             number;
  project_id:                number;
  project_code:              string;
  project_name:              string;
  project_status:            string;
  project_status_display:    string;
  /** These three are absent on older servers. */
  project_description?:      string;
  project_start_date?:       string | null;
  project_end_date?:         string | null;
  milestone_name:            string;
  role:                      string;
  allocation_percent:        string | null;
  start_date:                string | null;
  end_date:                  string | null;
  is_ongoing:                boolean;
  assignment_status:         string;
  assignment_status_display: string;
  is_current:                boolean;
  /** Absent on older servers. */
  tasks?:                    WorkStatusTask[];
  last_change:               WorkStatusChange | null;
  change_log:                WorkStatusChange[];
}

export interface WorkStatusConflict {
  type:    string;
  message: string;
}

export interface WorkStatusHistoryPage {
  count:       number;
  page:        number;
  page_size:   number;
  total_pages: number;
  results:     WorkStatusAssignment[];
}

export interface WorkStatusResponse {
  employee_id:        string;
  employee_name:      string;
  employee_is_active: boolean;
  managed_in:         string;
  is_read_only:       boolean;
  last_synced_at:     string | null;
  /** True while a background pull from Project Budgeting may still be running for this employee. Absent on older servers. */
  sync_pending?:      boolean;
  current:            WorkStatusAssignment[];
  conflicts:          WorkStatusConflict[];
  history:            WorkStatusHistoryPage;
}

export interface ProjectSyncLogRow {
  source:       string;
  triggered_by: string;
  employee_id:  string;
  status:       "success" | "failed" | "unmatched";
  saved:        number;
  changed:      number;
  removed:      number;
  message:      string;
  at:           string;
}

export interface ProjectSyncStatus {
  is_pull_configured:     boolean;
  last_synced_at:         string | null;
  failed_last_24h:        number;
  unmatched_employee_ids: string[];
  open_assignments:       number;
  logs: {
    count:       number;
    page:        number;
    page_size:   number;
    total_pages: number;
    results:     ProjectSyncLogRow[];
  };
}
