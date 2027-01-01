from .birthdays import BirthdaySettingsView, BirthdayView
from .expenses import ExpenseCategoryListView, ExpenseDetailView, ExpenseListCreateView, ExpenseStatsView, ExpenseStatusListView
from .project_assignments import ProjectAssignmentsWebhookView
from .work_status import EmployeeWorkStatusView, EmployeeWorkTasksView, MyWorkStatusView, MyWorkTasksView, ProjectSyncStatusView
from .holidays import (
    HolidayBulkImportSampleView,
    HolidayBulkImportView,
    HolidayDetailView,
    HolidayListCreateView,
)
from .separation import (
    SeparationNoticePeriodView,
    SeparationReasonListView,
    SeparationRequestDetailView,
    SeparationRequestListCreateView,
    SeparationTypeListView,
)
from .separation_workflow import (
    SeparationApprovalStageActionView,
    SeparationActivityListView,
    SeparationClearanceActionView,
    SeparationClearanceListView,
    SeparationDocumentDetailView,
    SeparationDocumentListCreateView,
    SeparationHandoverTaskDetailView,
    SeparationHandoverTaskListCreateView,
    SeparationSettlementFinalizeView,
    SeparationSettlementView,
)
from .leave_policy import (
    LeavePolicyView,
    LeaveBalanceView,
    LeaveBalanceAdjustView,
)
from .leave_record import LeaveRecordView
from .leave_requests import (
    LeaveRequestListCreateView,
    LeaveRequestDetailView,
    LeaveApprovalView,
)
from .leave_stats_calendar import (
    LeaveStatsView,
    LeaveCalendarView,
)
from .carry_forward import (
    CarryForwardHistoryView,
    CarryForwardPreviewView,
    CarryForwardRunView,
    CarryForwardYearsView,
)
from .opening_balance_import import (
    LeaveOpeningBalanceImportView,
    LeaveOpeningBalanceSampleView,
    LeaveOpeningBalanceValidateView,
)
from .workfromhome import (
    WorkFromHomeRequestListCreateView,
    WorkFromHomeRequestDetailView,
    WorkFromHomeApprovalView,
)
from .wfh_location_policy import WorkFromHomeLocationPolicyView
from .wfh_saved_locations import (
    WFHSavedLocationListCreateView,
    WFHSavedLocationDetailView,
)
from .hr_help import (
    HRHelpRequestListCreateView,
    HRHelpRequestDetailView,
    HRHelpChangeFieldsView,
    HRHelpDecideChangeView,
)
from .employee_documents import (
    EmployeeDocumentSubmissionDetailView,
    EmployeeDocumentSubmissionListCreateView,
    MyOnboardingDocumentView,
)
from .own_ids_bank import MyIdsAndBankView
