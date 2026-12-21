import { tr } from "@/lib/i18n/tr";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { getStoredUser } from "@/lib/auth";
import { useToast } from "@/components/ToastProvider";
import {
  apiToEmployee, fullName,
  type ApiEmployee, type Employee, type EmployeeStatusFilter,
} from "@/app/dashboard/employees/_data";
import type { EmployeeStatCard } from "@/app/dashboard/employees/_components/EmployeeStatCards";
import { downloadCsv, employeesToCsv } from "@/lib/exportEmployeesCsv";
import { confirmDialog } from "@/components/DialogProvider";
import { filterQueryParams } from "@/lib/employeeLifecycle";
import type { AccountAccessFilter } from "@/types/accountAccess";
import type { EmploymentStageCounts } from "@/types/employeeLifecycle";

// total == active + onboarding + notice_period; probation is a subset of active (see backend services_headcount).
interface EmployeeStats {
  total: number; active: number; probation: number; onboarding: number; notice_period: number; exited: number;
  departments: number;
  branch_names: string[]; department_names: string[];
  new_this_month: number; needs_reporting_manager: number;
  /** Employment Stage counts (active accounts); beside, not instead of, the buckets above. */
  stages?: EmploymentStageCounts;
}

const EMPTY_STATS: EmployeeStats = {
  total: 0, active: 0, probation: 0, onboarding: 0, notice_period: 0, exited: 0, departments: 0,
  branch_names: [], department_names: [],
  new_this_month: 0, needs_reporting_manager: 0,
};

/** Data-fetching + filter state for the Employee Directory list/stats — the
 * page component only composes UI around what this returns. */
