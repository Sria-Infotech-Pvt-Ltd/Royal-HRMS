
from django.urls import path

from apps.attendance.views_device import DevicePunchPushView
from apps.attendance.views.face_capture_switches import FaceCaptureSwitchesAdminView, FaceCaptureSwitchesView
from apps.attendance.views.requirements import (
    BlockedAttemptsView,
    MyRequirementsView,
    RequirementReportView,
    RequirementSettingsView,
    RequirementWaiverListCreateView,
    RequirementWaiverRevokeView,
    RequirementWaiverDetailView,
)
from apps.attendance.views.face_notice import FaceNoticeAcknowledgeView
from apps.attendance.views.requirements_custom import (
    CustomRequirementDetailView,
    CustomRequirementEmployeesView,
    CustomRequirementListCreateView,
    CustomRequirementOptionsView,
    RequirementConfirmView,
)
from apps.attendance.views.timesheets import (
    MyTimesheetSubmitView,
    MyTimesheetView,
    MyTimesheetWeekView,
    TeamMissingTimesheetsView,
    TeamTimesheetListView,
    TimesheetApproveView,
    TimesheetDetailView,
    TimesheetReturnView,
    TimesheetUnlockView,
)
from apps.attendance.views import (
    AbsenceAlertPolicyDetailView,
    AbsenceAlertPolicyListCreateView,
    AttendanceCalendarView,
    AttendanceCorrectionView,
    AttendanceGeofenceCheckView,
    AttendancePunchView,
    AttendanceSettingsAPIView,
    AttendanceStatsView,
    AttendanceSummaryView,
    MyCorrectionsListView,
    LateMarkLOPPolicyDetailView,
    LateMarkLOPPolicyListCreateView,
    OvertimePolicyDetailView,
    OvertimePolicyListCreateView,
    PunchRulesPolicyDetailView,
    PunchRulesPolicyListCreateView,
    RecentPunchesView,
    TodayAttendanceView,
    MyShiftView,
    MyWeeklyTimesheetView,
    WeeklyDayPolicyDetailView,
    WeeklyDayPolicyListCreateView,
    WorkingHoursPolicyDetailView,
    WorkingHoursPolicyListCreateView,
    # HR Management
    HRAttendanceDashboardView,
    HRAttendanceListView,
    HRAttendanceDetailView,
    HROvertimeListView,
    HROvertimeCreateView,
    HRInvalidPunchesView,
    HRUnpunchesView,
    HRAttendanceImportView,
    HRAttendanceImportSampleView,
    HRAttendanceImportStatusView,
    HRAttendanceExportView,
    HRAttendanceReprocessView,
    HRCorrectionListView,
    HRCorrectionReviewView,
    HREmployeeMonthView,
    HRAttendanceCreateView,
    WeeklyOffAssignmentListView,
    WeeklyOffAssignmentBulkView,
    WeeklyOffAssignmentHistoryView,
    # Audit + Invalid Punch Actions
    HRAttendanceAuditView,
    HRInvalidPunchAssignView,
    HRInvalidPunchDiscardView,
    HRInvalidPunchConvertView,
    # Face Registration
    FaceRegistrationSubmitView,
    FaceRegistrationMyStatusView,
    FaceRegistrationPendingListView,
    FaceRegistrationReviewView,
    FaceVerificationStatusView,
    FaceRegistrationEmployeePickerView,
    FaceRegistrationEmployeeStatusView,
    FaceRegistrationHRRegisterView,
    FaceCaptureTelemetryView,
    FaceChallengeView,
    FaceSignalsView,
    FaceAnomalyListView,
    FaceTemplateListView,
    FaceTemplateDeactivateView,
)

