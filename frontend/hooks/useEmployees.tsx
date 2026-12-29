import { tr } from "@/lib/i18n/tr";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { getStoredUser } from "@/lib/auth";
import {
  apiToEmployee, fullName,
  type ApiEmployee, type Employee, type EmployeeStatusFilter,
} from "@/app/dashboard/employees/_data";
import type { EmployeeStatCard } from "@/app/dashboard/employees/_components/EmployeeStatCards";
import { confirmDialog } from "@/components/DialogProvider";
import { filterQueryParams } from "@/lib/employeeLifecycle";
import { NO_TOOLBAR_FILTERS, toolbarParams, type ToolbarFilters } from "@/lib/employeeDirectoryToolbar";
import { STANDARD_COLUMNS } from "@/lib/employeeDirectory";
import type { AccountAccessFilter } from "@/types/accountAccess";
import type { DirectoryFilter, DirectorySort } from "@/types/employeeDirectory";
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

/** What the table shows on top of the toolbar's filters: the chosen columns, the added filters and the sort. */
export interface DirectoryLayout {
  columns: string[];
  filters: DirectoryFilter[];
  sort: DirectorySort | null;
  /** False until the person's default view (if any) has been applied, so the list is not fetched twice. */
  isReady: boolean;
}

const STANDARD_LAYOUT: DirectoryLayout = { columns: STANDARD_COLUMNS, filters: [], sort: null, isReady: true };

/** Data-fetching + filter state for the Employee Directory list/stats — the
 * page component only composes UI around what this returns. */
export function useEmployees({ columns, filters, sort, isReady }: DirectoryLayout = STANDARD_LAYOUT) {
  const [isAdmin, setIsAdmin] = useState(false);
  const [userBranch, setUserBranch] = useState("");

  const [employees, setEmployees] = useState<Employee[]>([]);
  const [loading, setLoading] = useState(true);
  const [fetchError, setFetchError] = useState("");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");       // the search the list was asked for: follows the typing after a short pause
  const [requests, setRequests] = useState(0);  // goes up to ask again even when nothing else changed (Enter, Clear filters)
  const [branch, setBranch] = useState("all");
  const [dept, setDept] = useState("all");
  const [status, setStatus] = useState<"all" | EmployeeStatusFilter>("all");
  // "all", an employment type (Permanent, Contract...) or "unassigned": the API's ?employee_type=.
  const [employmentType, setEmploymentType] = useState("all");
  // Sign-in access (Enabled / Disabled): the API's ?account_access=, separate from the employment Status filter.
  const [accountAccess, setAccountAccess] = useState<AccountAccessFilter>("all");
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

  const toolbar = useMemo(
    () => toolbarParams({ branch, dept, status, employmentType, accountAccess }, query),
    [branch, dept, status, employmentType, accountAccess, query],
  );

  const fetchEmployees = useCallback(async (newPage = 1) => {
    const requestId = ++employeeRequestId.current;
    setLoading(true);
    setFetchError("");
    try {
      const { data } = await clientApi.post<{
        data: { results: ApiEmployee[]; count: number; page: number; total_pages: number };
      }>(API.employees.directory.list, { columns, filters, sort, toolbar, page: newPage });
      if (requestId === employeeRequestId.current) {
        setEmployees((data.data?.results ?? []).map(apiToEmployee));
        setTotalPages(data.data?.total_pages ?? 1);
        setTotalCount(data.data?.count ?? 0);
        setPage(data.data?.page ?? newPage);
      }
    } catch {
      if (requestId === employeeRequestId.current) {
        setFetchError(tr("Could not load employees. Please refresh."));
      }
    } finally {
      if (requestId === employeeRequestId.current) setLoading(false);
    }
  }, [columns, filters, sort, toolbar]);

  // Runs once the layout is ready, and again whenever a column, filter, sort or search changes (fetchEmployees' identity
  // changes with them) or the list is asked for again: always from page 1.
  useEffect(() => {
    if (isReady) fetchEmployees(1);
  }, [fetchEmployees, isReady, requests]);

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
    searchRef.current = setTimeout(() => askFor(val), 350);
  }

  function askFor(text: string) {
    if (searchRef.current) clearTimeout(searchRef.current);
    setQuery(text.trim());
    setRequests(count => count + 1);
  }

  function handleBranchChange(v: string) {
    setBranch(v);
    setDept("all");
  }

  /** Replaces every toolbar filter and the search at once, with a single request for the list. */
  function applyToolbar(next: ToolbarFilters, nextSearch = "") {
    setBranch(next.branch); setDept(next.dept); setStatus(next.status);
    setEmploymentType(next.employmentType); setAccountAccess(next.accountAccess);
    setSearch(nextSearch);
    askFor(nextSearch);
  }

  // AI Assist's answer is a whole new set of filters: it has no employment type, so that resets to all too.
  function applyFilters(result: { status: "all" | EmployeeStatusFilter | null; branch: string | null; dept: string | null; search: string }) {
    applyToolbar({ ...NO_TOOLBAR_FILTERS, status: result.status ?? "all", branch: result.branch ?? "all", dept: result.dept ?? "all" }, result.search);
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
    fetchEmployees(page);
    refreshStats();
  }

  return {
    isAdmin, userBranch,
    employees, loading, fetchError, total: empStats.total,
    /** Employees with no joining date (Employment Stage Unknown): HR is asked to correct these. */
    missingJoiningDates: empStats.stages?.unknown ?? 0,
    search, setSearch: handleSearch, submitSearch: () => askFor(search),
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
    toggling,
    /** The toolbar filters as the API names them: what the Excel export and a saved view keep. */
    toolbar,
    fetchEmployees, refreshStats, refetchAll,
    handlePageChange: (newPage: number) => { void fetchEmployees(newPage); }, toggleStatus, clearFilters: () => applyToolbar(NO_TOOLBAR_FILTERS), applyFilters, applyToolbar,
  };
}
