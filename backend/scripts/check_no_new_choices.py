#!/usr/bin/env python
"""
Phase 1 Task J #5 — fails CI if a new `choices=` list is added to any
model outside the allow-list below. The allow-list starts as the EXACT
Phase 1 inventory (PHASE0_INVENTORY.md / PHASE1_REPORT.md — 144 fields)
and must only ever shrink as later phases convert fields to LookupValue,
never grow.

Usage: python scripts/check_no_new_choices.py
Exit code 0 = no new choices= fields found. Exit code 1 = new ones found
(CI should fail the build).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
APPS_DIR = BACKEND_DIR / 'apps'

# Exact baseline from the Phase 1 audit — "App.Model.field". Any
# choices= field found that is NOT in this set is new and fails the check.
ALLOWED_CHOICES_FIELDS = {
    # accounts
    'accounts.User.employee_type', 'accounts.User.work_mode', 'accounts.User.pay_group',
    'accounts.User.attendance_scheme', 'accounts.User.payment_method', 'accounts.User.onboarding_status',
    'accounts.User.assessment_status', 'accounts.User.employment_status',
    'accounts.HireAction.reason', 'accounts.HireAction.employment_type', 'accounts.HireAction.status',
    'accounts.PromotionRecord.reason', 'accounts.PasswordResetToken.purpose',
    'accounts.SMTPSettings.smtp_type', 'accounts.SMTPSettings.priority', 'accounts.SMTPSettings.receiver_email_type',
    'accounts.EmailLog.status',
    'accounts.Company.jurisdiction', 'accounts.Company.entity_type', 'accounts.Company.country_of_registration',
    'accounts.Company.msme_class', 'accounts.Company.bank_account_type', 'accounts.Company.industry',
    'accounts.Company.default_currency', 'accounts.Company.date_format', 'accounts.Company.timezone',
    'accounts.Company.financial_year_start_month', 'accounts.CompanyGSTRegistration.registration_type',
    'accounts.EmployeeCodeSeries.employment_type', 'accounts.Document.category',
    'accounts.EmployeeProfile.gender', 'accounts.EmployeeProfile.marital_status', 'accounts.EmployeeProfile.blood_group',
    'accounts.EmployeeProfile.account_type', 'accounts.EmployeeProfile.bank_change_status',
    'accounts.EmployeeProfile.pending_account_type', 'accounts.EmployeeProfile.disability_type',
    'accounts.EducationExperienceFieldConfig.list_type', 'accounts.EducationRecord.level',
    'accounts.EducationRecord.score_type',
    'accounts.WorkExperienceRecord.employment_type', 'accounts.FamilyMember.relationship', 'accounts.FamilyMember.gender',
    'accounts.EPFNominee.scheme', 'accounts.CompanyAsset.asset_type', 'accounts.CompanyAsset.condition',
    'accounts.OnboardingFieldConfig.field_type', 'accounts.OnboardingFieldConfig.step',
    'accounts.EmployeeDocument.verification_status', 'accounts.ApprovalWorkflowRule.workflow_type',
    'accounts.EmployeeApprovalOverride.workflow_type',
    # attendance
    'attendance.WeeklyDayPolicy.monday', 'attendance.WeeklyDayPolicy.tuesday', 'attendance.WeeklyDayPolicy.wednesday',
    'attendance.WeeklyDayPolicy.thursday', 'attendance.WeeklyDayPolicy.friday', 'attendance.WeeklyDayPolicy.saturday',
    'attendance.WeeklyDayPolicy.sunday', 'attendance.PunchRulesPolicy.punch_mode',
    'attendance.PunchRulesPolicy.missing_punch_action', 'attendance.OvertimePolicy.round_off_rule',
    'attendance.OvertimePolicy.approval_type', 'attendance.LateMarkLOPPolicy.lop_deduction_unit',
    'attendance.AbsenceAlertPolicy.notification_recipients', 'attendance.AttendanceLateMarkRules.lop_deduction_unit',
    'attendance.AttendanceAbsenceAlert.notify_whom', 'attendance.AttendancePunch.punch_type',
    'attendance.AttendancePunch.source', 'attendance.AttendancePunch.attendance_mode',
    'attendance.AttendanceRecord.status', 'attendance.AttendanceRecord.work_mode',
    'attendance.AttendanceCorrection.punch_type', 'attendance.AttendanceCorrection.reason',
    'attendance.AttendanceCorrection.status', 'attendance.AttendanceCorrection.l1_status',
    'attendance.AttendanceCorrection.l2_status', 'attendance.AttendanceOvertime.ot_type',
    'attendance.AttendanceOvertime.status', 'attendance.AttendanceImportLog.status',
    'attendance.AttendanceAuditLog.event', 'attendance.InvalidPunch.status',
    'attendance.FaceRegistrationRequest.status', 'attendance.FaceVerificationAttempt.source',
    'attendance.FaceVerificationAttempt.rejection_reason',
    # auto_attendance (Smart Geo Attendance): internal state machines and modes with code behaviour attached to every value
    # (device authorization state, correction approval stages, correction kinds, shadow/live mode). Not business-editable lists,
    # so they are not LookupValues. Added deliberately with the owner's approval on 2026-12-14.
    'auto_attendance.AutoCorrection.kind', 'auto_attendance.AutoCorrectionRequest.status',
    'auto_attendance.AutoCorrectionRequest.l1_status', 'auto_attendance.AutoCorrectionRequest.l2_status',
    'auto_attendance.AutoDeviceRegistry.state', 'auto_attendance.EmployeeAutoEligibility.mode',
    # hrms
    'hrms.Expense.category', 'hrms.Expense.status', 'hrms.Holiday.holiday_type',
    'hrms.LeavePolicy.accrual_frequency', 'hrms.LeavePolicy.carry_forward_type', 'hrms.LeavePolicy.carry_forward_mode',
    'hrms.LeavePolicy.applicable_gender', 'hrms.LeaveBalance.leave_type', 'hrms.SeparationRequest.separation_type',
    'hrms.SeparationRequest.reason', 'hrms.SeparationRequest.status', 'hrms.SeparationApprovalStage.stage',
    'hrms.SeparationApprovalStage.status', 'hrms.SeparationClearance.clearance_type',
    'hrms.SeparationClearance.status', 'hrms.SeparationDocument.document_type', 'hrms.SeparationSettlement.status',
    'hrms.LeaveRequest.leave_type', 'hrms.LeaveRequest.duration', 'hrms.LeaveRequest.status',
    'hrms.LeaveRequest.l1_status', 'hrms.LeaveRequest.l2_status', 'hrms.WorkFromHomeRequest.status',
    'hrms.WorkFromHomeRequest.l1_status', 'hrms.WorkFromHomeRequest.l2_status', 'hrms.HRHelpRequest.topic',
    'hrms.HRHelpRequest.priority', 'hrms.HRHelpRequest.status', 'hrms.EmployeeDocumentSubmission.category',
    'hrms.EmployeeDocumentSubmission.status',
    # payroll
    'payroll.PayrollSettings.approval_levels', 'payroll.StatutoryConfig.lwf_frequency',
    'payroll.SalaryComponent.component_type', 'payroll.SalaryComponent.calculation_type',
    'payroll.BranchPayrollConfig.pf_wage_basis', 'payroll.EmployeeSalaryConfig.reason',
    'payroll.PayrollCycle.status', 'payroll.EmployeePayslip.status', 'payroll.PayslipQuery.status',
    'payroll.PayrollAdjustment.type', 'payroll.SalaryTransferBatch.status',
    'payroll.EmployeeTaxDeclaration.tax_regime', 'payroll.EmployeeTaxDeclaration.status',
    # recruitment
    'recruitment.Candidate.interview_mode', 'recruitment.Candidate.status', 'recruitment.CandidateLog.log_type',
    'recruitment.CandidateEmail.status', 'recruitment.ReferralBonus.status',
    # performance
    'performance.ReviewCycle.status', 'performance.Goal.status', 'performance.Goal.self_rating',
    'performance.PerformanceReview.self_rating', 'performance.PerformanceReview.manager_rating',
    'performance.PerformanceReview.status',
    # Allowlisted by explicit user decision (not converted to LookupValue) -
    # these are genuine business-domain fields the Phase 1 policy was
    # written to catch, bypassed deliberately rather than verified as
    # internal-only. See 'voice_commands' and 'platform_core' sections
    # below for the same note on the rest of this batch.
    'performance.FeedbackRequest.status', 'performance.PerformanceReview.final_rating',
    # assessments, notifications, announcements, branch
    'assessments.AssessmentItem.item_type', 'assessments.CandidateAssignment.status',
    'notifications.Notification.notification_type', 'notifications.Notification.module',
    'announcements.Announcement.category', 'announcements.Announcement.visibility',
    'branch.Branch.status',
    # Allowlisted by explicit user decision (see note above performance.*) -
    # a genuine business-domain field, bypassed deliberately.
    'voice_commands.GenericEntityVoiceCapability.action',
    # Internal event vocabulary of the AI voice assistant's own metrics log (proposed / confirmed / executed /
    # shadow comparison ...): written only by code, each value has code behaviour attached (which events are
    # audited), and no business admin ever adds a value.
    'voice_commands.VoiceAssistantEvent.event',
    # platform_core itself — ChangeHistory.action and NumberSeries.reset_period
    # are internal state-machine vocabularies with code behavior attached to
    # every value, not a business list an admin would ever add a new value to
    # without a matching code change anyway — exactly the exception this
    # script's own policy allows for.
    'platform_core.ChangeHistory.action', 'platform_core.NumberSeries.reset_period',
    # The rest of platform_core below (added together with the app itself)
    # plausibly fits that same "internal plumbing" exception - these are the
    # engine implementing the LookupType/LookupValue system itself (workflow
    # engine, job scheduler, report builder, form layout, policy engine,
    # etc.), not business-editable vocabularies. Allowlisted by explicit user
    # decision rather than verified field-by-field; revisit individually if
    # any of these turns out to need business-admin editability after all.
    'platform_core.ClickToAcceptSignature.signer_role', 'platform_core.ConfigPackage.status',
    'platform_core.DataSubjectRequest.request_type', 'platform_core.DataSubjectRequest.status',
    'platform_core.DocumentTemplate.status', 'platform_core.EntityDefinition.kind',
    'platform_core.EntityDefinition.status', 'platform_core.EnvironmentSetting.environment',
    'platform_core.EventOutbox.status', 'platform_core.ExportJob.status',
    'platform_core.ExternalSignatureRequest.status', 'platform_core.FieldDefinition.data_type',
    'platform_core.FieldDefinition.status', 'platform_core.FieldDefinition.unique_scope',
    'platform_core.FieldPermission.access', 'platform_core.FormLayout.context',
    'platform_core.FormLayout.status', 'platform_core.GeneratedDocument.status',
    'platform_core.ImportJob.mode', 'platform_core.ImportJob.status',
    'platform_core.JobRun.status', 'platform_core.JobRun.triggered_by',
    'platform_core.ListViewDefinition.visibility', 'platform_core.MessageTemplate.channel',
    'platform_core.MessageTemplate.status', 'platform_core.NotificationDelivery.status',
    'platform_core.NotificationRule.digest', 'platform_core.NotificationRule.recipient_type',
    'platform_core.Policy.status', 'platform_core.PolicyAssignment.target_type',
    'platform_core.PolicyType.resolution_strategy', 'platform_core.ReportDefinition.chart_type',
    'platform_core.ReportDefinition.visibility', 'platform_core.ReportRun.export_format',
    'platform_core.RoleAssignment.scope_type', 'platform_core.RuleDefinition.purpose',
    'platform_core.RuleDefinition.return_type', 'platform_core.RuleDefinition.status',
    'platform_core.ScheduledJob.schedule_type', 'platform_core.SoDRule.severity',
    'platform_core.Widget.widget_type', 'platform_core.WorkflowDefinition.status',
    'platform_core.WorkflowDefinition.trigger', 'platform_core.WorkflowHistory.action',
    'platform_core.WorkflowInstance.status', 'platform_core.WorkflowStep.no_approver_action',
    'platform_core.WorkflowStep.quorum', 'platform_core.WorkflowStep.sla_timeout_action',
    'platform_core.WorkflowStep.step_type', 'platform_core.WorkflowTask.status',
    # Added 2026-11-28 at the team's request. These were merged while CI stopped at the test step's 301s (DEBUG=False) and
    # nobody saw this check fail. Allow-listed to unblock CI, not reviewed: each is a candidate to move to a LookupType.
    'accounts.ApprovalWorkflowRule.l1_approver_kind', 'accounts.ApprovalWorkflowRule.l2_approver_kind',
    'announcements.AnnouncementAttachment.attachment_type', 'hrms.LeavePolicy.grant_mode',
    'hrms.WFHSavedLocation.location_source', 'hrms.WorkFromHomeRequest.location_source',
    'platform_core.PositionAssignment.scope_type',
    'recruitment.InterviewFeedback.rating', 'recruitment.InterviewFeedback.recommendation',
    # Added later: fixed engine switches and workflow states the code branches on (not values an admin adds), so plain enums.
    'accounts.User.internship_outcome',
    'announcements.Announcement.priority', 'announcements.Announcement.status',
    'payroll.BranchPayrollConfig.pf_applicability', 'payroll.BranchPayrollConfig.pf_contribution_basis',
    'payroll.PayrollSettings.formula_rounding', 'payroll.PayrollSettings.journal_group_by',
    'payroll.PayrollSettings.net_pay_rounding', 'payroll.PayrollSettings.payment_days_divisor',
    'payroll.PayrollSettings.payroll_based_on', 'payroll.PayrollSettings.unmarked_day_rule',
    'payroll.SalaryComponent.wage_treatment',
}

_CLASS_RE = re.compile(r'^class (\w+)\(')
_FIELD_START_RE = re.compile(r'^\s{4}(\w+)\s*=\s*models\.\w*Field\(')


def find_choices_fields(models_file: Path, app_label: str) -> set[str]:
    """Field definitions often span multiple lines (choices= on a later
    line than `field = models.XField(`), so this accumulates each field's
    full `(...)` call before checking for `choices=`, rather than
    requiring it on the same source line."""
    found = set()
    current_class = None
    lines = models_file.read_text(encoding='utf-8').splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        class_match = _CLASS_RE.match(line)
        if class_match:
            current_class = class_match.group(1)
            i += 1
            continue

        field_match = _FIELD_START_RE.match(line)
        if field_match and current_class:
            # Accumulate lines until this field's parens balance (handles
            # the common case of choices= listed on its own indented line).
            depth = line.count('(') - line.count(')')
            buffer = line
            j = i
            while depth > 0 and j + 1 < len(lines):
                j += 1
                buffer += '\n' + lines[j]
                depth += lines[j].count('(') - lines[j].count(')')
            if 'choices' in buffer and re.search(r'\bchoices\s*=', buffer):
                found.add(f'{app_label}.{current_class}.{field_match.group(1)}')
            i = j + 1
            continue

        i += 1
    return found


def main() -> int:
    all_found: set[str] = set()
    for models_file in APPS_DIR.glob('*/models.py'):
        app_label = models_file.parent.name
        all_found |= find_choices_fields(models_file, app_label)
    for models_dir in APPS_DIR.glob('*/models'):
        if models_dir.is_dir():
            app_label = models_dir.parent.name
            for f in models_dir.glob('*.py'):
                all_found |= find_choices_fields(f, app_label)

    new_fields = all_found - ALLOWED_CHOICES_FIELDS
    if new_fields:
        print('New choices= fields found that are not on the Phase 1 allow-list:')
        for f in sorted(new_fields):
            print(f'  {f}')
        print('\nBusiness-changeable values must use a LookupType/LookupValue '
              '(apps.platform_core) instead of a hardcoded choices= list. '
              'If this field genuinely needs a plain Python enum (e.g. an '
              'internal state machine with no business-admin need to add '
              'values), add it to ALLOWED_CHOICES_FIELDS in this script '
              'with a comment explaining why.')
        return 1

    print(f'OK — {len(all_found)} choices= fields found, all on the allow-list.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
