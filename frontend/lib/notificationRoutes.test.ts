import { describe, expect, it } from "vitest"
import { MODULE_ROUTES, notificationRoute } from "./notificationRoutes"

describe("notificationRoute", () => {
  it("opens the employee a joining notice is about", () => {
    expect(notificationRoute({ module: "system", reference_id: "employee:10000009" })).toBe("/dashboard/employees/10000009")
  })
  it("opens the dashboard for your own welcome notice", () => {
    expect(notificationRoute({ module: "system", reference_id: "profile" })).toBe("/dashboard")
  })
  it("escapes the employee id", () => {
    expect(notificationRoute({ module: "system", reference_id: "employee:A/B" })).toBe("/dashboard/employees/A%2FB")
  })
  it("sends other system notices, and malformed references, to the dashboard", () => {
    expect(notificationRoute({ module: "system", reference_id: "" })).toBe("/dashboard")
    expect(notificationRoute({ module: "system", reference_id: "employee:" })).toBe("/dashboard")
    expect(notificationRoute({ module: "system", reference_id: "whatever" })).toBe("/dashboard")
  })
  it("opens the employee's own appraisal, and the Performance page for whoever must act on one", () => {
    expect(notificationRoute({ module: "performance", reference_id: "abc" })).toBe("/dashboard/ess?tab=appraisals")
    expect(notificationRoute({ module: "performance", reference_id: "abc", is_for_approver: true })).toBe("/dashboard/performance")
  })
  it("keeps every other module on its fixed page, ignoring the reference", () => {
    expect(notificationRoute({ module: "leave", reference_id: "employee:1" })).toBe("/dashboard/ess?tab=leave")
    expect(notificationRoute({ module: "payroll", reference_id: "" })).toBe(MODULE_ROUTES.payroll)
  })
  it("opens Approvals > Payslip Queries for a new payslip query, and the employee's own payslips for theirs", () => {
    expect(notificationRoute({ module: "payroll", reference_id: "payslip-query:abc", notification_type: "payslip_query_raised", is_for_approver: true }))
      .toBe("/dashboard/approvals?section=payslip_queries")
    expect(notificationRoute({ module: "payroll", reference_id: "payslip:abc", notification_type: "payslip_ready", is_for_approver: false }))
      .toBe(MODULE_ROUTES.payroll)
    expect(notificationRoute({ module: "payroll", reference_id: "payslip:abc", notification_type: "payslip_query_answered", is_for_approver: false }))
      .toBe(MODULE_ROUTES.payroll)
  })
  it("opens the announcement a notification is about in the employee workspace", () => {
    expect(notificationRoute({ module: "announcement", reference_id: "12" })).toBe("/dashboard/ess?tab=announcements&announcement=12")
  })
  it("opens the Announcements tab when the reference is not an announcement id", () => {
    expect(notificationRoute({ module: "announcement", reference_id: "x" })).toBe("/dashboard/ess?tab=announcements")
    expect(notificationRoute({ module: "announcement", reference_id: "" })).toBe("/dashboard/ess?tab=announcements")
  })
  it("opens the Employment tab, not My Profile, for confirmation and promotion notices", () => {
    expect(notificationRoute({ module: "confirmation", reference_id: "abc" })).toBe("/dashboard/ess?tab=employment")
    expect(notificationRoute({ module: "promotion", reference_id: "abc" })).toBe("/dashboard/ess?tab=employment")
  })
  it("opens the position change request itself for HR and the manager, and the Employment tab for the employee", () => {
    const id = "7b0f5c3e-1111-4222-8333-444455556666"
    expect(notificationRoute({ module: "position_change", notification_type: "position_change_request", reference_id: id })).toBe(`/dashboard/position-changes?request=${id}`)
    expect(notificationRoute({ module: "position_change", notification_type: "position_changed", reference_id: id })).toBe("/dashboard/ess?tab=employment")
  })
  it("opens the HR Help queue for a new HR Help ticket notice", () => {
    expect(notificationRoute({ module: "system", reference_id: "hr-help" })).toBe("/dashboard/approvals?section=hr_requests")
  })
  it("opens My Profile for the decision on your own profile correction", () => {
    expect(notificationRoute({ module: "system", reference_id: "profile-change" })).toBe("/dashboard/ess?tab=profile")
  })
  it("falls back for a module the app does not know", () => {
    expect(notificationRoute({ module: "brand_new" as never, reference_id: "" })).toBe("/dashboard")
  })
})

