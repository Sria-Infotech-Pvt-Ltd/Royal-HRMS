"""
Payroll Celery tasks.

Registered in CELERY_BEAT_SCHEDULE (config/settings.py) for periodic execution.
"""
from __future__ import annotations

import logging

from celery import shared_task

logger = logging.getLogger(__name__)

REMINDER_HOURS = 24


@shared_task(bind=True, max_retries=3, default_retry_delay=300)
def send_payroll_approval_reminders(self):
    """
    Daily task: find payroll cycles stuck in ATTENDANCE_PENDING for more than
    REMINDER_HOURS and send a reminder bell + email to each manager who still
    hasn't approved their row. Runs once per active company (see
    apps.tenants.utils.run_for_all_tenants — this task has no single tenant
    of its own, it's scheduled, not dispatched from a request).

    Idempotent — re-running sends another reminder, which is the intended
    behaviour for a daily nudge. Does not fire for cycles created less than
    REMINDER_HOURS ago (the initial notification covers those).
    """
    from apps.tenants.models import MODULE_PAYROLL
    from apps.tenants.utils import run_for_all_tenants

    def _run_for_one_tenant():
        from datetime import timedelta

        from django.utils import timezone

        from apps.payroll.models import ManagerAttendanceApproval, PayrollCycle
        from apps.payroll.notifications import _notify, _send_email

        threshold = timezone.now() - timedelta(hours=REMINDER_HOURS)
        cycles = PayrollCycle.objects.filter(
            status=PayrollCycle.STATUS_ATTENDANCE_PENDING,
            created_at__lte=threshold,
        ).select_related('branch')

        reminded_count = 0
        for cycle in cycles:
            month_label = cycle.cycle_start.strftime('%B %Y')
            ref_id = str(cycle.id)

            pending_rows = ManagerAttendanceApproval.objects.filter(
                cycle=cycle, approved_at__isnull=True,
            ).select_related('manager')

            for row in pending_rows:
                manager = row.manager
                if not manager or not manager.is_active:
                    continue
                _notify(
                    manager,
                    'Reminder: Payroll Approval Pending',
                    f'Your attendance sign-off for {month_label} payroll is still pending. Please approve at your earliest.',
                    ref_id,
                )
                _send_email(manager, 'payroll_l1_approval_required', {
                    'manager_name': manager.full_name or manager.email,
                    'month':        month_label,
                    'cycle_start':  cycle.cycle_start.strftime('%d %b %Y'),
                    'cycle_end':    cycle.cycle_end.strftime('%d %b %Y'),
                    'pay_date':     cycle.pay_date.strftime('%d %b %Y'),
                })
                reminded_count += 1

        return {'reminded': reminded_count}

    try:
        result = run_for_all_tenants(
            _run_for_one_tenant, task_name='send_payroll_approval_reminders', required_module=MODULE_PAYROLL,
        )
        logger.info('send_payroll_approval_reminders: %s', result)
        return result
    except Exception as exc:
        logger.error('send_payroll_approval_reminders failed: %s', exc, exc_info=True)
        raise self.retry(exc=exc)





# ── Automatic payroll cycles (Payroll Settings → auto_cycle_mode) ─────────────
# Off by default. The job only CREATES the cycle (and later closes paid ones);
# attendance approval (L1 / L2), the attendance gate, processing, Dispatch and
# Mark Paid stay manual, with their existing permissions.

def payroll_period(settings_obj, year: int, month: int) -> tuple:
    """(start, end, pay_date) of the payroll period ending in `month` — the same rule as
    the Run Payroll wizard (frontend PayrollPeriodStep.computeDates)."""
    import calendar
    import datetime
    days = calendar.monthrange(year, month)[1]
    end_day = min(getattr(settings_obj, 'cycle_end_day', None) or days, days)
    start_cfg = getattr(settings_obj, 'cycle_start_day', None) or 1
    sy, sm = year, month
    if start_cfg > end_day:
        sy, sm = (year - 1, 12) if month == 1 else (year, month - 1)
    start = datetime.date(sy, sm, min(start_cfg, calendar.monthrange(sy, sm)[1]))
    end = datetime.date(year, month, end_day)
    pay = datetime.date(year, month, min(getattr(settings_obj, 'pay_day', None) or 30, days))
    return start, end, pay


def due_period(settings_obj, today) -> tuple:
    """The latest period that has ended (its end is before today)."""
    start, end, pay = payroll_period(settings_obj, today.year, today.month)
    if end >= today:
        y, m = (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)
        start, end, pay = payroll_period(settings_obj, y, m)
    return start, end, pay


def _system_admin():
    from apps.accounts.models import User
    return (User.objects.filter(is_active=True, role__name='system_admin')
            .order_by('date_joined', 'pk').first())


