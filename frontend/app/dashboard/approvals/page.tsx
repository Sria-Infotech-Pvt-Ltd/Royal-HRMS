"use client";

import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { usePermission, useAnyPermission } from "@/hooks/usePermission";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import TeamApprovalsSection from "./_components/TeamApprovalsSection";
import AttendanceApprovalTab from "./_components/AttendanceApprovalTab";
import PayrollCommitteeTab from "./_components/PayrollCommitteeTab";
import PayslipQueriesTab from "./_components/PayslipQueriesTab";
import FaceRegistrationApprovalsTab from "./_components/FaceRegistrationApprovalsTab";
import PersonnelActionsTab from "./_components/PersonnelActionsTab";
import TimesheetApprovalsTab from "./_components/TimesheetApprovalsTab";
import MyApprovalsOverview from "./_components/MyApprovalsOverview";
import PositionChangeWorkspace from "@/app/dashboard/position-changes/_components/PositionChangeWorkspace";
import ApproverWorkspace from "@/app/dashboard/performance/_components/ApproverWorkspace";
import { isUnrestrictedUser } from "@/lib/auth";
import { APPROVAL_SECTION_KEYS, approvalSectionsFor, sectionFromLink, type ApprovalSectionKey } from "@/lib/approvalSections";
import { useUrlTab } from "@/hooks/useUrlTab";
import { parseApprovalsLink, type ApprovalLinkFilters } from "@/lib/approvalLink";
import { useT } from "@/hooks/useI18n";

type Section = ApprovalSectionKey;

