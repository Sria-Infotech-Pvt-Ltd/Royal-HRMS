"use client";

// Salary Setup data: one server-paginated, searchable list of employees WITH their salary record, plus the KPI summary.
// Both are re-read after every save, so a row never keeps showing "Not set" for a salary that was just saved.

import { tr } from "@/lib/i18n/tr";
import { useCallback, useEffect, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { SalaryImpactSelection, SalarySetupFilter, SalaryValues, SalarySetupPage, SalarySetupSummary } from "@/types/salarySetup";

export const SALARY_SETUP_PAGE_SIZE = 20;
const SEARCH_DELAY_MS = 300;

export type SalarySavePayload = { employee: string } & SalaryValues & SalaryImpactSelection;

export function useSalarySetup() {
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [status, setStatus] = useState<SalarySetupFilter>("all");
  const [branch, setBranch] = useState("");   // "" = every branch the user may see
  const [page, setPage] = useState(1);

  useEffect(() => {
    const timer = setTimeout(() => { setDebouncedSearch(search.trim()); setPage(1); }, SEARCH_DELAY_MS);
    return () => clearTimeout(timer);
  }, [search]);

  const query = new URLSearchParams({ page: String(page), page_size: String(SALARY_SETUP_PAGE_SIZE), status });
  if (debouncedSearch) query.set("search", debouncedSearch);
  if (branch) query.set("branch", branch);
  const list = useFetch<SalarySetupPage>(`${API.payroll.salarySetup}?${query.toString()}`);
  // The KPI cards follow the branch filter; the status filter and search only narrow the table.
  const summaryQuery = branch ? `?${new URLSearchParams({ branch }).toString()}` : "";
  const summary = useFetch<SalarySetupSummary>(`${API.payroll.salarySetupSummary}${summaryQuery}`);
  const { refetch: refetchList } = list;
  const { refetch: refetchSummary } = summary;

  const changeStatus = useCallback((value: SalarySetupFilter) => { setStatus(value); setPage(1); }, []);
  const changeBranch = useCallback((value: string) => { setBranch(value); setPage(1); }, []);

  /** Re-reads the list and the counts after a change made elsewhere (a past salary deleted from the history). */
  const refresh = useCallback(() => { refetchList(); refetchSummary(); }, [refetchList, refetchSummary]);

  /** Saves a salary; resolves to the server's message (and whether nothing changed). Throws with a readable message. */
  const save = useCallback(async (payload: SalarySavePayload): Promise<{ message: string; isUnchanged: boolean }> => {
    const response = await clientApi.post<{ message?: string; data?: { unchanged?: boolean } }>(API.payroll.employeeSalary, payload);
    refetchList();
    refetchSummary();
    return { message: response.data.message ?? tr("Salary saved."), isUnchanged: !!response.data.data?.unchanged };
  }, [refetchList, refetchSummary]);

  /** Moves the start date of an existing salary record (same pay, corrected date); resolves to the server's message.
   *  A new record is not added for this: saving the same pay through `save` is reported as "no change" by the server. */
  const correctEffectiveFrom = useCallback(async (salaryRecordId: string, effectiveFrom: string): Promise<string> => {
    const response = await clientApi.put<{ message?: string }>(API.payroll.employeeSalaryDetail(salaryRecordId), { effective_from: effectiveFrom });
    refetchList();
    refetchSummary();
    return response.data.message ?? tr("Salary saved.");
  }, [refetchList, refetchSummary]);

  /** Includes an employee in payroll (active) or leaves them out (inactive); resolves to the server's message. */
  const setPayrollActive = useCallback(async (employeeUuid: string, isActive: boolean): Promise<string> => {
    const response = await clientApi.post<{ message?: string }>(API.payroll.salarySetupPayrollStatus(employeeUuid), { is_active: isActive });
    refetchList();
    refetchSummary();
    return response.data.message ?? tr("Saved.");
  }, [refetchList, refetchSummary]);

  return { list, summary, search, setSearch, status, changeStatus, branch, changeBranch, page, setPage, save, correctEffectiveFrom, setPayrollActive, refresh };
}