def cycle_creator(branch) -> tuple:
    """(user, rule). Company-wide: the System Admin. Branch: the branch's active Branch
    Admin with payroll.create (earliest account first, for a consistent choice), else the
    System Admin. user is None only when the company has no active System Admin."""
    from apps.accounts.models import User
    from core.permissions import has_perm
    if branch is not None:
        for u in (User.objects.filter(is_active=True, role__can_manage_branch=True, branch=branch.branch_name)
                  .exclude(role__name='system_admin').select_related('role').order_by('date_joined', 'pk')):
            if has_perm(u, 'payroll.create'):
                return u, 'branch_admin'
        return _system_admin(), 'system_admin_fallback'
    return _system_admin(), 'system_admin'


def payroll_hr_recipients() -> list:
    """Users with payroll.edit for every branch (HR / System Admin) — who hears about
    automatic-payroll problems."""
    from apps.accounts.models import User
    from core.permissions import has_perm
    from apps.payroll.services_payroll_approval import payroll_branch_ids
    return [u for u in User.objects.filter(is_active=True).exclude(role__isnull=True).select_related('role')
            if has_perm(u, 'payroll.edit') and payroll_branch_ids(u) is None]


def notify_payroll_hr(title: str, message: str, ref_id: str = '') -> None:
    from apps.payroll.notifications import _notify
    for u in payroll_hr_recipients():
        _notify(u, title, message, ref_id)


def _payroll_branches(cycle_end) -> list:
    """Active branches with at least one active employee whose salary is in force on cycle_end."""
    from apps.accounts.models import User
    from apps.branch.models import Branch
    from apps.payroll.services_salary_components import applicable_configs
    staff = dict(User.objects.filter(is_active=True).exclude(role__name='system_admin').exclude(branch='')
                 .values_list('id', 'branch'))
    with_salary = {staff[i] for i in applicable_configs(list(staff), cycle_end)}
    return list(Branch.objects.filter(status=Branch.STATUS_ACTIVE, branch_name__in=with_salary)
                .order_by('branch_name'))


def create_due_cycles(today=None) -> dict:
    """One company: create the cycle(s) for the period that has just ended, from the day
    after it ends until the pay date. Never twice: an existing cycle for the same branch
    and period — including one HR cancelled — is never recreated, and the overlap rule of
    manual creation applies. Runs under a row lock on Payroll Settings, so overlapping
    job runs can't both create."""
    import datetime
    from django.db import transaction
    from django.utils import timezone
    from apps.payroll.models import PayrollCycle, PayrollSettings
    from apps.payroll.views.cycles import create_payroll_cycle

    today = today or timezone.localdate()
    settings_obj = PayrollSettings.objects.first()
    mode = getattr(settings_obj, 'auto_cycle_mode', '') or ''
    if not mode:
        return {'mode': 'off'}
    start, end, pay = due_period(settings_obj, today)
    if today > max(pay, end + datetime.timedelta(days=1)):
        return {'mode': mode, 'period': [str(start), str(end)], 'skipped': 'past pay date'}
    targets = [None] if mode == PayrollSettings.AUTO_CYCLES_COMPANY else _payroll_branches(end)
    out = {'mode': mode, 'period': [str(start), str(end)], 'created': [], 'existing': [], 'overlap': [],
           'failed': []}
    for branch in targets:
        label = branch.branch_name if branch else 'company-wide'
        try:
            with transaction.atomic():
                PayrollSettings.objects.select_for_update().filter(pk=settings_obj.pk).first()
                if PayrollCycle.objects.filter(branch=branch, cycle_start=start, cycle_end=end).exists():
                    out['existing'].append(label)                    # created before, or cancelled by HR
                    continue
                creator, rule = cycle_creator(branch)
                if creator is None:
                    raise RuntimeError('The company has no active System Admin account to own the cycle.')
                cycle, clash = create_payroll_cycle(
                    user=creator, cycle_start=start, cycle_end=end, pay_date=pay, branch_obj=branch,
                    notes='Created automatically at the end of the payroll period.',
                    audit_extra={'source': 'automatic', 'creator_rule': rule,
                                 'creator': creator.employee_id or creator.email})
            if clash:
                out['overlap'].append(label)                         # e.g. a company-wide cycle exists
                continue
            out['created'].append(label)
            if rule == 'system_admin_fallback':
                notify_payroll_hr(
                    'Payroll Cycle Created Without a Branch Admin',
                    f'The payroll cycle for {label} ({start:%d %b %Y} – {end:%d %b %Y}) was created automatically '
                    f'under the System Admin account: the branch has no active Branch Admin with payroll access.',
                    str(cycle.pk))
        except Exception as exc:
            logger.exception('Automatic payroll cycle for %s failed', label)
            out['failed'].append(label)
            notify_payroll_hr(
                'Automatic Payroll Cycle Failed',
                f'The payroll cycle for {label} ({start:%d %b %Y} – {end:%d %b %Y}) could not be created '
                f'automatically: {exc}. Create it from Payroll → Run Payroll.')
    return out


