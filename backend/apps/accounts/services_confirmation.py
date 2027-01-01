"""
Confirming an employee after probation. confirm() saves the request and applies it, in the same transaction:

  status Probation -> Confirmed, employment type -> Permanent, a Permanent-series ID, and a new salary record. All of it or none of it.

With an effective date that is still to come, HR chooses: apply_now does all of this at once and only the salary waits for the date;
otherwise the request is stored (scheduled) and the hourly job applies it on the day with the same checks. The letters and the e-mail are
made after the commit (services_confirmation_delivery), so a mail server that is down never undoes a confirmation.
"""
from __future__ import annotations

import logging
import threading
from datetime import date
from decimal import Decimal
from uuid import UUID

from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from apps.accounts.models import AuditLog, EmployeeCodeSeries, EmployeeConfirmation, EmployeeIdSeriesExhausted, User
from apps.accounts.services_confirmation_letters import stored_breakup
from apps.accounts.services_confirmation_plan import ConfirmationPlan, ConfirmationRefused, build_plan, salary_payload
from apps.accounts.services_employee_id_history import record_id_change
from apps.accounts.services_sessions import force_relogin
from core.date_utils import format_date_display
from core.permissions import has_perm

logger = logging.getLogger(__name__)

# Confirming also shows and writes a salary, so it takes the right to confirm and both rights to pay.
REQUIRED_PERMISSIONS = ('employees.confirm', 'payroll.view', 'payroll.edit')
MODULE = 'employees'


def may_confirm(user: User | None) -> bool:
    return bool(user and user.is_available and all(has_perm(user, codename) for codename in REQUIRED_PERMISSIONS))


def audit(confirmation: EmployeeConfirmation, action: str, actor: User | None, ip_address: str | None = None, **details) -> None:
    """Who did what and when. Amounts are left out on purpose: the audit trail is read by people who may not see pay."""
    employee = confirmation.employee
    AuditLog.objects.create(
        user=actor, action=action, module=MODULE, object_id=str(employee.pk), branch=employee.branch or '', ip_address=ip_address,
        changes={'employee_id': employee.employee_id, 'full_name': employee.full_name, 'confirmation': str(confirmation.pk),
                 'effective_date': confirmation.effective_date.isoformat(), **details},
    )


def _existing(employee: User, request_key: UUID) -> EmployeeConfirmation | None:
    """The confirmation this click already made."""
    same = EmployeeConfirmation.objects.filter(request_key=request_key).first()
    if same is not None and same.employee_id != employee.pk:
        raise ConfirmationRefused(['This request belongs to another employee. Close the dialog and start again.'], 409)
    if same is not None and same.status != EmployeeConfirmation.STATUS_CANCELLED:
        return same
    if same is not None:
        raise ConfirmationRefused(['This request was cancelled. Close the dialog and start again.'], 409)
    return None


def _clear_scheduled(employee: User, actor: User, apply_now: bool, ip_address: str | None) -> None:
    """A scheduled confirmation stands in the way of another scheduled one. Confirming now takes its place: the old one is cancelled."""
    scheduled = EmployeeConfirmation.objects.filter(employee=employee, status=EmployeeConfirmation.STATUS_SCHEDULED)
    waiting = scheduled.first()
    if waiting is None:
        return
    if not apply_now:
        when = format_date_display(waiting.effective_date)
        raise ConfirmationRefused([f'This employee is already scheduled to be confirmed on {when}. Cancel that first.'], 409)
    # Never wait for this row: the hourly job locks it before the employee, and we hold the employee already.
    if not scheduled.select_for_update(skip_locked=True, of=('self',)).exists():
        raise ConfirmationRefused(['This employee is being confirmed at the moment. Reload and check their record.'], 409)
    cancel(waiting, actor, ip_address)


