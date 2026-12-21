from django.urls import path

from apps.payroll.views.settings import PayrollSettingsView
from apps.payroll.views.salary_preview import SalaryPreviewView
from apps.payroll.views.company_code_pf import (
    CompanyCodePfConfigView,
    CompanyCodePfResetView,
    EmployeePFSettingsView,
)
from apps.payroll.views.structures import (
    CompanyAllowanceListCreateView,
    CompanyAllowanceDetailView,
    SalaryStructureListView,
    SalaryStructureDetailView,
    SalaryComponentListView,
    SalaryComponentDetailView,
    SalaryComponentReorderView,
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
from apps.payroll.views.salary_setup import SalarySetupListView, SalarySetupPayrollStatusView, SalarySetupSummaryView
from apps.payroll.views.employee_salary import (
    EmployeeSalaryConfigListView,
    EmployeeSalaryConfigDetailView,
    EmployeeSalaryHistoryView,
)
from apps.payroll.views.cycle_list_detail import (
    PayrollCycleListView,
    PayrollCycleDetailView,
    BranchPayrollStatusView,
)
from apps.payroll.views.cycle_attendance_approval import (
    AttendanceApprovalView,
    ManagerAttendanceApprovalListView,
)
from apps.payroll.views.committee_approval import (
    CommitteePendingCyclesView,
    CycleCommitteeStatusView,
    CycleCommitteeDecisionView,
)
from apps.payroll.views.process_actions import (
    ProcessPayrollView,
    CycleEligibleEmployeesView,
    MarkCyclePaidView,
    CancelPayrollCycleView,
)
from apps.payroll.views.attendance_approval import (
    AttendancePendingCyclesView,
    CycleAttendanceSummaryView,
    CycleEmployeeDailyView,
)
from apps.payroll.views.tax_declarations import (
    MyTaxDeclarationView,
    TaxDeclarationSchemaView,
    SubmitTaxDeclarationView,
    TaxDeclarationListView,
    ApproveTaxDeclarationView,
)
from apps.payroll.views.payslip_emails import ResendPayslipEmailsView
from apps.payroll.views.payslips import (
    CyclePayslipListView,
    CycleCalculationIssuesView,
    EmployeePayslipHistoryView,
    PayslipDetailView,
    UpdatePayslipReimbBonusView,
    DispatchPayslipsView,
    MyPayslipsView,
    AcknowledgePayslipView,
    LogPayslipDownloadView,
    MyForm16PdfView,
    MyPayslipPdfView,
    ExpenseSummaryForCycleView,
    ReferralBonusSummaryForCycleView,
)
from apps.payroll.views.payslip_queries import PayslipQueryListView, PayslipQueryResolveView
from apps.payroll.views.adjustments import (
    PayrollAdjustmentListCreateView,
    PayrollAdjustmentDeleteView,
    PayrollAdjustmentBulkImportView,
)
from apps.payroll.views.ecr import CycleECRDownloadView, CycleECRPdfDownloadView, CycleECRTextDownloadView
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

    # ── Salary structures ────────────────────────────────────────────────────
    path('allowances/', CompanyAllowanceListCreateView.as_view(), name='payroll-allowance-list'),
    path('allowances/<uuid:pk>/', CompanyAllowanceDetailView.as_view(), name='payroll-allowance-detail'),
    path('structures/', SalaryStructureListView.as_view(), name='salary-structure-list'),
    path('structures/<uuid:pk>/', SalaryStructureDetailView.as_view(), name='salary-structure-detail'),
    path('structures/<uuid:structure_pk>/components/', SalaryComponentListView.as_view(), name='salary-component-list'),
    path('structures/<uuid:structure_pk>/components/reorder/', SalaryComponentReorderView.as_view(), name='salary-component-reorder'),
    path('structures/<uuid:structure_pk>/components/<uuid:pk>/', SalaryComponentDetailView.as_view(), name='salary-component-detail'),

    # ── Statutory configs (per state) ────────────────────────────────────────
    path('statutory/', StatutoryConfigListView.as_view(), name='statutory-list'),
    path('statutory/<uuid:pk>/', StatutoryConfigDetailView.as_view(), name='statutory-detail'),
    path('statutory/by-state/<uuid:state_pk>/', StatutoryConfigByStateView.as_view(), name='statutory-by-state'),

    # ── Branch payroll config ────────────────────────────────────────────────
    path('branch-config/', BranchPayrollConfigListView.as_view(), name='branch-config-list'),
    path('branch-config/<uuid:pk>/', BranchPayrollConfigDetailView.as_view(), name='branch-config-detail'),
    path('branch-config/by-branch/<uuid:branch_pk>/', BranchPayrollConfigByBranchView.as_view(), name='branch-config-by-branch'),
    path('company-code-pf/<int:branch_pk>/', CompanyCodePfConfigView.as_view(), name='company-code-pf'),
    path('company-code-pf/<int:branch_pk>/reset/', CompanyCodePfResetView.as_view(), name='company-code-pf-reset'),
    path('employee-pf-settings/<uuid:employee_pk>/', EmployeePFSettingsView.as_view(), name='employee-pf-settings'),

    # ── Employee salary config (CTC assignment) ──────────────────────────────
    path('salary-setup/', SalarySetupListView.as_view(), name='salary-setup-list'),
    path('salary-setup/summary/', SalarySetupSummaryView.as_view(), name='salary-setup-summary'),
    path('salary-setup/<uuid:employee_pk>/payroll-status/', SalarySetupPayrollStatusView.as_view(), name='salary-setup-payroll-status'),
    path('employee-salary/', EmployeeSalaryConfigListView.as_view(), name='employee-salary-list'),
    path('employee-salary/<uuid:pk>/', EmployeeSalaryConfigDetailView.as_view(), name='employee-salary-detail'),
    path('employee-salary/history/<str:employee_pk>/', EmployeeSalaryHistoryView.as_view(), name='employee-salary-history'),

    # ── Salary preview (Hire wizard) ──────────────────────────────────────────
    path('salary-preview/', SalaryPreviewView.as_view(), name='salary-preview'),

    # ── Attendance approval (manager + HR) ──────────────────────────────────
    path('cycles/pending-approval/', AttendancePendingCyclesView.as_view(), name='payroll-pending-approval'),
    path('cycles/<uuid:pk>/attendance-summary/', CycleAttendanceSummaryView.as_view(), name='payroll-attendance-summary'),
    path('cycles/<uuid:pk>/attendance-daily/<str:employee_pk>/', CycleEmployeeDailyView.as_view(), name='payroll-employee-daily'),

    # ── Payroll committee approval (L1) of a calculated payroll ──────────────
    path('committee/pending/', CommitteePendingCyclesView.as_view(), name='payroll-committee-pending'),
    path('cycles/<uuid:pk>/committee/', CycleCommitteeStatusView.as_view(), name='payroll-committee-status'),
    path('cycles/<uuid:pk>/committee/decide/', CycleCommitteeDecisionView.as_view(), name='payroll-committee-decide'),

    # ── Branch payroll status overview (admin) ───────────────────────────────
    path('branch-status/', BranchPayrollStatusView.as_view(), name='payroll-branch-status'),

    # ── Payroll cycles ───────────────────────────────────────────────────────
    path('cycles/', PayrollCycleListView.as_view(), name='payroll-cycle-list'),
    path('cycles/<uuid:pk>/', PayrollCycleDetailView.as_view(), name='payroll-cycle-detail'),
    path('cycles/<uuid:pk>/approve-attendance/', AttendanceApprovalView.as_view(), name='payroll-approve-attendance'),
    path('cycles/<uuid:pk>/manager-approvals/', ManagerAttendanceApprovalListView.as_view(), name='payroll-manager-approvals'),
    path('cycles/<uuid:pk>/process/', ProcessPayrollView.as_view(), name='payroll-process'),
    path('cycles/<uuid:pk>/eligible-employees/', CycleEligibleEmployeesView.as_view(), name='payroll-cycle-eligible-employees'),
    path('cycles/<uuid:pk>/mark-paid/', MarkCyclePaidView.as_view(), name='payroll-mark-paid'),
    path('cycles/<uuid:pk>/cancel/', CancelPayrollCycleView.as_view(), name='payroll-cancel-cycle'),
    path('cycles/<uuid:cycle_pk>/ecr/', CycleECRDownloadView.as_view(), name='payroll-cycle-ecr'),
    path('cycles/<uuid:cycle_pk>/ecr/pdf/', CycleECRPdfDownloadView.as_view(), name='payroll-cycle-ecr-pdf'),
    path('cycles/<uuid:cycle_pk>/ecr-text/', CycleECRTextDownloadView.as_view(), name='payroll-cycle-ecr-text'),
    path('cycles/<uuid:cycle_pk>/esic/', CycleESICDownloadView.as_view(), name='payroll-cycle-esic'),

    # ── Salary transfer (dual confirmation) ──────────────────────────────────
    path('cycles/<uuid:cycle_pk>/salary-transfer/status/', SalaryTransferStatusView.as_view(), name='salary-transfer-status'),
    path('cycles/<uuid:cycle_pk>/salary-transfer/confirm/', ConfirmSalaryTransferView.as_view(), name='salary-transfer-confirm'),
    path('cycles/<uuid:cycle_pk>/salary-transfer/cancel/', CancelSalaryTransferView.as_view(), name='salary-transfer-cancel'),
    path('cycles/<uuid:cycle_pk>/salary-transfer/download/', SalaryTransferFileDownloadView.as_view(), name='salary-transfer-download'),

    # ── Payslips (HR) ────────────────────────────────────────────────────────
    path('cycles/<uuid:cycle_pk>/payslips/', CyclePayslipListView.as_view(), name='cycle-payslip-list'),
    path('cycles/<uuid:cycle_pk>/calculation-issues/', CycleCalculationIssuesView.as_view(), name='cycle-calculation-issues'),
    path('cycles/<uuid:cycle_pk>/payslips/dispatch/', DispatchPayslipsView.as_view(), name='payslip-dispatch'),
    path('cycles/<uuid:cycle_pk>/payslips/resend-emails/', ResendPayslipEmailsView.as_view(), name='payslip-resend-emails'),
    path('cycles/<uuid:cycle_pk>/expense-summary/', ExpenseSummaryForCycleView.as_view(), name='cycle-expense-summary'),
    path('cycles/<uuid:cycle_pk>/referral-bonus-summary/', ReferralBonusSummaryForCycleView.as_view(), name='cycle-referral-bonus-summary'),
    path('payslips/<uuid:pk>/', PayslipDetailView.as_view(), name='payslip-detail'),
    path('payslips/<uuid:pk>/reimb-bonus/', UpdatePayslipReimbBonusView.as_view(), name='payslip-reimb-bonus'),
    path('employees/<str:employee_pk>/payslips/', EmployeePayslipHistoryView.as_view(), name='employee-payslip-history'),

    # ── Employee self-service ────────────────────────────────────────────────
    path('my-payslips/', MyPayslipsView.as_view(), name='my-payslips'),
    path('my-payslips/<uuid:pk>/acknowledge/', AcknowledgePayslipView.as_view(), name='payslip-acknowledge'),
    path('my-payslips/<uuid:pk>/log-download/', LogPayslipDownloadView.as_view(), name='payslip-log-download'),
    path('my-payslips/<uuid:pk>/pdf/', MyPayslipPdfView.as_view(), name='payslip-pdf'),
    path('my-payslips/form16/<int:fy_start_year>/pdf/', MyForm16PdfView.as_view(), name='form16-pdf'),

    # ── Payslip queries ──────────────────────────────────────────────────────
    path('queries/', PayslipQueryListView.as_view(), name='payslip-query-list'),
    path('queries/<uuid:pk>/resolve/', PayslipQueryResolveView.as_view(), name='payslip-query-resolve'),

    # ── Payroll adjustments ──────────────────────────────────────────────────
    path('adjustments/', PayrollAdjustmentListCreateView.as_view(), name='payroll-adjustment-list'),
    path('adjustments/bulk-import/', PayrollAdjustmentBulkImportView.as_view(), name='payroll-adjustment-bulk-import'),
    path('adjustments/<uuid:pk>/', PayrollAdjustmentDeleteView.as_view(), name='payroll-adjustment-delete'),

    # ── Tax declarations ─────────────────────────────────────────────────────
    path('tax-declarations/', TaxDeclarationListView.as_view(), name='tax-declaration-list'),
    path('tax-declarations/schema/', TaxDeclarationSchemaView.as_view(), name='tax-declaration-schema'),
    path('tax-declarations/me/', MyTaxDeclarationView.as_view(), name='my-tax-declaration'),
    path('tax-declarations/me/submit/', SubmitTaxDeclarationView.as_view(), name='submit-tax-declaration'),
    path('tax-declarations/<uuid:pk>/approve/', ApproveTaxDeclarationView.as_view(), name='approve-tax-declaration'),
]
