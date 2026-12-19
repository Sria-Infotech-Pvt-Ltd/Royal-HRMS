from django.urls import path

from apps.auto_attendance.views import admin_branch_views as admin_branch, admin_views as admin, device_views as device, employee_views as employee, ingest_views, live_views as live, rules_views, consent_views, push_views, attestation_views

urlpatterns = [
    # device authorization
    path('device/challenge/', device.EmployeeChallengeView.as_view(), name='auto-device-challenge'),
    path('device/enroll/', device.EnrollView.as_view(), name='auto-device-enroll'),
    path('device/reauthorize/', device.ReauthorizeView.as_view(), name='auto-device-reauthorize'),
    path('device/request-code/', device.RequestPhoneCodeView.as_view(), name='auto-device-request-code'),
    path('device/status/', device.DeviceStatusView.as_view(), name='auto-device-status'),
    path('device/token/challenge/', device.NativeChallengeView.as_view(), name='auto-device-token-challenge'),
    path('device/token/', device.DeviceTokenView.as_view(), name='auto-device-token'),
    # evidence ingestion (device token only)
    path('events/ingest/', ingest_views.IngestView.as_view(), name='auto-events-ingest'),
    # employee
    path('config/', employee.ConfigView.as_view(), name='auto-config'),
    path('daily/activate/', employee.ActivateView.as_view(), name='auto-daily-activate'),
    path('today/', employee.TodayView.as_view(), name='auto-today'),
    path('timeline/', employee.TimelineView.as_view(), name='auto-timeline'),
    path('summaries/', employee.SummariesView.as_view(), name='auto-summaries'),
    path('recovery/', employee.RecoveryView.as_view(), name='auto-recovery'),
    path('recovery/approvals/', employee.RecoveryApprovalsView.as_view(), name='auto-recovery-approvals'),
    path('recovery/<uuid:request_id>/cancel/', employee.RecoveryCancelView.as_view(), name='auto-recovery-cancel'),
    path('recovery/<uuid:request_id>/decision/', employee.RecoveryDecisionView.as_view(), name='auto-recovery-decision'),
    # administration
    path('admin/settings/', admin.AdminSettingsView.as_view(), name='auto-admin-settings'),
    path('admin/pending/', admin.AdminPendingView.as_view(), name='auto-admin-pending'),
    path('admin/employees/', admin.AdminEmployeesView.as_view(), name='auto-admin-employees'),
    path('admin/branches/', admin_branch.AdminBranchesView.as_view(), name='auto-admin-branches'),
    path('admin/branches/<int:branch_id>/employees/', admin_branch.AdminBranchEmployeesView.as_view(), name='auto-admin-branch-employees'),
    path('admin/branches/<int:branch_id>/eligibility/bulk/', admin_branch.AdminBranchBulkEligibilityView.as_view(), name='auto-admin-branch-bulk'),
    path('admin/employees/<uuid:employee_id>/eligibility/', admin.AdminEligibilityView.as_view(), name='auto-admin-eligibility'),
    path('admin/employees/<uuid:employee_id>/device/', admin.AdminDeviceView.as_view(), name='auto-admin-device'),
    path('admin/employees/<uuid:employee_id>/device/open-enrollment/', admin.AdminOpenEnrollmentView.as_view(), name='auto-admin-open-enrollment'),
    path('admin/employees/<uuid:employee_id>/device/revoke/', admin.AdminRevokeView.as_view(), name='auto-admin-revoke'),
    path('admin/employees/<uuid:employee_id>/summaries/', admin.AdminSummariesView.as_view(), name='auto-admin-summaries'),
    path('admin/employees/<uuid:employee_id>/evidence/', admin.AdminEvidenceView.as_view(), name='auto-admin-evidence'),
    path('admin/employees/<uuid:employee_id>/corrections/', admin.AdminDirectCorrectionView.as_view(), name='auto-admin-direct-correction'),
    path('admin/employees/<uuid:employee_id>/rejections/', admin.AdminRejectionsView.as_view(), name='auto-admin-rejections'),
    path('admin/corrections/<uuid:correction_id>/reverse/', admin.AdminReverseCorrectionView.as_view(), name='auto-admin-correction-reverse'),
    # LIVE mode administration (switches are all-branch managers only)
    path('push/token/', push_views.PushTokenView.as_view(), name='auto-push-token'),
    path('admin/attestation/', attestation_views.AdminAttestationView.as_view(), name='auto-admin-attestation'),
    path('admin/push/', push_views.AdminPushView.as_view(), name='auto-admin-push'),
    path('consent/', consent_views.ConsentView.as_view(), name='auto-consent'),
    path('consent/withdraw/', consent_views.ConsentWithdrawView.as_view(), name='auto-consent-withdraw'),
    path('admin/consent/', consent_views.AdminConsentView.as_view(), name='auto-admin-consent'),
    path('admin/retention/', consent_views.AdminRetentionView.as_view(), name='auto-admin-retention'),
    path('admin/rules/', rules_views.RulesView.as_view(), name='auto-rules'),
    path('admin/live/settings/', live.LiveSettingsView.as_view(), name='auto-live-settings'),
    path('admin/live/pilot/', live.LivePilotView.as_view(), name='auto-live-pilot'),
    path('admin/live/drift/', live.LiveDriftView.as_view(), name='auto-live-drift'),
    path('admin/live/parity/', live.LiveParityView.as_view(), name='auto-live-parity'),
    path('admin/live/held/', live.LiveHeldView.as_view(), name='auto-live-held'),
    path('admin/live/written/', live.LiveWrittenView.as_view(), name='auto-live-written'),
    path('admin/live/stop/', live.LiveStopView.as_view(), name='auto-live-stop'),
    path('admin/employees/<uuid:employee_id>/live-mode/', live.LiveEmployeeModeView.as_view(), name='auto-live-employee-mode'),
]