def confirm(employee: User, actor: User, *, request_key: UUID, effective_date: date, annual_ctc: Decimal, structure=None,
            designation: str | None = None, internship_dates: tuple[date, date] | None = None, remarks: str = '', apply_now: bool = False,
            ip_address: str | None = None) -> tuple[EmployeeConfirmation, bool]:
    """(confirmation, was_created). Repeating the same request_key returns the first result and changes nothing."""
    if actor.pk == employee.pk:
        raise ConfirmationRefused(['You cannot confirm yourself. Ask another administrator.'], 403)
    try:
        with transaction.atomic():
            # One at a time per employee: the second of two clicks waits here and then finds the first one's result.
            employee = User.objects.select_for_update(of=('self',)).get(pk=employee.pk)
            existing = _existing(employee, request_key)
            if existing is not None:
                return existing, False
            _clear_scheduled(employee, actor, apply_now, ip_address)
            plan = build_plan(employee, effective_date=effective_date, annual_ctc=annual_ctc, structure=structure, designation=designation,
                              internship_dates=internship_dates)
            if plan.problems:
                raise ConfirmationRefused(plan.problems)
            confirmation = EmployeeConfirmation.objects.create(
                request_key=request_key, employee=employee, effective_date=effective_date, annual_ctc=annual_ctc,
                salary_structure=plan.structure, designation=employee.designation, remarks=remarks, created_by=actor,
                # Typed dates are kept from the start: a scheduled confirmation needs them again on its day.
                internship_start=plan.internship.start if plan.has_entered_internship else None,
                internship_end=plan.internship.end if plan.has_entered_internship else None,
            )
            if apply_now or effective_date <= timezone.localdate():
                _apply(confirmation, plan, actor, ip_address)
            else:
                audit(confirmation, 'employee_confirmation_scheduled', actor, ip_address, structure=plan.structure.name, remarks=remarks, **_entered_dates(plan))
            return confirmation, True
    except IntegrityError as exc:
        logger.warning('A confirmation was refused by a database rule: %s', type(exc).__name__)
        raise ConfirmationRefused(['Somebody else is confirming this employee at the moment. Reload and check their record.'], 409) from exc


def _entered_dates(plan: ConfirmationPlan) -> dict:
    """For the audit trail: the certificate then rests on what this person typed, not on the employee's record."""
    if not plan.has_entered_internship:
        return {}
    return {'internship_dates_entered': {'from': plan.internship.start.isoformat(), 'to': plan.internship.end.isoformat()}}


def _apply(confirmation: EmployeeConfirmation, plan: ConfirmationPlan, actor: User | None, ip_address: str | None = None,
           is_scheduled: bool = False) -> None:
    """Steps 1 to 3 of the action. Runs inside the caller's transaction, on a locked employee."""
    employee = plan.employee
    before = {'employee_id': employee.employee_id, 'employee_type': employee.employee_type, 'employment_status': employee.employment_status,
              'designation': employee.designation}
    fields = ['employee_type', 'updated_at']
    employee.employee_type = User.EMPLOYMENT_TYPE_PERMANENT
    if plan.closes_internship:
        employee.internship_outcome, employee.internship_outcome_date = User.INTERNSHIP_OUTCOME_CONVERTED, plan.effective_date
        fields += ['internship_outcome', 'internship_outcome_date']
    if plan.gets_new_id:
        try:
            employee.employee_id = EmployeeCodeSeries.generate_employee_id_for_type(User.EMPLOYMENT_TYPE_PERMANENT)
        except EmployeeIdSeriesExhausted as exc:
            raise ConfirmationRefused([str(exc)]) from exc
        fields.append('employee_id')
    employee.save(update_fields=fields)
    if plan.gets_new_id:
        _carry_over_id(employee, before['employee_id'], confirmation)
    salary_record = _save_salary(employee, plan, confirmation.created_by)
    # Last, and on its own with exactly these fields: that is what sends the "You have been confirmed" notice (notifications.signals).
    employee.employment_status, employee.confirmation_date = User.EMPLOYMENT_STATUS_CONFIRMED, plan.effective_date
    employee.save(update_fields=['employment_status', 'confirmation_date', 'updated_at'])
    _store_result(confirmation, plan, before, salary_record)
    audit(confirmation, 'employee_confirmed', actor, ip_address, reason='probation_completed', remarks=confirmation.remarks, on_schedule=is_scheduled,
          confirmation_date=plan.effective_date.isoformat(), structure=plan.structure.name, salary_record=str(confirmation.salary_record_id),
          new_employee_id={'from': before['employee_id'], 'to': employee.employee_id},
          employment_type={'from': before['employee_type'], 'to': employee.employee_type},
          employment_status={'from': before['employment_status'], 'to': employee.employment_status}, **_entered_dates(plan))
    _close_manager_requests(employee, confirmation.created_by)
    transaction.on_commit(lambda: _deliver(confirmation.pk) if is_scheduled else _in_background(lambda: _deliver(confirmation.pk)))


