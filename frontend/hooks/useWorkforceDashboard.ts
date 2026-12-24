import { useFetch } from "@/hooks/useFetch";
import { usePermission } from "@/hooks/usePermission";
import { API } from "@/lib/api/endpoints";
import type { Holiday } from "@/types/holidays";
import type {
  AttendanceSummary, HeadcountTrendPoint, HRActionQueue, HREmployeeLifecycle, PayrollOverview, RecruitmentFunnel,
} from "@/types/dashboard";

/**
 * The extra data the redesigned Workforce dashboard reads on top of useDashboardOverview. Each request is its own useFetch,
 * so one failing (or refused with 403) leaves the others showing. Payroll and the recruitment funnel are only requested by
 * people who hold payroll.view / recruitment.view, matching the endpoints' own checks, so nobody sees a refused request.
 */
export function useWorkforceDashboard() {
  const canViewPayroll = usePermission("payroll.view");
  // The funnel also needs recruitment.view (the endpoint refuses without it), so it is not requested without it.
  const canViewRecruitment = usePermission("recruitment.view");
  const year = new Date().getFullYear();

  return {
    // Month-end history and the holiday calendar change rarely: reuse them for a few minutes when the dashboard is reopened.
    headcountTrend: useFetch<{ series: HeadcountTrendPoint[] }>(API.dashboard.headcountTrend, { cache: true }),
    attendance: useFetch<AttendanceSummary>(API.dashboard.hrAttendanceSummary),
    actionQueue: useFetch<HRActionQueue>(API.dashboard.hrActionQueue),
    canViewRecruitment,
    funnel: useFetch<RecruitmentFunnel>(canViewRecruitment ? API.dashboard.hrRecruitmentFunnel : null),
    lifecycle: useFetch<HREmployeeLifecycle>(API.dashboard.hrEmployeeLifecycle),
    holidays: useFetch<{ holidays: Holiday[]; total: number }>(`${API.leave.holidays}?year=${year}`, { cache: true }),
    birthdays: useFetch<{ employee_id: string; full_name: string; date_of_birth: string; days_until: number }[]>(API.dashboard.hrBirthdaysUpcoming),
    payroll: useFetch<PayrollOverview>(canViewPayroll ? API.dashboard.payrollOverview : null),
  };
}

export type WorkforceDashboardData = ReturnType<typeof useWorkforceDashboard>;