export function useEmployees() {
  const { showToast } = useToast();
  const [isAdmin, setIsAdmin] = useState(false);
  const [userBranch, setUserBranch] = useState("");

  const [employees, setEmployees] = useState<Employee[]>([]);
  const [loading, setLoading] = useState(true);
  const [fetchError, setFetchError] = useState("");
  const [search, setSearch] = useState("");
  const [branch, setBranch] = useState("all");
  const [dept, setDept] = useState("all");
  const [status, setStatus] = useState<"all" | EmployeeStatusFilter>("all");
  // "all", an employment type (Permanent, Contract...) or "unassigned": the API's ?employee_type=.
  const [employmentType, setEmploymentType] = useState("all");
  // Sign-in access (Enabled / Disabled): the API's ?account_access=, separate from the employment Status filter.
  const [accountAccess, setAccountAccess] = useState<AccountAccessFilter>("all");
  const [exporting, setExporting] = useState(false);
  const [toggling, setToggling] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [totalCount, setTotalCount] = useState(0);
  const [empStats, setEmpStats] = useState<EmployeeStats>(EMPTY_STATS);

  const searchRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const employeeRequestId = useRef(0);
  useEffect(() => () => {
    if (searchRef.current) clearTimeout(searchRef.current);
  }, []);

  const fetchEmployees = useCallback(async (
    q = "", p = 1,
    overrides?: {
      branch?: string; dept?: string; status?: "all" | EmployeeStatusFilter; employmentType?: string; accountAccess?: AccountAccessFilter;
    },
  ) => {
    const requestId = ++employeeRequestId.current;
    setLoading(true);
    setFetchError("");
    const effBranch = overrides?.branch ?? branch;
    const effDept   = overrides?.dept   ?? dept;
    const effStatus = overrides?.status ?? status;
    const effType   = overrides?.employmentType ?? employmentType;
    const effAccess = overrides?.accountAccess ?? accountAccess;
    try {
      const params: Record<string, string | number> = { page: p };
      if (q)                  params.search     = q;
      if (effBranch !== "all") params.branch     = effBranch;
      if (effDept   !== "all") params.department = effDept;
      if (effType   !== "all") params.employee_type = effType;
      if (effAccess !== "all") params.account_access = effAccess;
      Object.assign(params, filterQueryParams(effStatus));
      const { data } = await clientApi.get<{
        data: { results: ApiEmployee[]; count: number; page: number; total_pages: number };
      }>(API.employees.list, { params });
      if (requestId === employeeRequestId.current) {
        setEmployees((data.data?.results ?? []).map(apiToEmployee));
        setTotalPages(data.data?.total_pages ?? 1);
        setTotalCount(data.data?.count ?? 0);
        setPage(data.data?.page ?? p);
      }
    } catch {
      if (requestId === employeeRequestId.current) {
        setFetchError(tr("Could not load employees. Please refresh."));
      }
    } finally {
      if (requestId === employeeRequestId.current) setLoading(false);
    }
  }, [branch, dept, status, employmentType, accountAccess]);

  // Runs on mount, and again whenever a filter changes (fetchEmployees'
  // identity changes with branch/dept/status/employment type) — always resets
  // to page 1, keeps the current search term.
  useEffect(() => {
    if (searchRef.current) clearTimeout(searchRef.current);
    fetchEmployees(search, 1);
  }, [fetchEmployees]); // eslint-disable-line react-hooks/exhaustive-deps

  // Takes the SAME branch/dept/status/employment-type filters the table itself
  // uses (not just branch) so the KPI cards never show a count the filtered
  // table contradicts — e.g. narrowing to a branch + org unit that has zero
  // matching employees now shows 0 on the cards too, not a stale count.
  const fetchStats = useCallback(async (br: string, dp = "all", st: "all" | EmployeeStatusFilter = "all", et = "all") => {
    try {
      const params: Record<string, string> = {};
      if (br !== "all") params.branch = br;
      if (dp !== "all") params.department = dp;
      if (et !== "all") params.employee_type = et;
      Object.assign(params, filterQueryParams(st, true));
      const { data } = await clientApi.get<{ data: EmployeeStats }>(
        API.employees.stats, { params },
      );
      if (data.data) setEmpStats(data.data);
    } catch {
      // keep previous stats on failure rather than zeroing the cards out
    }
  }, []);

  useEffect(() => { fetchStats(branch, dept, status, employmentType); }, [branch, dept, status, employmentType, fetchStats]);

  useEffect(() => {
    const user = getStoredUser();
    setIsAdmin(user?.is_superuser === true);
    setUserBranch(user?.branch ?? "");
  }, []);

  function handleSearch(val: string) {
    setSearch(val);
    employeeRequestId.current += 1;
    setLoading(true);
    setFetchError("");
    if (searchRef.current) clearTimeout(searchRef.current);
    searchRef.current = setTimeout(() => fetchEmployees(val.trim(), 1), 350);
  }

  function submitSearch() {
    if (searchRef.current) clearTimeout(searchRef.current);
    fetchEmployees(search.trim(), 1);
  }

  function handlePageChange(newPage: number) {
    fetchEmployees(search, newPage);
  }

  function handleBranchChange(v: string) {
    setBranch(v);
    setDept("all");
  }

  function clearFilters() {
    setSearch(""); setBranch("all"); setDept("all"); setStatus("all"); setEmploymentType("all"); setAccountAccess("all");
    // fetchEmployees's closure still holds the PRE-clear branch/dept/status
    // (setState above is async/batched, so this call runs before those
    // updates land) — most visibly after an AI Assist filter is applied,
    // where the dropdowns visually reset to "All" but the table kept
    // showing the AI-Assist-filtered rows. Passing explicit overrides
    // (the same mechanism applyFilters already uses) makes this call
    // actually query with "all" instead of the stale values.
    fetchEmployees("", 1, { branch: "all", dept: "all", status: "all", employmentType: "all", accountAccess: "all" });
  }

  // AI Assist's answer is a whole new set of filters: it has no employment type, so that resets to all too.
  function applyFilters(result: { status: "all" | EmployeeStatusFilter | null; branch: string | null; dept: string | null; search: string }) {
    const nextStatus = result.status ?? "all";
    const nextBranch = result.branch ?? "all";
    const nextDept = result.dept ?? "all";
    setStatus(nextStatus);
    setBranch(nextBranch);
    setDept(nextDept);
    setEmploymentType("all");
    setAccountAccess("all");
    setSearch(result.search);
    fetchEmployees(result.search, 1, { branch: nextBranch, dept: nextDept, status: nextStatus, employmentType: "all", accountAccess: "all" });
  }

  // Downloads the full currently-filtered set (not just the loaded page) as
  // CSV — a second request with a large page_size, same params fetchEmployees
  // already builds, so "Export" always reflects the active filters.
  async function handleExport() {
    setExporting(true);
    try {
      const params: Record<string, string | number> = { page: 1, page_size: 1000 };
      if (search)          params.search     = search;
      if (branch !== "all") params.branch     = branch;
      if (dept   !== "all") params.department = dept;
      if (employmentType !== "all") params.employee_type = employmentType;
      if (accountAccess !== "all") params.account_access = accountAccess;
      Object.assign(params, filterQueryParams(status));
      const { data } = await clientApi.get<{ data: { results: ApiEmployee[] } }>(API.employees.list, { params });
      const rows = data.data?.results ?? [];
      downloadCsv(employeesToCsv(rows), `employee-directory-${new Date().toISOString().slice(0, 10)}.csv`);
      showToast(tr("Employee directory exported."), "success");
    } catch {
      showToast(tr("Could not export the employee directory. Please try again."), "error");
    } finally {
      setExporting(false);
    }
  }

  async function toggleStatus(employee: Employee) {
    const isCurrentlyActive = employee.status !== "inactive";
    if (!(await confirmDialog((isCurrentlyActive ? tr("Are you sure you want to deactivate {name}?", { name: fullName(employee) }) : tr("Are you sure you want to activate {name}?", { name: fullName(employee) }))))) return;
    setToggling(employee.id);
    try {
      await clientApi.patch(API.employees.detail(employee.id), { is_active: !isCurrentlyActive });
      setEmployees(prev => prev.map(e =>
        e.id === employee.id ? { ...e, status: isCurrentlyActive ? "inactive" : "active" } : e,
      ));
      refreshStats();
    } catch {
      // silently ignore — employee list state unchanged
    } finally {
      setToggling(null);
    }
  }

  const branchOptions = empStats.branch_names;
  const deptOptions = empStats.department_names;
  const activePct = empStats.total ? Math.round((empStats.active / empStats.total) * 100) : 0;

  const stats: EmployeeStatCard[] = useMemo(() => [
    {
      label: "TOTAL HEADCOUNT", value: empStats.total, icon: "ti-users", tint: "primary" as const,
      sub: <>{tr("across {count} org units", { count: empStats.departments })} · <b>+{empStats.new_this_month}</b> {tr("this month")}</>,
      onClick: () => setStatus("all"),
    },
    {
      label: "ACTIVE", value: empStats.active, icon: "ti-user-check", tint: "success" as const,
      sub: tr("{percent}% of headcount · {count} on probation", { percent: activePct, count: empStats.probation }),
      onClick: () => setStatus("active"),
    },
    {
      label: "ONBOARDING", value: empStats.onboarding, icon: "ti-clock", tint: "warn" as const,
      sub: empStats.needs_reporting_manager > 0
        ? <><b>{empStats.needs_reporting_manager}</b> {tr("need a reporting manager")}</>
        : tr("all assigned a reporting manager"),
      subTone: empStats.needs_reporting_manager > 0 ? "warn" as const : undefined,
      onClick: () => setStatus("onboarding"),
    },
    {
      label: "NOTICE PERIOD", value: empStats.notice_period, icon: "ti-alert-triangle", tint: "error" as const,
      sub: tr("exit clearance opens automatically"),
      subTone: "crit" as const,
      onClick: () => setStatus("notice_period"),
    },
  ], [empStats, activePct]);

  // The KPI cards again, with every current filter.
  function refreshStats() {
    fetchStats(branch, dept, status, employmentType);
  }

  // Refreshes both the table and the KPI cards together with the current
  // filters — used after any action that changes headcount (Hire, Bulk
  // Import, Delete/deactivate) so the cards never go stale until a manual
  // reload.
  function refetchAll() {
    fetchEmployees(search, page);
    refreshStats();
  }

  return {
    isAdmin, userBranch,
    employees, loading, fetchError, total: empStats.total,
    /** Employees with no joining date (Employment Stage Unknown): HR is asked to correct these. */
    missingJoiningDates: empStats.stages?.unknown ?? 0,
    search, setSearch: handleSearch, submitSearch,
    branch, setBranch: handleBranchChange,
    dept, setDept,
    status, setStatus,
    employmentType, setEmploymentType,
    accountAccess, setAccountAccess,
    hasActiveFilters: !!(
      search || branch !== "all" || dept !== "all" || status !== "all" || employmentType !== "all" || accountAccess !== "all"
    ),
    page, totalPages, totalCount,
    branchOptions, deptOptions, stats,
    exporting, toggling,
    fetchEmployees, refreshStats, refetchAll,
    handlePageChange, handleExport, toggleStatus, clearFilters, applyFilters,
  };
}