describe("notificationRoute: timesheet notices", () => {
  const SHEET = "2026-11-09:7b0f5c3e-1111-4222-8333-444455556666"
  it("takes an approver to Approvals > Timesheets when a timesheet is submitted for them", () => {
    expect(notificationRoute({ module: "timesheet", notification_type: "timesheet_submitted", reference_id: SHEET })).toBe("/dashboard/approvals?section=timesheets")
  })
  it("takes an approver to Approvals > Timesheets from the Monday reminder", () => {
    expect(notificationRoute({ module: "timesheet", notification_type: "timesheet_reminder", reference_id: "approver-day:2026-11-16" })).toBe("/dashboard/approvals?section=timesheets")
  })
  it("opens that week's timesheet in My Workspace when your own sheet is approved or sent back", () => {
    for (const type of ["timesheet_approved", "timesheet_returned"]) {
      expect(notificationRoute({ module: "timesheet", notification_type: type, reference_id: SHEET })).toBe("/dashboard/ess?tab=timesheet&week=2026-11-09")
    }
  })
  it("opens that week from the Friday reminder", () => {
    expect(notificationRoute({ module: "timesheet", notification_type: "timesheet_reminder", reference_id: "employee-week:2026-11-09" })).toBe("/dashboard/ess?tab=timesheet&week=2026-11-09")
  })
  it("still opens the timesheet view (this week) when the reference has no week, and never the bare dashboard", () => {
    expect(notificationRoute({ module: "timesheet", notification_type: "timesheet_approved", reference_id: "" })).toBe(MODULE_ROUTES.timesheet)
    expect(notificationRoute({ module: "timesheet", reference_id: "garbage" })).toBe("/dashboard/ess?tab=timesheet")
  })
  it("treats an older notice without a type as the employee's own sheet", () => {
    expect(notificationRoute({ module: "timesheet", reference_id: SHEET })).toBe("/dashboard/ess?tab=timesheet&week=2026-11-09")
  })
})

describe("notificationRoute: the current screens, never the old standalone pages", () => {
  const OLD_PAGES = ["/dashboard/leave", "/dashboard/my-attendance", "/dashboard/my-requests", "/dashboard/my-payslip", "/dashboard/work-from-home"]
  const MODULES = Object.keys(MODULE_ROUTES) as (keyof typeof MODULE_ROUTES)[]

  it("opens My Workspace for a notice about your own request", () => {
    expect(notificationRoute({ module: "leave", notification_type: "leave_hr_approved", reference_id: "5" })).toBe("/dashboard/ess?tab=leave")
    expect(notificationRoute({ module: "regularization", notification_type: "regularization", reference_id: "5" })).toBe("/dashboard/ess?tab=attendance")
    expect(notificationRoute({ module: "expense", notification_type: "expense_status", reference_id: "5" })).toBe("/dashboard/ess?tab=expenses")
    expect(notificationRoute({ module: "payroll", reference_id: "" })).toBe("/dashboard/ess?tab=payslips")
  })

  it("opens Approvals > Attendance Approval for a payroll sign-off request or reminder, never the person's own payslips", () => {
    const signoff = { module: "payroll", notification_type: "payroll_approval", reference_id: "cycle-1" } as const
    expect(notificationRoute({ ...signoff, is_for_approver: true })).toBe("/dashboard/approvals?section=attendance")
    // Sent before these notices were flagged for the approver: still the sign-off screen.
    expect(notificationRoute({ ...signoff, is_for_approver: false })).toBe("/dashboard/approvals?section=attendance")
  })

  it("opens Approvals > Payroll Committee for a payroll to review, and the payroll page for the committee's decision", () => {
    const committee = { module: "payroll", notification_type: "payroll_approval" } as const
    expect(notificationRoute({ ...committee, reference_id: "committee:cycle-1", is_for_approver: true }))
      .toBe("/dashboard/approvals?section=payroll_committee")
    expect(notificationRoute({ ...committee, reference_id: "committee-decision:cycle-1", is_for_approver: false }))
      .toBe("/dashboard/payroll")
  })

  it("opens the approvals screens for a request that is waiting for the approver (an admin or manager)", () => {
    const forApprover = { notification_type: "leave_applied", reference_id: "5", is_for_approver: true } as const
    expect(notificationRoute({ module: "leave", ...forApprover })).toBe("/dashboard/approvals?section=approvals")
    expect(notificationRoute({ module: "expense", ...forApprover })).toBe("/dashboard/approvals?section=approvals")
    expect(notificationRoute({ module: "regularization", ...forApprover })).toBe("/dashboard/attendance?tab=corrections")
    expect(notificationRoute({ module: "facial_recognition", ...forApprover })).toBe("/dashboard/approvals?section=face_registration")
  })

  it("never sends anyone to an old standalone page, whichever module and whoever the notice is for", () => {
    for (const moduleName of MODULES) {
      for (const is_for_approver of [false, true]) {
        const route = notificationRoute({ module: moduleName, reference_id: "", is_for_approver })
        expect(OLD_PAGES.some(page => route === page || route.startsWith(page + "?")), `${moduleName} (approver: ${is_for_approver}) -> ${route}`).toBe(false)
      }
    }
  })
})

describe("notificationRoute: birthday notices", () => {
  it("the Birthday Today prompt opens the dashboard's wish box for that person", () => {
    expect(notificationRoute({ module: "birthday", reference_id: "birthday:E102" })).toBe("/dashboard?wish=E102")
  })

  it("an older prompt or a received wish just opens the dashboard", () => {
    expect(notificationRoute({ module: "birthday", reference_id: "3f2a9c1e-0000-4000-8000-000000000000" })).toBe("/dashboard")
    expect(notificationRoute({ module: "birthday", reference_id: "wish:2026-12-30" })).toBe("/dashboard")
  })
})