def _carry_over_id(employee: User, old_id: str, confirmation: EmployeeConfirmation) -> None:
    from apps.hrms.models import ProjectAssignment

    changed_on = min(confirmation.effective_date, timezone.localdate())   # applied before its date, the ID changes today
    record_id_change(employee, old_id, employee.employee_id, effective_date=changed_on, changed_by=confirmation.created_by)
    if old_id:  # project assignments are linked by the ID text, so they would disappear from the profile
        ProjectAssignment.objects.filter(employee_code=old_id).update(employee_code=employee.employee_id)
    force_relogin([employee.pk])   # their open session still carries the old ID


def _save_salary(employee: User, plan: ConfirmationPlan, actor: User | None):
    from apps.payroll.services_salary_assignment import save_salary_revision

    result = save_salary_revision(employee, salary_payload(plan), actor)
    if result.error or result.config is None:
        raise ConfirmationRefused([result.error or 'The salary could not be saved.'])
    return result.config


def _store_result(confirmation: EmployeeConfirmation, plan: ConfirmationPlan, before: dict, salary_record) -> None:
    confirmation.status, confirmation.applied_at, confirmation.apply_error = EmployeeConfirmation.STATUS_APPLIED, timezone.now(), ''
    confirmation.before, confirmation.new_employee_id = before, plan.employee.employee_id
    confirmation.salary_record, confirmation.salary_breakup = salary_record, stored_breakup(plan.breakup)
    confirmation.designation = plan.employee.designation
    if plan.internship:
        confirmation.internship_start, confirmation.internship_end = plan.internship.start, plan.internship.end
        confirmation.internship_role = plan.internship.role[:150]
    confirmation.employee = plan.employee
    confirmation.save()


def _close_manager_requests(employee: User, actor: User | None) -> None:
    """A manager may have asked for this confirmation. It is done now, so their request must not wait for ever."""
    from apps.accounts.services_personnel_actions import complete_confirmation_requests

    complete_confirmation_requests(employee, actor)


def _in_background(work) -> None:
    """Runs `work` beside the request, so HR does not wait for the mail server. On a thread and not in the job queue: the letters must also
    go out when no queue is running. If the server stops half-way, the hourly job or the Resend button takes over."""
    def run() -> None:
        try:
            work()
        finally:
            connection.close()   # this thread's own

    threading.Thread(target=run, name='confirmation-letters', daemon=True).start()


def _deliver(confirmation_id) -> None:
    """The first try. The confirmation is saved by now, so whatever happens here must not turn it into an error."""
    from apps.accounts.services_confirmation_delivery import deliver

    try:
        deliver(confirmation_id)
    except Exception as exc:  # noqa: BLE001 - the hourly job tries again
        logger.error('The letters of confirmation %s could not be started: %s', confirmation_id, type(exc).__name__)


def cancel(confirmation: EmployeeConfirmation, actor: User, ip_address: str | None = None) -> EmployeeConfirmation:
    with transaction.atomic():
        locked = EmployeeConfirmation.objects.select_for_update(of=('self',)).select_related('employee').get(pk=confirmation.pk)
        if locked.status != EmployeeConfirmation.STATUS_SCHEDULED:
            raise ConfirmationRefused(['Only a confirmation that has not taken effect yet can be cancelled.'], 409)
        locked.status = EmployeeConfirmation.STATUS_CANCELLED
        locked.save(update_fields=['status', 'updated_at'])
        audit(locked, 'employee_confirmation_cancelled', actor, ip_address)
        return locked


# ── A scheduled one: on its date, or earlier when HR no longer wants to wait ───

def _plan_of(confirmation: EmployeeConfirmation) -> ConfirmationPlan:
    """The stored request, checked again. `confirmation.employee` must be locked and fresh."""
    if confirmation.salary_structure is None:   # never fall back to the default: that is not what HR reviewed
        raise ConfirmationRefused(['The salary structure chosen for this confirmation no longer exists. Cancel it and confirm the employee again.'])
    plan = build_plan(confirmation.employee, effective_date=confirmation.effective_date, annual_ctc=confirmation.annual_ctc,
                      structure=confirmation.salary_structure, internship_dates=confirmation.internship_dates)
    if plan.problems:
        raise ConfirmationRefused(plan.problems)
    return plan


