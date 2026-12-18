from django.urls import path

from apps.payroll.views.analytics import PayrollCostSummaryView, BranchPayrollBreakdownView
from apps.payroll.views.payroll_days import (
    PayrollDaysDetailView, PayrollDaysImportView, PayrollDaysListView, PayrollDaysTemplateView,
)
from apps.payroll.views.approval_config import (
    BatchProcessPayrollView,
    MyPayrollScopeView,
    PayrollAccessScopeDetailView,
    PayrollAccessScopeView,
    PayrollApprovalRuleDetailView,
    PayrollApprovalRuleView,
    PayrollPeopleSearchView,
    ReassignApproverView,
)
from apps.payroll.views.settings import PayrollSettingsView, PayrollStampView, PrepayReminderTestView
from apps.payroll.views.structures import (
    SalaryStructureListView,
    SalaryStructureDetailView,
    SalaryComponentListView,
    SalaryComponentDetailView,
    SalaryStructureImportView,
    SalaryStructureImportSampleView,
    SalaryStructureAssignImportView,
    SalaryStructureAssignSampleView,
    SalaryImportView,
    SalaryImportSampleView,
)
from apps.payroll.views.statutory import (
    StatutoryConfigListView,
    StatutoryConfigDetailView,
    StatutoryConfigByStateView,
)
from apps.payroll.views.branch_config import (
    BranchPayrollConfigListView,
    BranchPayrollConfigDetailView,
    BranchPayrollConfigByBranchView,
)
from apps.payroll.views.employee_salary import (
    EmployeeSalaryConfigListView,
    EmployeeSalaryConfigDetailView,
    EmployeeSalaryHistoryView,
)
from apps.payroll.views.cycles import (
    PayrollCycleListView,
    PayrollCycleDetailView,
    AttendanceApprovalView,
    ManagerAttendanceApprovalListView,
    ProcessPayrollView,
    CycleEligibleEmployeesView,
    MarkCyclePaidView,
    CancelPayrollCycleView,
    BranchPayrollStatusView,
)
from apps.payroll.views.attendance_approval import (
    AttendancePendingCyclesView,
    AttendanceApprovalHistoryView,
    AttendanceOverrideView,
    SendPayrollReminderView,
    CycleAttendanceSummaryView,
    CycleEmployeeDailyView,
)
from apps.payroll.views.payslips import (
    CyclePayslipListView,
    EmployeePayslipHistoryView,
    PayslipDetailView,
    UpdatePayslipReimbBonusView,
    DispatchPayslipsView,
    MyPayslipsView,
    AcknowledgePayslipView,
    PayslipQueryListView,
    PayslipQueryResolveView,
    ExpenseSummaryForCycleView,
    ReferralBonusSummaryForCycleView,
)
from apps.payroll.views.adjustments import (
    PayrollAdjustmentListCreateView,
    PayrollAdjustmentDeleteView,
    PayrollAdjustmentBulkImportView,
    PayrollAdjustmentImportSampleView,
)
from apps.payroll.views.ecr import (
    CycleECRDownloadView, CycleECRPdfDownloadView, CycleECRTextDownloadView, CyclePayrollRegisterDownloadView,
    PayslipPdfView,
)
from apps.payroll.views.esic import CycleESICDownloadView
from apps.payroll.views.salary_transfer import (
    SalaryTransferStatusView,
    ConfirmSalaryTransferView,
    CancelSalaryTransferView,
    SalaryTransferFileDownloadView,
)

