"use client";

// Landing summary for My Workspace — greeting banner, 4 stat tiles, quick
// actions, a "Today" panel, a "My requests" preview and a "Payslips &
// documents" preview. No new endpoints: every number here comes from APIs
// the individual tabs already call — useAttendanceStatus/attendance stats,
// leave balances, my payslips, and the same 4 "my requests" endpoints
// my-requests/_client.tsx aggregates (via the same _data.ts normalisers, so
// there's exactly one place that turns a leave/expense/correction/wfh row
// into a MyRequestItem, not two).

import { useMemo } from "react";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { AttendanceStats } from "@/types/attendance";
import type { AttendanceStatus } from "@/types/employeeDashboard";
import type { PayrollSettings } from "@/types/payroll";
import type { WorkFromHomeRequest } from "@/types/workFromHome";
import { LeaveRequest } from "../../leave/_data";
import { useLeaveBalances } from "../../leave/_components/LeaveDashboard";
import type { Expense } from "../../expenses/_components/ExpenseClaims";
import {
  MyCorrectionRequest, PaginatedResponse,
  correctionToMyItem, expenseToMyItem, leaveToMyItem, toSortableTime, wfhToMyItem,
} from "../../my-requests/_data";
import HomeStatTiles from "./HomeStatTiles";
import HomeQuickActions from "./HomeQuickActions";
import HomeTodayPanel from "./HomeTodayPanel";
import HomeWorkedTodayCard from "./HomeWorkedTodayCard";
import HomeRequestsList from "./HomeRequestsList";
import HomePayslipsPanel from "./HomePayslipsPanel";
import HomeProjectsPanel from "./HomeProjectsPanel";
import HomeTasksPanel from "./HomeTasksPanel";
import ReportingApprovalsCard from "@/components/approvals/ReportingApprovalsCard";
import EssFaceIdCard from "./EssFaceIdCard";
import RequirementsChecklist from "@/components/attendance/RequirementsChecklist";
import { currentFinancialYearStart } from "@/app/dashboard/my-payslip/_components/types";
import { tr } from "@/lib/i18n/tr";
import { formatDate } from "@/lib/formatDate";

// Other people approve these while the page is open: keep the lists current (see useFetch refreshOnReturn).
const REFRESH = { refreshOnReturn: true } as const;

interface ApiPayslip {
  cycle:       string;
  cycle_start: string;
  pay_date:    string;
  net_pay:     string;
  status:      string;
  payslip_pdf: string | null;
}

function todayMonthYear() {
  const now = new Date();
  return { month: now.getMonth() + 1, year: now.getFullYear() };
}

/** Next payday from the org's payroll cycle config (real DB-backed value —
 *  same `pay_day` field PayrollDashboard.tsx uses), not a hardcoded date. */
function nextPayday(payDay: number | undefined): string {
  if (!payDay) return "—";
  const now = new Date();
  const target = now.getDate() <= payDay
    ? new Date(now.getFullYear(), now.getMonth(), payDay)
    : new Date(now.getFullYear(), now.getMonth() + 1, payDay);
  return formatDate(target);
}

export type EssTabId =
  | "profile" | "attendance" | "leave" | "payslips" | "tax" | "expenses"
  | "documents" | "assets" | "growth" | "appraisals" | "employment" | "requests" | "hrHelp";

interface Props {
  onNavigate: (tab: EssTabId) => void;
  status: AttendanceStatus | null;
  /** An admin is looking at someone else's workspace: Face ID is the signed-in person's own, so it is not shown. */
  isReadOnly?: boolean;
  /** Excluded from Time Management: nothing about attendance, leave or Face ID is shown. */
  isTimeExcluded?: boolean;
}

