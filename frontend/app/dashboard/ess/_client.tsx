"use client";

// Employee Self Service shell — the reference's .ess-shell: a sticky hero
// (greeting + Punch in/out) over the pill tab bar, then the active page.
// Every tab keeps its real, endpoint-backed content; only the chrome here is
// the reference's. `session` is accepted for backward compatibility with the
// server component that renders this shell but is no longer used directly.

import { useState, useEffect } from "react";
import { useSearchParams } from "next/navigation";
import { setViewAsEmployee } from "@/lib/viewAs";
import ViewAsStrip from "./_components/ViewAsStrip";
import type { SessionPayload } from "@/lib/session";
import { useAttendanceStatus } from "@/hooks/useEmployeeDashboard";
import HomeBanner from "./_components/HomeBanner";
import HomeTab from "./_components/HomeTab";
import PoliciesAssetsTab from "./_components/PoliciesAssetsTab";
import HrHelpTab from "./_components/HrHelpTab";
import TaxTab from "./_components/TaxTab";
import ExpensesTab from "./_components/ExpensesTab";
import GrowthTab from "./_components/GrowthTab";
import AppraisalsTab from "./_components/AppraisalsTab";
import ProfileSummaryTab from "./_components/ProfileSummaryTab";
import EssAttendanceTab from "./_components/EssAttendanceTab";
import LeavePageClient from "../leave/_client";
import EssPayslipsTab from "./_components/EssPayslipsTab";
import MyDocumentsTab from "./_components/MyDocumentsTab";
import EmploymentTab from "./_components/EmploymentTab";
import EssRequestsTab from "./_components/EssRequestsTab";
import EssAnnouncementsTab from "./_components/EssAnnouncementsTab";
import EssTimesheetTab from "./_components/EssTimesheetTab";
import { currentMonday, isIsoDate, mondayOf } from "@/lib/timesheet";
import { tr } from "@/lib/i18n/tr";
import { useUrlTab, withTabParam } from "@/hooks/useUrlTab";
import { useIsTimeExcluded } from "@/hooks/useIsTimeExcluded";

type TabId = "home" | "profile" | "attendance" | "leave" | "payslips" | "tax" | "expenses" | "documents" | "growth" | "appraisals" | "assets" | "employment" | "requests" | "announcements" | "hrHelp" | "timesheet";

// Labels exactly as the reference's tab bar spells them.
const TABS: { id: TabId; label: string }[] = [
  { id: "home",        get label() { return tr("Home"); } },
  { id: "profile",     get label() { return tr("My profile"); } },
  { id: "attendance",  get label() { return tr("Attendance"); } },
  { id: "leave",       get label() { return tr("Leave"); } },
  { id: "payslips",    get label() { return tr("Payslips"); } },
  { id: "tax",         get label() { return tr("Tax"); } },
  { id: "expenses",    get label() { return tr("Expenses"); } },
  { id: "documents",   get label() { return tr("Documents"); } },
  { id: "growth",      get label() { return tr("Growth"); } },
  { id: "appraisals",  get label() { return tr("Appraisals"); } },
  { id: "assets",      get label() { return tr("Policies & assets"); } },
  { id: "employment",  get label() { return tr("Employment"); } },
  { id: "requests",    get label() { return tr("Requests"); } },
  { id: "announcements", get label() { return tr("Announcements"); } },
  { id: "hrHelp",      get label() { return tr("HR help"); } },
];

// Not offered to somebody who is excluded from Time Management: nothing is recorded there for them.
const TIME_TABS: ReadonlySet<TabId> = new Set(["attendance", "timesheet", "leave"]);

// "timesheet" is a view inside the Attendance tab (no tab button of its own), but it can still be opened by a link (?tab=timesheet&week=...).
const TAB_ID_LIST: readonly TabId[] = [...TABS.map(t => t.id), "timesheet"];

// Tab-specific parameters that must not outlive their tab, or a later visit to that tab would reopen a stale week / pop-up.
function dropTabExtras(nextTab: TabId) {
  let search = window.location.search;
  if (nextTab !== "timesheet") search = withTabParam(search, "week", null);
  if (nextTab !== "announcements") search = withTabParam(search, "announcement", null);
  window.history.replaceState(null, "", `${window.location.pathname}${search}${window.location.hash}`);
}