urlpatterns = [
    # Working Hours Policies
    path('working-hours/',           WorkingHoursPolicyListCreateView.as_view(), name='working-hours-list'),
    path('working-hours/<uuid:pk>/', WorkingHoursPolicyDetailView.as_view(),     name='working-hours-detail'),

    # Weekly Day Policies
    path('weekly-days/',           WeeklyDayPolicyListCreateView.as_view(), name='weekly-days-list'),
    path('weekly-days/<uuid:pk>/', WeeklyDayPolicyDetailView.as_view(),     name='weekly-days-detail'),

    # Punch Rules Policies
    path('punch-rules/',           PunchRulesPolicyListCreateView.as_view(), name='punch-rules-list'),
    path('punch-rules/<uuid:pk>/', PunchRulesPolicyDetailView.as_view(),     name='punch-rules-detail'),

    # Overtime Policies
    path('overtime-rules/',           OvertimePolicyListCreateView.as_view(), name='overtime-rules-list'),
    path('overtime-rules/<uuid:pk>/', OvertimePolicyDetailView.as_view(),     name='overtime-rules-detail'),

    # Late Mark & LOP Policies
    path('late-mark-lop/',           LateMarkLOPPolicyListCreateView.as_view(), name='late-mark-lop-list'),
    path('late-mark-lop/<uuid:pk>/', LateMarkLOPPolicyDetailView.as_view(),     name='late-mark-lop-detail'),

    # Absence Alert Policies
    path('absence-alert/',           AbsenceAlertPolicyListCreateView.as_view(), name='absence-alert-list'),
    path('absence-alert/<uuid:pk>/', AbsenceAlertPolicyDetailView.as_view(),     name='absence-alert-detail'),

    # Unified Attendance Settings (single-page save)
    path('settings/', AttendanceSettingsAPIView.as_view(), name='attendance-settings'),

    # ── My Attendance ─────────────────────────────────────────────────────────
    path('punch/',      AttendancePunchView.as_view(),    name='attendance-punch'),
    path('geofence-check/', AttendanceGeofenceCheckView.as_view(), name='attendance-geofence-check'),
    path('today/',      TodayAttendanceView.as_view(),    name='attendance-today'),
    path('my-shift/',   MyShiftView.as_view(),            name='attendance-my-shift'),
    path('my-weekly-timesheet/', MyWeeklyTimesheetView.as_view(), name='attendance-my-weekly-timesheet'),
    # Weekly project timesheets (the old my-weekly-timesheet/ above stays for existing clients)
    path('timesheets/my/', MyTimesheetView.as_view(), name='timesheet-my'),
    path('timesheets/my/<str:week>/', MyTimesheetWeekView.as_view(), name='timesheet-my-week'),
    path('timesheets/my/<str:week>/submit/', MyTimesheetSubmitView.as_view(), name='timesheet-my-submit'),
    path('timesheets/team/', TeamTimesheetListView.as_view(), name='timesheet-team'),
    path('timesheets/team/missing/', TeamMissingTimesheetsView.as_view(), name='timesheet-team-missing'),
    path('timesheets/<uuid:pk>/', TimesheetDetailView.as_view(), name='timesheet-detail'),
    path('timesheets/<uuid:pk>/approve/', TimesheetApproveView.as_view(), name='timesheet-approve'),
    path('timesheets/<uuid:pk>/return/', TimesheetReturnView.as_view(), name='timesheet-return'),
    path('timesheets/<uuid:pk>/unlock/', TimesheetUnlockView.as_view(), name='timesheet-unlock'),
    path('stats/',      AttendanceStatsView.as_view(),    name='attendance-stats'),
    path('summary/',    AttendanceSummaryView.as_view(),  name='attendance-summary'),
    path('calendar/',   AttendanceCalendarView.as_view(), name='attendance-calendar'),
    path('recent-punches/', RecentPunchesView.as_view(), name='attendance-recent-punches'),
    path('correction/', AttendanceCorrectionView.as_view(), name='attendance-correction'),
    path('corrections/my/', MyCorrectionsListView.as_view(), name='attendance-corrections-my'),

    # ── HR Attendance Management ───────────────────────────────────────────────
    path('dashboard/',                    HRAttendanceDashboardView.as_view(), name='hr-attendance-dashboard'),
    path('records/',                      HRAttendanceListView.as_view(),      name='hr-attendance-list'),
    path('records/create/',               HRAttendanceCreateView.as_view(),    name='hr-attendance-create'),
    path('records/<uuid:pk>/',            HRAttendanceDetailView.as_view(),    name='hr-attendance-detail'),
    path('overtime/',                     HROvertimeListView.as_view(),        name='hr-overtime-list'),
    path('overtime/create/',              HROvertimeCreateView.as_view(),      name='hr-overtime-create'),
    path('invalid-punches/',              HRInvalidPunchesView.as_view(),      name='hr-invalid-punches'),
    path('un-punches/',                   HRUnpunchesView.as_view(),           name='hr-un-punches'),
    path('import/',                         HRAttendanceImportView.as_view(),         name='hr-attendance-import'),
    path('import/sample/',                  HRAttendanceImportSampleView.as_view(),   name='hr-attendance-import-sample'),
    path('import/<uuid:import_id>/status/', HRAttendanceImportStatusView.as_view(),   name='hr-attendance-import-status'),
    path('export/',                       HRAttendanceExportView.as_view(),    name='hr-attendance-export'),
    path('reprocess/',                    HRAttendanceReprocessView.as_view(), name='hr-attendance-reprocess'),
    path('corrections/',                  HRCorrectionListView.as_view(),      name='hr-corrections-list'),
    path('corrections/<uuid:pk>/review/', HRCorrectionReviewView.as_view(),    name='hr-correction-review'),
    path('employee-calendar/',            HREmployeeMonthView.as_view(),       name='hr-employee-month-calendar'),
    path('weekly-off-assignments/',                      WeeklyOffAssignmentListView.as_view(),    name='weekly-off-assignments-list'),
    path('weekly-off-assignments/bulk/',                  WeeklyOffAssignmentBulkView.as_view(),    name='weekly-off-assignments-bulk'),
    path('weekly-off-assignments/<str:employee_id>/history/', WeeklyOffAssignmentHistoryView.as_view(), name='weekly-off-assignments-history'),

    # ── Audit History ─────────────────────────────────────────────────────────
    path('records/<uuid:pk>/audit/',                    HRAttendanceAuditView.as_view(),         name='hr-attendance-audit'),

    # ── Invalid Punch Actions ─────────────────────────────────────────────────
    path('invalid-punches/<uuid:pk>/assign/',  HRInvalidPunchAssignView.as_view(),  name='hr-invalid-punch-assign'),
    path('invalid-punches/<uuid:pk>/discard/', HRInvalidPunchDiscardView.as_view(), name='hr-invalid-punch-discard'),
    path('invalid-punches/<uuid:pk>/convert/', HRInvalidPunchConvertView.as_view(), name='hr-invalid-punch-convert'),

    # ── Face Registration ─────────────────────────────────────────────────────
    path('face-registration/',                  FaceRegistrationSubmitView.as_view(),      name='face-registration-submit'),
    path('face-registration/me/',               FaceRegistrationMyStatusView.as_view(),    name='face-registration-me'),
    path('face-registration/me/acknowledge-notice/', FaceNoticeAcknowledgeView.as_view(), name='face-registration-acknowledge-notice'),
    path('face-registration/pending/',           FaceRegistrationPendingListView.as_view(), name='face-registration-pending'),
    path('face-registration/<uuid:pk>/review/', FaceRegistrationReviewView.as_view(),      name='face-registration-review'),

    # ── Face Verification — org-wide toggle status (Attendance Settings) ────────
    path('face-verification/status/', FaceVerificationStatusView.as_view(), name='face-verification-status'),

    # ── Face Registration — HR-initiated (register/update on someone's behalf) ─
    path('face-registration/register/',                              FaceRegistrationHRRegisterView.as_view(),    name='face-registration-hr-register'),
    path('face-registration/employees/',                             FaceRegistrationEmployeePickerView.as_view(), name='face-registration-employee-picker'),
    path('face-registration/employees/<uuid:employee_uuid>/status/', FaceRegistrationEmployeeStatusView.as_view(), name='face-registration-employee-status'),

    # ── Face capture telemetry (client-side session summaries, numbers only) ───
    path('face-capture-telemetry/', FaceCaptureTelemetryView.as_view(), name='face-capture-telemetry'),

    # ── Face ID upgrade (Dec 2026): extra references, turn challenge, capture signals, punch patterns ──────
    path('face-challenge/',                           FaceChallengeView.as_view(),          name='face-challenge'),
    path('face-capture-signals/',                     FaceSignalsView.as_view(),            name='face-capture-signals'),
    path('face-capture-switches/',                    FaceCaptureSwitchesView.as_view(),    name='face-capture-switches'),
    path('requirements/my/',                 MyRequirementsView.as_view(),            name='requirements-my'),
    path('requirements/settings/',           RequirementSettingsView.as_view(),       name='requirements-settings'),
    path('requirements/custom/',             CustomRequirementListCreateView.as_view(), name='requirements-custom'),
    path('requirements/custom/employees/',   CustomRequirementEmployeesView.as_view(), name='requirements-custom-employees'),
    path('requirements/custom/options/',     CustomRequirementOptionsView.as_view(),  name='requirements-custom-options'),
    path('requirements/custom/<uuid:pk>/',   CustomRequirementDetailView.as_view(),   name='requirements-custom-detail'),
    path('requirements/<str:key>/confirm/',  RequirementConfirmView.as_view(),        name='requirements-confirm'),
    path('requirements/report/',             RequirementReportView.as_view(),         name='requirements-report'),
    path('requirements/waivers/',            RequirementWaiverListCreateView.as_view(),   name='requirements-waiver-create'),
    path('requirements/waivers/<uuid:pk>/revoke/', RequirementWaiverRevokeView.as_view(), name='requirements-waiver-revoke'),
    path('requirements/waivers/<uuid:pk>/',  RequirementWaiverDetailView.as_view(),   name='requirements-waiver-detail'),
    path('requirements/blocked-attempts/',   BlockedAttemptsView.as_view(),           name='requirements-blocked-attempts'),
    path('face-capture-switches/admin/',              FaceCaptureSwitchesAdminView.as_view(), name='face-capture-switches-admin'),
    path('face-anomalies/',                           FaceAnomalyListView.as_view(),        name='face-anomalies'),
    path('face-templates/',                           FaceTemplateListView.as_view(),       name='face-template-list'),
    path('face-templates/<uuid:pk>/deactivate/',      FaceTemplateDeactivateView.as_view(), name='face-template-deactivate'),

    # ── Phase 6B Task E.3 — device punch push ──────────────────────────────
    path('devices/push/', DevicePunchPushView.as_view(), name='attendance-device-push'),
]