export default function HomeTab({ onNavigate, status, isReadOnly = false, isTimeExcluded = false }: Props) {
  const { month, year } = todayMonthYear();

  const { data: attStats } = useFetch<AttendanceStats>(`${API.attendance.stats}?month=${month}&year=${year}`);
  // Same cached hook the Leave tab's balance cards read — the two can never
  // disagree, and whichever tab mounts second reuses the first one's fetch.
  const { data: balances } = useLeaveBalances();
  const { data: payslips }   = useFetch<PaginatedResponse<ApiPayslip>>(API.payroll.myPayslips);
  const { data: payrollSettings } = useFetch<PayrollSettings>(API.payroll.settings);

  const { data: leaveRaw }      = useFetch<PaginatedResponse<LeaveRequest>>(`${API.leave.requests}?page_size=100`, REFRESH);
  const { data: expenseRaw }    = useFetch<PaginatedResponse<Expense>>(`${API.expenses.list}?page_size=100`, REFRESH);
  const { data: correctionRaw } = useFetch<PaginatedResponse<MyCorrectionRequest>>(`${API.attendance.myCorrections}?page_size=100`, REFRESH);
  const { data: wfhRaw }        = useFetch<PaginatedResponse<WorkFromHomeRequest>>(`${API.workFromHome.requests}?page_size=100`, REFRESH);

  const requestItems = useMemo(() => {
    const all = [
      ...(leaveRaw?.results ?? []).map(leaveToMyItem),
      ...(expenseRaw?.results ?? []).map(expenseToMyItem),
      ...(correctionRaw?.results ?? []).map(correctionToMyItem),
      ...(wfhRaw?.results ?? []).map(wfhToMyItem),
    ];
    return all.sort((a, b) => toSortableTime(b.submittedAt) - toSortableTime(a.submittedAt));
  }, [leaveRaw, expenseRaw, correctionRaw, wfhRaw]);

  const openRequestCount = useMemo(
    () => requestItems.filter(r => r.displayStatus === "pending").length,
    [requestItems],
  );

  const leaveBalanceTotal = useMemo(
    () => (balances ?? []).reduce((sum, b) => sum + (Number(b.available_days) || 0), 0),
    [balances],
  );

  const latestPayslip = payslips?.results?.[0];

  // Same "previous FY, only if it actually has payslips" rule as the Tax
  // tab's Form 16 row (see TaxTab.tsx) — a fresh joiner with no prior-FY
  // payslips gets no Form 16 quick link at all, rather than one that leads
  // nowhere. Defaults to an April FY start (same fallback TaxTab/
  // EssPayslipsTab use before their own financial-year fetch resolves)
  // rather than adding a second settings round trip just for this link.
  const fyStart = currentFinancialYearStart("April");
  const prevFyStart = new Date(fyStart.getFullYear() - 1, fyStart.getMonth(), 1);
  const hasForm16 = (payslips?.results ?? []).some(p => {
    const cycleStart = new Date(p.cycle_start);
    return cycleStart >= prevFyStart && cycleStart < fyStart;
  });

  const showsTime = !isTimeExcluded;
  const timeTiles = [
    {
      icon: "ti-clock-check", label: tr("ATTENDANCE"),
      value: attStats ? `${attStats.days_present}/${attStats.working_days}` : "—",
      sub: tr("days present this month"), linkText: tr("View details"),
      onClick: () => onNavigate("attendance"),
    },
    {
      icon: "ti-beach", label: tr("LEAVE BALANCE"),
      value: balances ? leaveBalanceTotal.toFixed(1) : "—",
      sub: tr("days available"), linkText: tr("View details"),
      onClick: () => onNavigate("leave"),
    },
  ];
  const tiles = [
    ...(showsTime ? timeTiles : []),
    {
      icon: "ti-calendar-event", label: tr("NEXT PAYDAY"),
      value: payrollSettings ? nextPayday(payrollSettings.pay_day) : "—",
      sub: latestPayslip ? tr("payslip follows approval") : tr("no payslips yet"), linkText: tr("View details"),
      onClick: () => onNavigate("payslips"),
    },
    {
      icon: "ti-list-check", label: tr("MY REQUESTS"),
      value: String(openRequestCount),
      sub: tr("open and recent requests"), linkText: tr("View all"),
      onClick: () => onNavigate("requests"),
    },
  ];

  const timeActions = [
    { icon: "ti-beach",       title: tr("Request leave"),            sub: tr("Check balance and submit dates"),             onClick: () => onNavigate("leave") },
    { icon: "ti-clock-edit",  title: tr("Regularize attendance"),     sub: tr("Correct a missing or late punch"),            onClick: () => onNavigate("attendance") },
  ];
  const primaryActions = [
    ...(showsTime ? timeActions : []),
    { icon: "ti-receipt",     title: tr("Download payslip"),          sub: tr("View monthly salary statements"),             onClick: () => onNavigate("payslips") },
    { icon: "ti-user-circle", title: tr("View my full profile"),      sub: tr("Open the same employee record used by Admin"), onClick: () => onNavigate("profile") },
    { icon: "ti-folder",      title: tr("Upload document"),           sub: tr("Submit declarations or certificates"),        onClick: () => onNavigate("documents") },
    { icon: "ti-headset",     title: tr("Ask HR"),                    sub: tr("Raise and track a support request"),          onClick: () => onNavigate("hrHelp") },
  ];

  const secondaryActions = [
    { icon: "ti-wallet",         title: tr("Claim an expense"),   sub: tr("Submit a work expense for approval"),          onClick: () => onNavigate("expenses") },
    { icon: "ti-file-text",      title: tr("Complete appraisal"), sub: tr("Self-review, outcome and development plan"),   onClick: () => onNavigate("appraisals") },
    { icon: "ti-shield-check",   title: tr("Read policies"),      sub: tr("Company guidance and assigned assets"),        onClick: () => onNavigate("assets") },
  ];

  return (
    <div>
      {!isReadOnly && showsTime && <RequirementsChecklist />}

      <HomeStatTiles tiles={tiles} />

      {!isReadOnly && showsTime && <HomeWorkedTodayCard status={status} />}

      {!isReadOnly && showsTime && <EssFaceIdCard />}

      {/* Two separate grid rows (not one pair of independently-stacked flex
          columns) so each row's two cards stretch to the SAME height as
          each other — a grid row's default align-items:stretch only works
          when both cards are actually in that row, not just vertically
          near it. Middle row: Quick actions | Today. Bottom row: My
          requests | Payslips & documents. */}
      <div className="ess-split" style={{ marginBottom: 20 }}>
        <HomeQuickActions primary={primaryActions} secondary={secondaryActions} />
        {showsTime && <HomeTodayPanel status={status} />}
      </div>

      <ReportingApprovalsCard />

      <HomeTasksPanel onViewAll={() => onNavigate("employment")} />

      <HomeProjectsPanel onViewAll={() => onNavigate("employment")} />

      <div className="ess-split">
        <HomeRequestsList items={requestItems.slice(0, 5)} onViewAll={() => onNavigate("requests")} />
        <HomePayslipsPanel
          payslips={payslips?.results ?? []}
          form16FyStartYear={hasForm16 ? prevFyStart.getFullYear() : null}
          onViewAll={() => onNavigate("payslips")}
        />
      </div>
    </div>
  );
}
