import { useState } from "react";
import { useDebouncedValue } from "@/hooks/useDebouncedValue";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { WorkTaskPage, WorkTaskView } from "@/types/workStatus";

export const TASKS_PER_PAGE = 20;
const MAX_SEARCH_LENGTH = 100;   // the server refuses a longer one

interface TaskQuery {
  view?:     WorkTaskView;
  search?:   string;
  page?:     number;
  pageSize?: number;
}

/** Tasks from Project Budgeting. employeeId omitted: the signed-in employee's own. Fetched again when the tab comes back into
 * view, so a task that has just arrived shows without reloading the page. */
export function useWorkTasks(employeeId?: string, { view = "open", search = "", page = 1, pageSize = TASKS_PER_PAGE }: TaskQuery = {}) {
  const query = new URLSearchParams({ view, page: String(page), page_size: String(pageSize) });
  if (search) query.set("search", search);
  const path = employeeId ? API.workStatus.employeeTasks(employeeId) : API.workStatus.myTasks;
  return useFetch<WorkTaskPage>(`${path}?${query}`, { refreshOnReturn: true });
}

/** The full list: which view is open, what is searched for, and the page. A new view or search starts on page 1. */
export function useWorkTaskList(employeeId?: string) {
  const [view, setView] = useState<WorkTaskView>("open");
  const [searchText, setSearchText] = useState("");
  const [page, setPage] = useState(1);
  const search = useDebouncedValue(searchText.trim(), 300);
  const result = useWorkTasks(employeeId, { view, search, page });
  return {
    ...result, view, search, searchText, setPage,
    openView: (next: WorkTaskView) => { setView(next); setPage(1); },
    searchFor: (text: string) => { setSearchText(text.slice(0, MAX_SEARCH_LENGTH)); setPage(1); },
  };
}
