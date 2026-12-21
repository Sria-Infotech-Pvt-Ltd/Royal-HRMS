"""How a payroll run's pay was calculated (PayrollCycle.payroll_method). Payroll does not depend on attendance.

Every run created now is calculated from Salary Setup alone (WITHOUT_ATTENDANCE): no attendance sign-off, no attendance record
read to calculate pay, and no loss of pay of any kind (absence, half day, late mark, early departure, short hours, missing
attendance or approved unpaid leave). Earnings come from the salary structure, prorated only for a mid-cycle join or an approved
last working day; PF, ESI, PT, LWF, TDS, adjustments, reimbursements and bonuses are calculated as before (engine/legacy.py).

ATTENDANCE_BASED is history: runs calculated before this change, whose stored payslips carry the loss of pay attendance gave them.
They are kept exactly as they are. A dispatched or paid run is never recalculated. An unfinished one is recalculated attendance
free: the engine first removes its draft payslips (reset_attendance_based_drafts), so none of the old loss of pay survives, and
then stores the run as WITHOUT_ATTENDANCE.
"""
from __future__ import annotations

from apps.payroll.models import EmployeePayslip, PayrollCycle

ATTENDANCE_BASED = PayrollCycle.METHOD_ATTENDANCE_BASED
WITHOUT_ATTENDANCE = PayrollCycle.METHOD_WITHOUT_ATTENDANCE
# Printed where a payslip of an attendance-free run would show an attendance figure (paid days, LOP days): never a made-up count.
ATTENDANCE_NOT_APPLICABLE = 'Not Applicable'


def is_attendance_based(cycle) -> bool:
    """True only for a run stored as calculated from attendance (history). Every run created now is attendance free."""
    return getattr(cycle, 'payroll_method', WITHOUT_ATTENDANCE) == ATTENDANCE_BASED


def reset_attendance_based_drafts(cycle) -> int:
    """Before an unfinished attendance-based run is calculated again: remove its draft payslips, and with them every loss of pay
    attendance gave, so nothing calculated under the old rules survives the recalculation. Linked expenses become undisbursed
    again (SET_NULL). Payslips that arrears or reversals refer to only exist for paid payroll and are left alone. Returns how many
    were removed; 0 for an attendance-free run. The caller holds the transaction and stores the run as WITHOUT_ATTENDANCE."""
    if not is_attendance_based(cycle):
        return 0
    drafts = EmployeePayslip.objects.filter(
        cycle=cycle, status=EmployeePayslip.STATUS_DRAFT, arrears_lines__isnull=True, reversal_entries__isnull=True,
    )
    count = drafts.count()
    drafts.delete()
    return count