urlpatterns = [
    # ── Payroll global settings ──────────────────────────────────────────────
    path('settings/', PayrollSettingsView.as_view(), name='payroll-settings'),
    path('settings/stamp/', PayrollStampView.as_view(), name='payroll-settings-stamp'),
    path('settings/prepay-reminder-test/', PrepayReminderTestView.as_view(), name='payroll-prepay-reminder-test'),

    # ── Salary structures ────────────────────────────────────────────────────
    path('structures/', SalaryStructureListView.as_view(), name='salary-structure-list'),
    path('structures/import/', SalaryStructureImportView.as_view(), name='salary-structure-import'),
    path('structures/import/sample/', SalaryStructureImportSampleView.as_view(), name='salary-structure-import-sample'),
    path('structures/assign-import/', SalaryStructureAssignImportView.as_view(), name='salary-structure-assign-import'),
    path('structures/assign-import/sample/', SalaryStructureAssignSampleView.as_view(), name='salary-structure-assign-sample'),
    path('salary-import/', SalaryImportView.as_view(), name='salary-import'),
    path('salary-import/sample/', SalaryImportSampleView.as_view(), name='salary-import-sample'),
    path('structures/<uuid:pk>/', SalaryStructureDetailView.as_view(), name='salary-structure-detail'),
    path('structures/<uuid:structure_pk>/components/', SalaryComponentListView.as_view(), name='salary-component-list'),
    path('structures/<uuid:structure_pk>/components/<uuid:pk>/', SalaryComponentDetailView.as_view(), name='salary-component-detail'),

    # ── Statutory configs (per state) ────────────────────────────────────────
    path('statutory/', StatutoryConfigListView.as_view(), name='statutory-list'),
    path('statutory/<uuid:pk>/', StatutoryConfigDetailView.as_view(), name='statutory-detail'),
    path('statutory/by-state/<uuid:state_pk>/', StatutoryConfigByStateView.as_view(), name='statutory-by-state'),

    # ── Branch payroll config ────────────────────────────────────────────────
    path('branch-config/', BranchPayrollConfigListView.as_view(), name='branch-config-list'),
    path('branch-config/<uuid:pk>/', BranchPayrollConfigDetailView.as_view(), name='branch-config-detail'),
    path('branch-config/by-branch/<uuid:branch_pk>/', BranchPayrollConfigByBranchView.as_view(), name='branch-config-by-branch'),

    # ── Employee salary config (CTC assignment) ──────────────────────────────
    path('employee-salary/', EmployeeSalaryConfigListView.as_view(), name='employee-salary-list'),
    path('employee-salary/<uuid:pk>/', EmployeeSalaryConfigDetailView.as_view(), name='employee-salary-detail'),
    path('employee-salary/history/<str:employee_pk>/', EmployeeSalaryHistoryView.as_view(), name='employee-salary-history'),

    # ── Attendance approval (manager + HR) ──────────────────────────────────
    path('cycles/pending-approval/', AttendancePendingCyclesView.as_view(), name='payroll-pending-approval'),
    path('cycles/approval-history/', AttendanceApprovalHistoryView.as_view(), name='payroll-approval-history'),
    path('cycles/<uuid:pk>/attendance-summary/', CycleAttendanceSummaryView.as_view(), name='payroll-attendance-summary'),
    path('cycles/<uuid:pk>/attendance-override/', AttendanceOverrideView.as_view(), name='payroll-attendance-override'),
    path('cycles/<uuid:pk>/send-reminder/', SendPayrollReminderView.as_view(), name='payroll-send-reminder'),
    path('cycles/<uuid:pk>/attendance-daily/<str:employee_pk>/', CycleEmployeeDailyView.as_view(), name='payroll-employee-daily'),

    # ── Branch payroll status overview (admin) ───────────────────────────────
    path('branch-status/', BranchPayrollStatusView.as_view(), name='payroll-branch-status'),

    # ── Payroll analytics ────────────────────────────────────────────────────
    path('analytics/cost-summary/', PayrollCostSummaryView.as_view(), name='payroll-cost-summary'),
    path('analytics/branch-breakdown/', BranchPayrollBreakdownView.as_view(), name='payroll-branch-breakdown'),

    # ── Payroll cycles ───────────────────────────────────────────────────────
    path('cycles/', PayrollCycleListView.as_view(), name='payroll-cycle-list'),
    path('cycles/<uuid:pk>/', PayrollCycleDetailView.as_view(), name='payroll-cycle-detail'),
    path('cycles/<uuid:pk>/approve-attendance/', AttendanceApprovalView.as_view(), name='payroll-approve-attendance'),
    path('cycles/<uuid:pk>/reassign-approver/', ReassignApproverView.as_view(), name='payroll-reassign-approver'),
    path('cycles/process-batch/', BatchProcessPayrollView.as_view(), name='payroll-process-batch'),
    path('approval-rules/', PayrollApprovalRuleView.as_view(), name='payroll-approval-rules'),
    path('approval-rules/people/', PayrollPeopleSearchView.as_view(), name='payroll-people-search'),
    path('approval-rules/<uuid:pk>/', PayrollApprovalRuleDetailView.as_view(), name='payroll-approval-rule-detail'),
    path('access-scopes/', PayrollAccessScopeView.as_view(), name='payroll-access-scopes'),
    path('access-scopes/me/', MyPayrollScopeView.as_view(), name='payroll-access-scope-me'),
    path('access-scopes/<uuid:user_id>/', PayrollAccessScopeDetailView.as_view(), name='payroll-access-scope-detail'),
    path('cycles/<uuid:pk>/manager-approvals/', ManagerAttendanceApprovalListView.as_view(), name='payroll-manager-approvals'),
    path('cycles/<uuid:pk>/process/', ProcessPayrollView.as_view(), name='payroll-process'),
    path('cycles/<uuid:pk>/eligible-employees/', CycleEligibleEmployeesView.as_view(), name='payroll-cycle-eligible-employees'),
    path('cycles/<uuid:pk>/payroll-days/', PayrollDaysListView.as_view(), name='payroll-days'),
    path('cycles/<uuid:pk>/payroll-days/import/', PayrollDaysImportView.as_view(), name='payroll-days-import'),
    path('cycles/<uuid:pk>/payroll-days/import/template/', PayrollDaysTemplateView.as_view(),
         name='payroll-days-template'),
    path('cycles/<uuid:pk>/payroll-days/<uuid:employee_pk>/', PayrollDaysDetailView.as_view(),
         name='payroll-days-detail'),
    path('cycles/<uuid:pk>/mark-paid/', MarkCyclePaidView.as_view(), name='payroll-mark-paid'),
    path('cycles/<uuid:pk>/cancel/', CancelPayrollCycleView.as_view(), name='payroll-cancel-cycle'),
    path('cycles/<uuid:cycle_pk>/ecr/', CycleECRDownloadView.as_view(), name='payroll-cycle-ecr'),
    path('cycles/<uuid:cycle_pk>/ecr/pdf/', CycleECRPdfDownloadView.as_view(), name='payroll-cycle-ecr-pdf'),
    path('cycles/<uuid:cycle_pk>/ecr-text/', CycleECRTextDownloadView.as_view(), name='payroll-cycle-ecr-text'),
    path('cycles/<uuid:cycle_pk>/esic/', CycleESICDownloadView.as_view(), name='payroll-cycle-esic'),
    path('cycles/<uuid:cycle_pk>/register/', CyclePayrollRegisterDownloadView.as_view(),
         name='payroll-cycle-register'),

    # ── Salary transfer (dual confirmation) ──────────────────────────────────
    path('cycles/<uuid:cycle_pk>/salary-transfer/status/', SalaryTransferStatusView.as_view(), name='salary-transfer-status'),
    path('cycles/<uuid:cycle_pk>/salary-transfer/confirm/', ConfirmSalaryTransferView.as_view(), name='salary-transfer-confirm'),
    path('cycles/<uuid:cycle_pk>/salary-transfer/cancel/', CancelSalaryTransferView.as_view(), name='salary-transfer-cancel'),
    path('cycles/<uuid:cycle_pk>/salary-transfer/download/', SalaryTransferFileDownloadView.as_view(), name='salary-transfer-download'),

    # ── Payslips (HR) ────────────────────────────────────────────────────────
    path('cycles/<uuid:cycle_pk>/payslips/', CyclePayslipListView.as_view(), name='cycle-payslip-list'),
    path('cycles/<uuid:cycle_pk>/payslips/dispatch/', DispatchPayslipsView.as_view(), name='payslip-dispatch'),
    path('cycles/<uuid:cycle_pk>/expense-summary/', ExpenseSummaryForCycleView.as_view(), name='cycle-expense-summary'),
    path('cycles/<uuid:cycle_pk>/referral-bonus-summary/', ReferralBonusSummaryForCycleView.as_view(), name='cycle-referral-bonus-summary'),
    path('payslips/<uuid:pk>/', PayslipDetailView.as_view(), name='payslip-detail'),
    path('payslips/<uuid:pk>/pdf/', PayslipPdfView.as_view(), name='payslip-pdf'),
    path('payslips/<uuid:pk>/reimb-bonus/', UpdatePayslipReimbBonusView.as_view(), name='payslip-reimb-bonus'),
    path('employees/<str:employee_pk>/payslips/', EmployeePayslipHistoryView.as_view(), name='employee-payslip-history'),

    # ── Employee self-service ────────────────────────────────────────────────
    path('my-payslips/', MyPayslipsView.as_view(), name='my-payslips'),
    path('my-payslips/<uuid:pk>/acknowledge/', AcknowledgePayslipView.as_view(), name='payslip-acknowledge'),

    # ── Payslip queries ──────────────────────────────────────────────────────
    path('queries/', PayslipQueryListView.as_view(), name='payslip-query-list'),
    path('queries/<uuid:pk>/resolve/', PayslipQueryResolveView.as_view(), name='payslip-query-resolve'),

    # ── Payroll adjustments ──────────────────────────────────────────────────
    path('adjustments/', PayrollAdjustmentListCreateView.as_view(), name='payroll-adjustment-list'),
    path('adjustments/bulk-import/', PayrollAdjustmentBulkImportView.as_view(), name='payroll-adjustment-bulk-import'),
    path('adjustments/bulk-import/sample/', PayrollAdjustmentImportSampleView.as_view(), name='payroll-adjustment-import-sample'),
    path('adjustments/<uuid:pk>/', PayrollAdjustmentDeleteView.as_view(), name='payroll-adjustment-delete'),
]