export default function ApprovalsPage() {
  const t = useT();
  const user = useCurrentUser();
  // The open tab lives in the address (?section=timesheets), so a refresh stays on it; the overview is the default.
  const [section, setSection] = useUrlTab<Section>(APPROVAL_SECTION_KEYS, "overview", "section");
  // A My Approvals row for one request type (Leave, Work from home, …) opens Team Approvals already on that type's tab.
  // The tab bar opens a tab as it always did (null: a link's filters, else All Requests).
  const [openedFilters, setOpenedFilters] = useState<ApprovalLinkFilters | null>(null);
  function openSection(next: Section, filters?: ApprovalLinkFilters) {
    setOpenedFilters(filters ?? null);
    setSection(next);
  }
  const canApprove      = useAnyPermission("leave.approve", "expenses.approve", "attendance.create", "separation.approve");
  const canApproveFace  = usePermission("facial_recognition.approve");
  // The payroll committee's review of calculated payrolls (the server lists only the cycles in this person's scope).
  const canReviewPayroll = usePermission("payroll.committee_approve");
  // employees.approve = HR step, payroll.edit = Payroll Admin step, employees.raise_action =
  // a manager following the requests they raised. The server decides who may act on what.
  const canSeePersonnel = useAnyPermission("employees.approve", "payroll.edit", "employees.raise_action");
  const hasPayrollEdit  = usePermission("payroll.edit");
  // The same people the pages of these two workflows admit (lib/routeAccess.ts); the server lists only what is theirs.
  const canSeePositionChanges = useAnyPermission("employees.view", "employees.approve", "settings.edit");
  const canApproveAppraisals = useAnyPermission("employees.approve", "payroll.committee_approve", "payroll.edit");
  // Employees' payslip queries: branch HR / branch admins answer their own branch's (payroll.query_respond), payroll admins all
  // in their scope. The server lists only the queries this person may answer.
  const holdsQueryRespond = usePermission("payroll.query_respond");
  const canAnswerPayslipQueries = holdsQueryRespond || hasPayrollEdit || user?.is_superuser === true;
  // The HR Help queue: people who answer tickets, and full-access users (superuser / settings.edit) who see everything.
  const holdsHrHelpRespond = usePermission("hr_help.respond");
  const canRespondHrHelp = holdsHrHelpRespond || isUnrestrictedUser(user);
  // Managers, superusers, and anyone with payroll.edit (payroll admins) get this tab — it's the only place attendance-cycle
  // sign-off lives now that Leave Management no longer has its own "Attendance Approvals" tab. It is payroll.edit, not
  // payroll.view, because that is what the server requires (payroll/views/attendance_approval.py HR_PERMISSION): someone
  // with payroll.view only used to see the tab and then be told "Access denied". Branch HR holding payroll.attendance_signoff
  // get it too, for the final (L2) sign-off on their own branch's cycles (backend apps/payroll/signoff.py can_hr_sign_off).
  const holdsHrSignoff = usePermission("payroll.attendance_signoff");
  const holdsAttendanceAccess =
    user?.can_manage_team === true ||
    user?.is_superuser === true ||
    hasPayrollEdit ||
    holdsHrSignoff;
  // A cycle asks every reporting manager of a payroll-eligible employee to sign off, even one whose seat is not a team-manager
  // seat (they get the email and the reminders). The server lists only this person's own assignments, so ask it.
  const { data: assignedSignoffs } = useFetch<unknown[]>(user && !holdsAttendanceAccess ? API.payroll.pendingApprovalCycles : null);
  const canApproveAttendance = holdsAttendanceAccess || (assignedSignoffs?.length ?? 0) > 0;

  // Timesheets: the assigned approver is usually the reporting manager (a team seat), or HR (leave.approve is what the HR
  // fallback is found by; timesheet.approve is the explicit grant). The server lists only the sheets this person may decide.
  const holdsTimesheetApprove = useAnyPermission("timesheet.approve", "leave.approve");
  const canApproveTimesheets = user?.can_manage_team === true || user?.is_superuser === true || holdsTimesheetApprove;

  const sections = useMemo(
    () => approvalSectionsFor({
      canApprove, canApproveAttendance, canApproveTimesheets, canSeePersonnel, canApproveFace, canRespondHrHelp, canReviewPayroll,
      canAnswerPayslipQueries, canSeePositionChanges, canApproveAppraisals,
    }),
    [canApprove, canApproveAttendance, canApproveTimesheets, canApproveFace, canSeePersonnel, canRespondHrHelp, canReviewPayroll,
      canAnswerPayslipQueries, canSeePositionChanges, canApproveAppraisals],
  );

  useEffect(() => {
    if (sections.length > 0 && !sections.some(s => s.key === section)) {
      setSection(sections[0].key);
    }
  }, [section, sections, setSection]);

  // A link such as a timesheet bell notice opens a named tab (?section=timesheets), once this person's tabs are known.
  const linkParams = useSearchParams();
  const linkedSection = linkParams.get("section");
  const linkedFilters = useMemo(() => parseApprovalsLink(linkParams), [linkParams]);
  useEffect(() => {
    const wanted = sectionFromLink(linkedSection, sections);
    if (wanted) setSection(wanted);
  }, [linkedSection, sections, setSection]);
  // ?section=hr_requests (the bell notice, the dashboard row) opens the overview with the HR requests queue already showing.
  const opensHrRequests = linkedSection === "hr_requests" && canRespondHrHelp;
  useEffect(() => {
    if (opensHrRequests) setSection("overview");
  }, [opensHrRequests, setSection]);

  return (
    <div>
      <div className="tabs">
        {sections.map(s => (
          <button
            key={s.key}
            suppressHydrationWarning
            onClick={() => openSection(s.key)}
            className={`tab${section === s.key ? " active" : ""}`}
          >
            <i className={`ti ${s.icon}`} style={{ marginRight: 5 }} />
            {t(s.label)}
          </button>
        ))}
      </div>

      {section === "overview" && (
        <MyApprovalsOverview
          canApprove={canApprove} canApproveAttendance={canApproveAttendance} canApproveTimesheets={canApproveTimesheets}
          canSeePersonnel={canSeePersonnel} canApproveFace={canApproveFace} canRespondHrHelp={canRespondHrHelp}
          canSeePositionChanges={canSeePositionChanges} canApproveAppraisals={canApproveAppraisals}
          openHrRequestsInitially={opensHrRequests} onOpen={openSection}
        />
      )}
      {section === "timesheets"        && canApproveTimesheets && <TimesheetApprovalsTab />}
      {section === "approvals"         && canApprove           && <TeamApprovalsSection initialFilters={openedFilters ?? linkedFilters} />}
      {section === "attendance"        && canApproveAttendance && <div className="settings-card"><AttendanceApprovalTab /></div>}
      {section === "payroll_committee" && canReviewPayroll     && <div className="settings-card"><PayrollCommitteeTab /></div>}
      {section === "payslip_queries"   && canAnswerPayslipQueries && <PayslipQueriesTab />}
      {section === "personnel"         && canSeePersonnel      && <PersonnelActionsTab />}
      {section === "position_changes"  && canSeePositionChanges && <PositionChangeWorkspace />}
      {section === "appraisals"        && canApproveAppraisals && <ApproverWorkspace />}
      {section === "face_registration" && canApproveFace        && <div className="settings-card"><FaceRegistrationApprovalsTab /></div>}
    </div>
  );
}