def close_paid_cycles(now=None) -> dict:
    """One company (automatic cycles on): close Paid cycles whose query window has passed
    and that have no open payslip query. Unpaid cycles are never closed, and Mark Paid
    keeps refusing closed cycles."""
    from django.utils import timezone
    from apps.accounts.models import AuditLog
    from apps.payroll.models import PayrollCycle, PayrollSettings, PayslipQuery
    settings_obj = PayrollSettings.objects.first()
    if not getattr(settings_obj, 'auto_cycle_mode', ''):
        return {'mode': 'off'}
    now = now or timezone.now()
    closed = []
    for cycle in (PayrollCycle.objects.filter(status=PayrollCycle.STATUS_PAID, query_window_closes_at__isnull=False,
                                              query_window_closes_at__lt=now)
                  .exclude(payslips__queries__status=PayslipQuery.STATUS_OPEN).select_related('branch').distinct()):
        updated = PayrollCycle.objects.filter(pk=cycle.pk, status=PayrollCycle.STATUS_PAID).update(
            status=PayrollCycle.STATUS_CLOSED, updated_at=now)
        if updated:
            AuditLog.objects.create(
                user=None, action='payroll_cycle_closed', module='payroll', object_id=str(cycle.pk),
                changes={'source': 'automatic', 'from': PayrollCycle.STATUS_PAID,
                         'query_window_closed_at': cycle.query_window_closes_at.isoformat()},
                branch=cycle.branch.branch_name if cycle.branch else '')
            closed.append(str(cycle.pk))
    return {'closed': closed}


def deem_expired_payslips(now=None, cycle=None) -> dict:
    """
    One company: acknowledge — as 'deemed', never as the employee — every payslip that is
    still Sent, was sent on/after the company switched deemed acknowledgement on, whose own
    query window has closed, and that has no open query. Payslips with an open query are
    left as they are (blocked until HR resolves every query); other payslips of the cycle
    are handled on their own. Amounts, cycles and every other status are untouched.

    Idempotent and safe to overlap: the rows are locked (skip_locked) and re-checked as
    still Sent inside one transaction, so a payslip is acknowledged — and audited — once.
    `cycle` limits it to one cycle (the salary-transfer screen calls it before checking).
    """
    from django.db import connection, transaction
    from django.db.models import Q
    from django.utils import timezone
    from apps.accounts.models import AuditLog
    from apps.payroll.models import EmployeePayslip, PayrollCycle, PayrollSettings, PayslipQuery
    settings_obj = PayrollSettings.objects.first()
    if not settings_obj or not settings_obj.deemed_ack_enabled or not settings_obj.deemed_ack_from:
        return {'mode': 'off'}
    now = now or timezone.now()
    due = (EmployeePayslip.objects
           .filter(status=EmployeePayslip.STATUS_SENT, cycle__status=PayrollCycle.STATUS_QUERY_WINDOW_OPEN,
                   sent_at__gte=settings_obj.deemed_ack_from)
           .filter(Q(query_deadline__lt=now)
                   | Q(query_deadline__isnull=True, cycle__query_window_closes_at__lt=now))
           .exclude(pk__in=PayslipQuery.objects.filter(status=PayslipQuery.STATUS_OPEN).values('payslip_id')))
    if cycle is not None:
        due = due.filter(cycle=cycle)
    company = getattr(getattr(connection, 'tenant', None), 'company_code', '') or connection.schema_name
    done = {}
    with transaction.atomic():
        rows = list(due.select_for_update(skip_locked=True, of=('self',))
                    .select_related('employee', 'cycle', 'cycle__branch'))
        if not rows:
            return {'deemed': 0}
        EmployeePayslip.objects.filter(pk__in=[r.pk for r in rows], status=EmployeePayslip.STATUS_SENT).update(
            status=EmployeePayslip.STATUS_ACKNOWLEDGED, acknowledged_at=now,
            acknowledgement_source=EmployeePayslip.ACK_SOURCE_DEEMED, updated_at=now)
        from apps.payroll.models import cycle_references
        refs = cycle_references({r.cycle for r in rows})
        for r in rows:
            done.setdefault(r.cycle_id, (r.cycle, []))[1].append(r)
        for c, slips in done.values():
            AuditLog.objects.create(
                user=None, action='payslips_deemed_acknowledged', module='payroll', object_id=str(c.pk),
                branch=c.branch.branch_name if c.branch_id else '',
                changes={
                    'source': EmployeePayslip.ACK_SOURCE_DEEMED, 'acknowledged_at': now.isoformat(),
                    'company': company, 'cycle_reference': refs.get(c.pk, ''),
                    'cycle_period': f'{c.cycle_start.isoformat()} to {c.cycle_end.isoformat()}',
                    'query_window_closes_at': c.query_window_closes_at.isoformat() if c.query_window_closes_at else None,
                    'payslips': [{'payslip_id': str(p.pk), 'employee_code': p.employee.employee_id or '',
                                  'query_deadline': p.query_deadline.isoformat() if p.query_deadline else None}
                                 for p in slips],
                })
    return {'deemed': sum(len(v[1]) for v in done.values())}


