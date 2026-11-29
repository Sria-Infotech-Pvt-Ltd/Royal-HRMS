import { useFetch } from "@/hooks/useFetch";
import { usePermission } from "@/hooks/usePermission";
import { API } from "@/lib/api/endpoints";
import type { Holiday } from "@/types/holidays";
import type {
  AttendanceSummary, HeadcountTrendPoint, HRActionQueue, HREmployeeLifecycle, PayrollOverview, RecruitmentFunnel,
} from "@/types/dashboard";

/**
 * The extra data the redesigned Workforce dashboard reads on top of useDashboardOverview. Each request is its own useFetch,
 * so one failing (or refused with 403) leaves the others showing. Payroll is only requested by people who hold payroll.view,
 * matching the endpoint's own check, so nobody sees a refused request in the console.
 */
export function useWorkforceDashboard() {
  const canViewPayroll = usePermission("payroll.view");
  const year = new Date().getFullYear();

  return {
    headcountTrend: useFetch<{ series: HeadcountTrendPoint[] }>(API.dashboard.headcountTrend),
    attendance: useFetch<AttendanceSummary>(API.dashboard.hrAttendanceSummary),
    actionQueue: useFetch<HRActionQueue>(API.dashboard.hrActionQueue),
    funnel: useFetch<RecruitmentFunnel>(API.dashboard.hrRecruitmentFunnel),
    lifecycle: useFetch<HREmployeeLifecycle>(API.dashboard.hrEmployeeLifecycle),
    holidays: useFetch<{ holidays: Holiday[]; total: number }>(`${API.leave.holidays}?year=${year}`),
    payroll: useFetch<PayrollOverview>(canViewPayroll ? API.dashboard.payrollOverview : null),
  };
}

export type WorkforceDashboardData = ReturnType<typeof useWorkforceDashboard>;
