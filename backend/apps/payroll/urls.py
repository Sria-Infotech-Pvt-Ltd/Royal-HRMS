from django.urls import path

from apps.payroll.views.setup.assignments import (
    ActiveAssignmentView, AssignmentCancelView, AssignmentDetailView, AssignmentListView, AssignmentSubmitView,
)
from apps.payroll.views.setup.additional_shadow import (
    AdditionalSalaryActionView, AdditionalSalaryListView, CtcConversionView, ShadowCompareView, ShadowRunView,
)
from apps.payroll.views.setup.components import ComponentDetailView, ComponentListView
from apps.payroll.views.setup.accounting import (
    AccountingStatusView, GlMappingView, JournalActionView, JournalExportView, JournalListView, JournalReverseView,
)
from apps.payroll.views.setup.bank_files import (
    BankFileDownloadView, BankFileListView, BankPreviewView, BankTemplateDetailView, BankTemplateListView,
)
from apps.payroll.views.setup.slip_reports import SlipReportView
from apps.payroll.views.setup.employee_options import EmployeeOptionsView
from apps.payroll.views.setup.opening_balances import (
    OpeningApproveView, OpeningBatchDetailView, OpeningBatchListView, OpeningCancelView, OpeningRowsView,
)
from apps.payroll.views.setup.tax_inputs import (
    MyProofsView, PreviousIncomeView, ProofQueueView, ProofReviewView, RegimeOverrideView, TaxSheetView, TaxWindowView,
)
from apps.payroll.views.setup.entries import (
    EntryCancelView, EntryDetailView, EntryErrorsView, EntryListView, EntryRunView, EntrySubmitView, EntryValidateView,
)
from apps.payroll.views.setup.slips import SlipActionView, SlipDetailView, SlipListView, SlipPdfView
from apps.payroll.views.setup.periods_slabs import (
    FormulaCheckView, PayrollPeriodDetailView, PayrollPeriodListView, TaxSlabDetailView, TaxSlabListView,
)
from apps.payroll.views.setup.structures import (
    StructureCancelView, StructureCheckView, StructureCopyView, StructureDetailView, StructureListView, StructureRowsView,
    StructureSubmitView,
)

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
    SalaryImpactView,
    SalaryRecordBreakdownView,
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
    path('employee-salary/impact/', SalaryImpactView.as_view(), name='employee-salary-impact'),
    path('employee-salary/<uuid:pk>/breakdown/', SalaryRecordBreakdownView.as_view(), name='employee-salary-breakdown'),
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

    # ── Payroll setup (new engine): masters ──────────────────────────────────
    path('setup/components/', ComponentListView.as_view(), name='payroll-setup-component-list'),
    path('setup/components/<uuid:pk>/', ComponentDetailView.as_view(), name='payroll-setup-component-detail'),
    path('setup/structures/', StructureListView.as_view(), name='payroll-setup-structure-list'),
    path('setup/structures/<uuid:pk>/', StructureDetailView.as_view(), name='payroll-setup-structure-detail'),
    path('setup/structures/<uuid:pk>/rows/', StructureRowsView.as_view(), name='payroll-setup-structure-rows'),
    path('setup/structures/<uuid:pk>/check/', StructureCheckView.as_view(), name='payroll-setup-structure-check'),
    path('setup/structures/<uuid:pk>/submit/', StructureSubmitView.as_view(), name='payroll-setup-structure-submit'),
    path('setup/structures/<uuid:pk>/cancel/', StructureCancelView.as_view(), name='payroll-setup-structure-cancel'),
    path('setup/structures/<uuid:pk>/copy/', StructureCopyView.as_view(), name='payroll-setup-structure-copy'),
    path('setup/assignments/', AssignmentListView.as_view(), name='payroll-setup-assignment-list'),
    path('setup/assignments/active/', ActiveAssignmentView.as_view(), name='payroll-setup-assignment-active'),
    path('setup/assignments/<uuid:pk>/', AssignmentDetailView.as_view(), name='payroll-setup-assignment-detail'),
    path('setup/assignments/<uuid:pk>/submit/', AssignmentSubmitView.as_view(), name='payroll-setup-assignment-submit'),
    path('setup/assignments/<uuid:pk>/cancel/', AssignmentCancelView.as_view(), name='payroll-setup-assignment-cancel'),
    path('setup/periods/', PayrollPeriodListView.as_view(), name='payroll-setup-period-list'),
    path('setup/periods/<uuid:pk>/', PayrollPeriodDetailView.as_view(), name='payroll-setup-period-detail'),
    path('setup/tax-slabs/', TaxSlabListView.as_view(), name='payroll-setup-tax-slab-list'),
    path('setup/tax-slabs/<uuid:pk>/', TaxSlabDetailView.as_view(), name='payroll-setup-tax-slab-detail'),
    path('setup/formula-check/', FormulaCheckView.as_view(), name='payroll-setup-formula-check'),

    # ── Payroll setup (new engine): salary slips (shadow), additional salary, comparison, CTC conversion ──
    path('setup/slips/', SlipListView.as_view(), name='payroll-setup-slip-list'),
    path('setup/slips/<uuid:pk>/', SlipDetailView.as_view(), name='payroll-setup-slip-detail'),
    path('setup/slips/<uuid:pk>/recalculate/', SlipActionView.as_view(slip_action='recalculate'), name='payroll-setup-slip-recalculate'),
    path('setup/slips/<uuid:pk>/submit/', SlipActionView.as_view(slip_action='submit'), name='payroll-setup-slip-submit'),
    path('setup/slips/<uuid:pk>/cancel/', SlipActionView.as_view(slip_action='cancel'), name='payroll-setup-slip-cancel'),
    path('setup/slips/<uuid:pk>/pdf/', SlipPdfView.as_view(), name='payroll-setup-slip-pdf'),
    path('setup/additional-salary/', AdditionalSalaryListView.as_view(), name='payroll-setup-additional-list'),
    path('setup/additional-salary/<uuid:pk>/submit/', AdditionalSalaryActionView.as_view(move='submit'), name='payroll-setup-additional-submit'),
    path('setup/additional-salary/<uuid:pk>/cancel/', AdditionalSalaryActionView.as_view(move='cancel'), name='payroll-setup-additional-cancel'),
    path('setup/shadow/run/', ShadowRunView.as_view(), name='payroll-setup-shadow-run'),
    path('setup/shadow/compare/', ShadowCompareView.as_view(), name='payroll-setup-shadow-compare'),
    # ── Payroll setup (new engine): payroll entry (bulk run, shadow) ──
    path('tax-declarations/me/proofs/', MyProofsView.as_view(), name='my-tax-proof'),
    path('tax-sheets/<uuid:pk>/', TaxSheetView.as_view(), name='tax-sheet'),
    path('setup/previous-employer-income/', PreviousIncomeView.as_view(), name='payroll-setup-previous-income'),
    path('setup/tax-regime-override/', RegimeOverrideView.as_view(), name='payroll-setup-regime-override'),
    path('setup/opening-balances/', OpeningBatchListView.as_view(), name='payroll-setup-opening-list'),
    path('setup/opening-balances/<uuid:pk>/', OpeningBatchDetailView.as_view(), name='payroll-setup-opening-detail'),
    path('setup/opening-balances/<uuid:pk>/rows/', OpeningRowsView.as_view(), name='payroll-setup-opening-rows'),
    path('setup/opening-balances/<uuid:pk>/approve/', OpeningApproveView.as_view(), name='payroll-setup-opening-approve'),
    path('setup/opening-balances/<uuid:pk>/cancel/', OpeningCancelView.as_view(), name='payroll-setup-opening-cancel'),
    path('setup/tax-windows/', TaxWindowView.as_view(), name='payroll-setup-tax-windows'),
    path('setup/tax-proofs/', ProofQueueView.as_view(), name='payroll-setup-tax-proofs'),
    path('setup/tax-proofs/<uuid:pk>/approve/', ProofReviewView.as_view(approve=True), name='payroll-setup-tax-proof-approve'),
    path('setup/tax-proofs/<uuid:pk>/reject/', ProofReviewView.as_view(approve=False), name='payroll-setup-tax-proof-reject'),
    path('setup/gl-mappings/', GlMappingView.as_view(), name='payroll-setup-gl-mappings'),
    path('setup/journals/', JournalListView.as_view(), name='payroll-setup-journals'),
    path('setup/journals/<uuid:pk>/reverse/', JournalReverseView.as_view(), name='payroll-setup-journal-reverse'),
    path('setup/journals/<uuid:pk>/export/', JournalExportView.as_view(), name='payroll-setup-journal-export'),
    path('setup/entries/<uuid:pk>/accounting/', AccountingStatusView.as_view(), name='payroll-setup-entry-accounting'),
    path('setup/entries/<uuid:pk>/accrual/', JournalActionView.as_view(kind='accrual'), name='payroll-setup-entry-accrual'),
    path('setup/entries/<uuid:pk>/payment/', JournalActionView.as_view(kind='payment'), name='payroll-setup-entry-payment'),
    path('setup/bank-templates/', BankTemplateListView.as_view(), name='payroll-setup-bank-templates'),
    path('setup/bank-templates/<uuid:pk>/', BankTemplateDetailView.as_view(), name='payroll-setup-bank-template'),
    path('setup/entries/<uuid:pk>/bank-preview/', BankPreviewView.as_view(), name='payroll-setup-bank-preview'),
    path('setup/entries/<uuid:pk>/bank-files/', BankFileListView.as_view(), name='payroll-setup-bank-files'),
    path('setup/bank-files/<uuid:pk>/download/', BankFileDownloadView.as_view(), name='payroll-setup-bank-file-download'),
    path('setup/reports/<str:key>/', SlipReportView.as_view(), name='payroll-setup-report'),
    path('setup/employee-options/', EmployeeOptionsView.as_view(), name='payroll-setup-employee-options'),
    path('setup/entries/', EntryListView.as_view(), name='payroll-setup-entry-list'),
    path('setup/entries/validate/', EntryValidateView.as_view(), name='payroll-setup-entry-validate'),
    path('setup/entries/<uuid:pk>/', EntryDetailView.as_view(), name='payroll-setup-entry-detail'),
    path('setup/entries/<uuid:pk>/errors/', EntryErrorsView.as_view(), name='payroll-setup-entry-errors'),
    path('setup/entries/<uuid:pk>/run/', EntryRunView.as_view(), name='payroll-setup-entry-run'),
    path('setup/entries/<uuid:pk>/submit/', EntrySubmitView.as_view(), name='payroll-setup-entry-submit'),
    path('setup/entries/<uuid:pk>/cancel/', EntryCancelView.as_view(), name='payroll-setup-entry-cancel'),
    path('setup/ctc-conversion/', CtcConversionView.as_view(), name='payroll-setup-ctc-conversion'),
]