@shared_task(bind=True, max_retries=3, default_retry_delay=600)
def deem_acknowledge_expired_payslips(self):
    """Every 15 minutes, every company with the payroll module (does nothing where it is off)."""
    from apps.tenants.models import MODULE_PAYROLL
    from apps.tenants.utils import run_for_all_tenants
    try:
        return run_for_all_tenants(deem_expired_payslips, task_name='deem_acknowledge_expired_payslips',
                                   required_module=MODULE_PAYROLL)
    except Exception as exc:
        logger.error('deem_acknowledge_expired_payslips failed: %s', exc, exc_info=True)
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=3, default_retry_delay=600)
def create_scheduled_payroll_cycles(self):
    """Daily, every company with the payroll module and automatic cycles on."""
    from apps.tenants.models import MODULE_PAYROLL
    from apps.tenants.utils import run_for_all_tenants
    try:
        result = run_for_all_tenants(create_due_cycles, task_name='create_scheduled_payroll_cycles',
                                     required_module=MODULE_PAYROLL)
        logger.info('create_scheduled_payroll_cycles: %s', result)
        return result
    except Exception as exc:
        logger.error('create_scheduled_payroll_cycles failed: %s', exc, exc_info=True)
        raise self.retry(exc=exc)


def _prepay_reminder_for_tenant():
    from apps.payroll.services_prepay_reminder import run_scheduled
    return run_scheduled()


@shared_task(bind=True, max_retries=0)
def send_prepayroll_reminders(self):
    """Every 15 minutes: companies with the Pre-Payroll Reminder on send it once it is
    due (N days before the period ends, after the reminder time). Each person is
    reminded at most once per period per day, so the repeated runs send nothing more."""
    from apps.tenants.models import MODULE_PAYROLL
    from apps.tenants.utils import run_for_all_tenants
    try:
        return run_for_all_tenants(_prepay_reminder_for_tenant, task_name='send_prepayroll_reminders',
                                   required_module=MODULE_PAYROLL)
    except Exception as exc:
        logger.error('send_prepayroll_reminders failed: %s', exc, exc_info=True)


@shared_task(bind=True, max_retries=3, default_retry_delay=600)
def close_scheduled_payroll_cycles(self):
    """Hourly, every company with the payroll module and automatic cycles on."""
    from apps.tenants.models import MODULE_PAYROLL
    from apps.tenants.utils import run_for_all_tenants
    try:
        return run_for_all_tenants(close_paid_cycles, task_name='close_scheduled_payroll_cycles',
                                   required_module=MODULE_PAYROLL)
    except Exception as exc:
        logger.error('close_scheduled_payroll_cycles failed: %s', exc, exc_info=True)
        raise self.retry(exc=exc)


def store_payslip_pdfs(cycle_id: str) -> dict:
    """One company: store the PDF of every dispatched payslip of the cycle that has none.
    Failures are reported to HR; the PDF is then built on first download instead."""
    from django.db.models import Q
    from apps.payroll.models import EmployeePayslip
    from apps.payroll.views.ecr import ensure_payslip_pdf
    done, failed = 0, []
    for slip in (EmployeePayslip.objects.filter(cycle_id=cycle_id).exclude(status=EmployeePayslip.STATUS_DRAFT)
                 .filter(Q(payslip_pdf='') | Q(payslip_pdf__isnull=True)).select_related('employee', 'cycle')):
        try:
            ensure_payslip_pdf(slip)
            done += 1
        except Exception:
            logger.exception('Payslip PDF failed for payslip %s', slip.pk)
            failed.append(slip.employee.employee_id or str(slip.employee_id))
    if failed:
        notify_payroll_hr('Payslip PDFs Not Generated',
                          f'{len(failed)} payslip PDF(s) could not be generated after Dispatch '
                          f'({", ".join(failed[:10])}). Employees can still download them — the PDF is built '
                          'when they open it.', str(cycle_id))
    return {'generated': done, 'failed': len(failed)}


@shared_task(bind=True, max_retries=2, default_retry_delay=300)
def generate_payslip_pdfs(self, schema_name: str, cycle_id: str):
    """After Dispatch: store each payslip's PDF (one company, from the dispatching request)."""
    from apps.tenants.utils import run_in_tenant
    return run_in_tenant(schema_name, lambda: store_payslip_pdfs(cycle_id))
