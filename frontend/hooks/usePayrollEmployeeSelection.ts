"use client";

// Run Payroll > Employees step: the cycle's employees with a CTC (the only people a run can pay), searchable, with the
// choice of whom to calculate. The choice itself lives in the wizard (`selection`), so the Earn. & Deduct. step that runs
// the calculation uses exactly what was ticked here; until someone changes it, everyone with a CTC is selected.

import { useEffect, useMemo, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import { cyclePeriodLabel } from "@/app/dashboard/payroll/_components/payrollDashboardShared";
import type { EligibleEmployee, EligibleEmployeesResponse, PayrollCycle, PayrollEmployeeSelection } from "@/types/payroll";

function matchesSearch(employee: EligibleEmployee, term: string): boolean {
  if (!term) return true;
  return [employee.full_name, employee.employee_id, employee.department, employee.designation, employee.branch]
    .some(value => (value ?? "").toLowerCase().includes(term));
}

export function usePayrollEmployeeSelection(
  cycleId: string,
  selection: PayrollEmployeeSelection | null,
  onSelectionChange: (selection: PayrollEmployeeSelection) => void,
) {
  const eligible = useFetch<EligibleEmployeesResponse>(API.payroll.eligibleEmployees(cycleId));
  const cycle = useFetch<PayrollCycle>(API.payroll.cycle(cycleId));
  const [search, setSearch] = useState("");

  const withCtc = useMemo(() => eligible.data?.results ?? [], [eligible.data]);
  const withoutCtc = useMemo(() => eligible.data?.without_ctc ?? [], [eligible.data]);
  // Absent from a server that is not updated yet.
  const startsLater = useMemo(() => eligible.data?.salary_starts_later ?? [], [eligible.data]);
  const accountDisabled = useMemo(() => eligible.data?.account_disabled ?? [], [eligible.data]);
  const term = search.trim().toLowerCase();
  const shown = useMemo(() => withCtc.filter(employee => matchesSearch(employee, term)), [withCtc, term]);
  const shownWithoutCtc = useMemo(() => withoutCtc.filter(employee => matchesSearch(employee, term)), [withoutCtc, term]);
  const shownStartsLater = useMemo(() => startsLater.filter(employee => matchesSearch(employee, term)), [startsLater, term]);
  const shownAccountDisabled = useMemo(() => accountDisabled.filter(employee => matchesSearch(employee, term)), [accountDisabled, term]);

  // Everyone with a CTC is selected the first time the list arrives.
  useEffect(() => {
    if (eligible.data && selection === null) {
      onSelectionChange({ codes: new Set(eligible.data.results.map(employee => employee.employee_id)), total: eligible.data.results.length });
    }
  }, [eligible.data, selection, onSelectionChange]);

  const codes = selection?.codes ?? new Set<string>();
  const isAllShownSelected = shown.length > 0 && shown.every(employee => codes.has(employee.employee_id));

  function update(next: Set<string>) {
    onSelectionChange({ codes: next, total: withCtc.length });
  }

  function toggle(code: string) {
    const next = new Set(codes);
    if (next.has(code)) next.delete(code); else next.add(code);
    update(next);
  }

  /** Selects or clears every employee the search shows; the ones it hides keep their tick. */
  function toggleAllShown() {
    const next = new Set(codes);
    for (const employee of shown) {
      if (isAllShownSelected) next.delete(employee.employee_id); else next.add(employee.employee_id);
    }
    update(next);
  }

  return {
    loading: eligible.loading || cycle.loading,
    error: eligible.error,
    refetch: eligible.refetch,
    /** Salaries already calculated: the calculation cannot be narrowed any more, only recomputed for everyone. */
    isCalculated: (cycle.data?.payslip_count ?? 0) > 0,
    search, setSearch,
    total: withCtc.length,
    shown, shownWithoutCtc, withoutCtcCount: withoutCtc.length,
    /** No salary for this month yet: their first salary starts after it. Left out, nothing to fix. */
    shownStartsLater, startsLaterCount: startsLater.length,
    /** Their account is disabled: left out until it is enabled again. */
    shownAccountDisabled, accountDisabledCount: accountDisabled.length,
    monthLabel: cycle.data ? cyclePeriodLabel(cycle.data) : "",
    selectedCount: codes.size,
    isSelected: (code: string) => codes.has(code),
    isAllShownSelected,
    toggle, toggleAllShown,
  };
}