export default function EssShellClient({ session: _session, viewAsEmployee }: { session: SessionPayload; viewAsEmployee?: string }) {
  // The tab lives in the address (?tab=attendance) so a refresh stays on it; Home is the default and keeps the address clean.
  const [requestedView, setUrlTab] = useUrlTab<TabId>(TAB_ID_LIST, "home");
  const isTimeExcluded = useIsTimeExcluded();
  const tab: TabId = isTimeExcluded && TIME_TABS.has(requestedView) ? "home" : requestedView;
  function setTab(next: TabId) {
    setUrlTab(next);
    dropTabExtras(next);
  }
  // Set while rendering, before any child fetches: effects run children-first, so an effect here would be too late.
  // Only in the browser — module state on the server would be shared between requests.
  if (typeof window !== "undefined") setViewAsEmployee(viewAsEmployee ?? null);
  // Re-set in an effect too (development runs effects twice, which would otherwise clear it), and cleared on leaving
  // so no other page keeps asking as this employee.
  useEffect(() => {
    setViewAsEmployee(viewAsEmployee ?? null);
    return () => setViewAsEmployee(null);
  }, [viewAsEmployee]);
  const { data: status, refetch: refetchStatus } = useAttendanceStatus();

  // Deep links (e.g. the top-nav avatar chip's "?tab=profile", or a bell
  // notification's "?tab=announcements&announcement=12") land straight on the
  // intended tab instead of always resetting to Home. Reads the router's search
  // params, so a link followed while already on this page switches tabs too.
  const searchParams = useSearchParams();
  const requestedTab = searchParams.get("tab");
  const requestedWeek = searchParams.get("week");
  const [timesheetWeek, setTimesheetWeek] = useState(() => currentMonday());
  const requestedAnnouncement = Number(searchParams.get("announcement"));
  const linkedAnnouncementId = Number.isInteger(requestedAnnouncement) && requestedAnnouncement > 0 ? requestedAnnouncement : null;
  useEffect(() => {
    if (requestedTab === "timesheet" && isIsoDate(requestedWeek)) setTimesheetWeek(mondayOf(requestedWeek));
  }, [requestedTab, requestedWeek]);

  function openTimesheet(week: string) {
    goToWeek(week);
    setTab("timesheet");
  }
  // The week is kept in the address too, so a refresh on the timesheet shows the same week.
  function goToWeek(week: string) {
    setTimesheetWeek(week);
    const search = withTabParam(window.location.search, "week", week);
    window.history.replaceState(null, "", `${window.location.pathname}${search}${window.location.hash}`);
  }

  return (
    <div className="ess-shell">
      {viewAsEmployee && <ViewAsStrip />}
      {/* The welcome banner scrolls away with the page. Only the slim tab bar stays fixed, so a tall block never covers the cards under it. */}
      <HomeBanner status={status} onPunchSuccess={refetchStatus} isReadOnly={!!viewAsEmployee} isTimeExcluded={isTimeExcluded} />
      <div className="ess-sticky">
        <nav className="ess-tabs" aria-label={tr("Employee Self Service")}>
          {TABS.filter(item => !isTimeExcluded || !TIME_TABS.has(item.id)).map(t => (
            <button
              key={t.id}
              type="button"
              className={`ess-tab${tab === t.id || (t.id === "attendance" && tab === "timesheet") ? " on" : ""}`}
              onClick={() => setTab(t.id)}
              suppressHydrationWarning
            >
              {t.label}
            </button>
          ))}
        </nav>
      </div>

      {tab === "home"       && <HomeTab onNavigate={setTab} status={status} isReadOnly={!!viewAsEmployee} isTimeExcluded={isTimeExcluded} />}
      {tab === "profile"    && <ProfileSummaryTab />}
      {tab === "attendance" && <EssAttendanceTab isReadOnly={!!viewAsEmployee} onViewAllRequests={() => setTab("requests")} onOpenTimesheet={openTimesheet} />}
      {tab === "timesheet"  && <EssTimesheetTab week={timesheetWeek} isReadOnly={!!viewAsEmployee} onGoToWeek={goToWeek} onBack={() => setTab("attendance")} />}
      {tab === "leave"      && <LeavePageClient />}
      {tab === "payslips"   && <EssPayslipsTab onNavigateToTax={() => setTab("tax")} />}
      {tab === "tax"        && <TaxTab onNavigateToDocuments={() => setTab("documents")} />}
      {tab === "expenses"   && <ExpensesTab />}
      {tab === "documents"  && <MyDocumentsTab />}
      {tab === "growth"     && <GrowthTab onNavigateToAppraisals={() => setTab("appraisals")} />}
      {tab === "appraisals" && <AppraisalsTab />}
      {tab === "assets"     && <PoliciesAssetsTab />}
      {tab === "employment" && <EmploymentTab onNavigateToDocuments={() => setTab("documents")} />}
      {tab === "requests"   && <EssRequestsTab isReadOnly={!!viewAsEmployee} />}
      {tab === "announcements" && <EssAnnouncementsTab openAnnouncementId={linkedAnnouncementId} />}
      {tab === "hrHelp"     && <HrHelpTab />}

      <div className="ess-footer-note">
        {viewAsEmployee
          ? tr("You are viewing this workspace read-only. Nothing you do here is saved.")
          : tr("Requests are recorded against your employee record and routed to the approver shown on each one.")}
      </div>
    </div>
  );
}
