"use client";

// Organization > Admin Changed Employee Passwords: the server-paginated list of employees whose password an administrator has
// changed, the search box and the company code, department and employee type filters. The server decides who may see which
// employees (branch scope) and lists only the changed ones; these filters only narrow what it returns. The list is read again
// after a change made here and when the person comes back to this tab, so a change made from Employees in another tab, or by
// another administrator, shows up too.

import { useCallback, useEffect, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { EmployeePasswordFilters, EmployeePasswordPage } from "@/types/passwordManagement";

export const PASSWORDS_PAGE_SIZE = 20;
const TYPING_DELAY_MS = 300;
const NO_FILTERS: EmployeePasswordFilters = { search: "", branch: "", department: "", employee_type: "" };

/** The list URL for these filters and page (typed text is trimmed; empty filters are left out). */
export function employeePasswordsUrl(filters: EmployeePasswordFilters, page: number): string {
  const query = new URLSearchParams({ page: String(page), page_size: String(PASSWORDS_PAGE_SIZE) });
  const search = filters.search.trim();
  if (search) query.set("search", search);
  if (filters.branch) query.set("branch", filters.branch);
  if (filters.department) query.set("department", filters.department);
  if (filters.employee_type) query.set("employee_type", filters.employee_type);
  return `${API.employees.passwords}?${query.toString()}`;
}

export function usePasswordManagement() {
  const [filters, setFilters] = useState<EmployeePasswordFilters>(NO_FILTERS);
  const [applied, setApplied] = useState<EmployeePasswordFilters>(NO_FILTERS);
  const [page, setPage] = useState(1);

  useEffect(() => {
    const timer = setTimeout(() => { setApplied(filters); setPage(1); }, TYPING_DELAY_MS);
    return () => clearTimeout(timer);
  }, [filters]);

  const list = useFetch<EmployeePasswordPage>(employeePasswordsUrl(applied, page));
  const { refetch } = list;

  useEffect(() => {
    function onReturn() { if (document.visibilityState === "visible") refetch(); }
    document.addEventListener("visibilitychange", onReturn);
    return () => document.removeEventListener("visibilitychange", onReturn);
  }, [refetch]);

  const setFilter = useCallback((key: keyof EmployeePasswordFilters, value: string) => {
    setFilters(previous => ({ ...previous, [key]: value }));
  }, []);
  const clearFilters = useCallback(() => setFilters(NO_FILTERS), []);
  // The employee just changed comes first in the list, so the first page is where their new password can be seen.
  const showLatestChange = useCallback(() => { setPage(1); refetch(); }, [refetch]);
  const hasActiveFilters = Object.values(filters).some(value => value.trim() !== "");

  return { filters, setFilter, clearFilters, hasActiveFilters, setPage, list, showLatestChange };
}