def apply_scheduled_now(confirmation: EmployeeConfirmation, actor: User, ip_address: str | None = None) -> EmployeeConfirmation:
    """Everything today; the salary still starts on the effective date."""
    if actor.pk == confirmation.employee_id:
        raise ConfirmationRefused(['You cannot confirm yourself. Ask another administrator.'], 403)
    with transaction.atomic():
        locked = EmployeeConfirmation.objects.select_for_update(of=('self',)).select_related('salary_structure', 'created_by').get(pk=confirmation.pk)
        if locked.status != EmployeeConfirmation.STATUS_SCHEDULED:
            raise ConfirmationRefused(['This confirmation is no longer waiting. Reload and check the record.'], 409)
        locked.employee = User.objects.select_for_update(of=('self',)).get(pk=locked.employee_id)
        _apply(locked, _plan_of(locked), actor, ip_address)
        return locked


def _apply_scheduled(confirmation_id, today: date) -> str:
    """'applied', 'failed' or 'skipped'. The row is locked and re-read, so two workers cannot confirm the same person twice."""
    with transaction.atomic():
        confirmation = EmployeeConfirmation.objects.select_for_update(skip_locked=True, of=('self',)).select_related('salary_structure', 'created_by').filter(
            pk=confirmation_id, status=EmployeeConfirmation.STATUS_SCHEDULED, effective_date__lte=today).first()
        if confirmation is None:
            return 'skipped'
        confirmation.employee = User.objects.select_for_update(of=('self',)).get(pk=confirmation.employee_id)
        told_before = confirmation.apply_error
        try:
            with transaction.atomic():
                if not may_confirm(confirmation.created_by):
                    raise ConfirmationRefused(['The person who scheduled this may no longer confirm employees. Cancel it and confirm the employee again.'])
                _apply(confirmation, _plan_of(confirmation), confirmation.created_by, is_scheduled=True)
            return 'applied'
        except (ConfirmationRefused, IntegrityError) as exc:
            reason = exc.problems[0] if isinstance(exc, ConfirmationRefused) else 'Its values clash with another record.'
        if reason[:300] != told_before:  # recorded and told once per cause, not at every retry
            EmployeeConfirmation.objects.filter(pk=confirmation.pk).update(apply_error=reason[:300], updated_at=timezone.now())
            confirmation.employee.refresh_from_db()
            audit(confirmation, 'employee_confirmation_not_applied', None)   # the cause stays on the record: a payroll message may name an amount
            transaction.on_commit(lambda: tell_creator(
                confirmation, 'Confirmation Could Not Take Effect', f'{confirmation.employee.full_name} was not confirmed: {reason}'))
        return 'failed'


def tell_creator(confirmation: EmployeeConfirmation, title: str, message: str) -> None:
    """A notice for the person who confirmed the employee. The reference opens that employee; the module "confirmation" would open their own page."""
    from apps.notifications.signals import _notify

    creator = confirmation.created_by
    if creator is not None and creator.is_available:
        _notify(creator, title, message, 'employee_confirmed', 'system', f'employee:{confirmation.employee.employee_id}')


def apply_due_confirmations(today: date | None = None) -> dict[str, int]:
    """Confirms everybody whose scheduled date has come. Safe to run as often as wanted. Somebody whose account is disabled waits, and is
    confirmed by the first run after it is enabled again."""
    today = today or timezone.localdate()
    counts = {'applied': 0, 'failed': 0, 'skipped': 0}
    due = EmployeeConfirmation.objects.filter(
        status=EmployeeConfirmation.STATUS_SCHEDULED, effective_date__lte=today, employee__login_disabled=False,
    ).order_by('effective_date', 'created_at')
    for confirmation_id in list(due.values_list('pk', flat=True)):
        try:
            counts[_apply_scheduled(confirmation_id, today)] += 1
        except Exception as exc:  # noqa: BLE001 - one broken record must not keep everybody else waiting
            logger.error('Scheduled confirmation %s could not be processed: %s', confirmation_id, type(exc).__name__)
            counts['failed'] += 1
    return counts

