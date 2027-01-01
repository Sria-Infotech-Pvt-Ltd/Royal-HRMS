"""Payroll committee approval (L1) of a calculated payroll cycle: the maker-checker step before payslips go to employees.

Flow: payroll is calculated (cycle status payslips_generated) -> committee members review the totals and each approve or send
back -> once PayrollSettings.committee_l1_required_approvals members have approved, the payslips may be dispatched. A send-back
stops the review until the payroll is recalculated, and every recalculation clears the review (its decisions covered figures that
no longer exist; they stay as history with is_current=False).

Dispatch is the only way out of payslips_generated, and the salary transfer and "mark as paid" both need dispatched payslips, so
gating dispatch (dispatch_block_reason) gates the money. Who may decide is defined once here, for the views, the dispatch gate and
the notifications alike.
"""
from __future__ import annotations

import logging
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, Sum
from django.utils import timezone

from core.permissions import has_perm

logger = logging.getLogger(__name__)

COMMITTEE_PERMISSION = 'payroll.committee_approve'
LEVEL_1 = 1
MAX_REQUIRED_APPROVALS = 10
# Notification reference prefixes; the frontend (lib/notificationRoutes.ts) opens a different page for each.
REVIEW_REFERENCE_PREFIX = 'committee:'
DECISION_REFERENCE_PREFIX = 'committee-decision:'
# Cycles whose payslips were calculated and not cancelled: the ones a "previous cycle" comparison can use.
_CALCULATED_STATUSES = ('payslips_generated', 'query_window_open', 'paid', 'closed')


class CommitteeDecisionError(Exception):
    """A decision that may not be recorded. The message is written for the person and safe to show."""

    def __init__(self, message: str, http_status: int = 400):
        super().__init__(message)
        self.message = message
        self.http_status = http_status


def payroll_settings():
    from apps.payroll.models import PayrollSettings
    return PayrollSettings.objects.first()


def is_enabled(settings_obj=None) -> bool:
    settings_obj = settings_obj if settings_obj is not None else payroll_settings()
    return bool(settings_obj and settings_obj.committee_approval_enabled)


def required_approvals(settings_obj=None) -> int:
    settings_obj = settings_obj if settings_obj is not None else payroll_settings()
    return max(1, settings_obj.committee_l1_required_approvals) if settings_obj else 1


def is_member(user) -> bool:
    return has_perm(user, COMMITTEE_PERMISSION)


def in_branch_scope(user, cycle) -> bool:
    """The rule for running payroll: a settings admin covers every Company Code, anyone else only cycles of their own."""
    from apps.payroll.views.shared import _is_admin, _resolve_user_branch

    if _is_admin(user):
        return True
    branch = _resolve_user_branch(user)
    return branch is not None and cycle.branch_id == branch.pk


def can_view(user, cycle) -> bool:
    """Payroll staff (payroll.view) and committee members, each within their Company Code scope."""
    return (has_perm(user, 'payroll.view') or is_member(user)) and in_branch_scope(user, cycle)


def current_decisions(cycle):
    return cycle.committee_decisions.filter(level=LEVEL_1, is_current=True).select_related('member')


def dispatch_block_reason(cycle) -> str | None:
    """Why this cycle's payslips may not be sent to employees yet, or None when they may."""
    if not is_enabled() or cycle.committee_l1_approved_at:
        return None
    if current_decisions(cycle).filter(is_approved=False).exists():
        return 'The payroll committee sent this payroll back. Correct it and recalculate, then the committee reviews it again.'
    return 'The payroll committee has not approved this payroll yet. Payslips can be dispatched once it is approved.'


def access_error(user, cycle) -> str | None:
    """Why `user` may not act on this cycle as a committee member at all (HTTP 403), or None."""
    if not is_member(user):
        return 'You are not on the payroll committee.'
    if not in_branch_scope(user, cycle):
        return 'This payroll belongs to another Company Code.'
    return None


def decision_block_reason(user, cycle, settings_obj=None) -> str | None:
    """Why `user` may not approve or send back this cycle right now, or None when they may."""
    from apps.payroll.models import PayrollCycle

    denied = access_error(user, cycle)
    if denied:
        return denied
    if not is_enabled(settings_obj):
        return 'Payroll committee approval is switched off.'
    if cycle.status != PayrollCycle.STATUS_PAYSLIPS_GENERATED:
        return 'This payroll is not waiting for committee review.'
    if cycle.committee_l1_approved_at:
        return 'The committee has already approved this payroll.'
    if user.pk in (cycle.created_by_id, cycle.processed_by_id):
        return 'You prepared this payroll, so another committee member must review it.'
    decisions = list(current_decisions(cycle))
    if any(not decision.is_approved for decision in decisions):
        return 'This payroll was sent back. It must be recalculated before the committee reviews it again.'
    if any(decision.member_id == user.pk for decision in decisions):
        return 'You have already approved this payroll.'
    return None


def cycle_totals(cycle) -> dict:
    totals = cycle.payslips.aggregate(
        payslip_count=Count('id'), gross=Sum('gross_earnings'), deductions=Sum('total_deductions'), net=Sum('net_pay'),
    )
    zero = Decimal('0.00')
    return {
        'payslip_count': totals['payslip_count'] or 0,
        'gross': totals['gross'] or zero,
        'deductions': totals['deductions'] or zero,
        'net': totals['net'] or zero,
    }


def previous_cycle_totals(cycle) -> dict | None:
    """The last calculated cycle before this one for the same Company Code, for the committee's month-on-month comparison."""
    from apps.payroll.models import PayrollCycle

    previous = (
        PayrollCycle.objects.filter(branch_id=cycle.branch_id, cycle_start__lt=cycle.cycle_start, status__in=_CALCULATED_STATUSES)
        .order_by('-cycle_start')
        .first()
    )
    if previous is None:
        return None
    totals = cycle_totals(previous)
    return {'cycle_start': previous.cycle_start, 'payslip_count': totals['payslip_count'], 'net': totals['net']}


def department_totals(cycle) -> list[dict]:
    """Headcount and net pay per department: enough to review the payroll without showing any one person's salary."""
    rows = (
        cycle.payslips.values('employee__department')
        .annotate(headcount=Count('id'), net=Sum('net_pay'))
        .order_by('employee__department')
    )
    return [{'department': row['employee__department'] or '', 'headcount': row['headcount'], 'net': row['net']} for row in rows]


def _audit(user, cycle, action: str, changes: dict, ip_address: str | None = None) -> None:
    from apps.accounts.models import AuditLog

    AuditLog.objects.create(
        user=user, action=action, module='payroll', object_id=str(cycle.id), changes=changes,
        branch=cycle.branch.branch_name if cycle.branch else '', ip_address=ip_address,
    )


def record_decision(user, cycle_id, *, is_approved: bool, note: str, ip_address: str | None = None):
    """Record one member's decision. Locks the cycle so two members, or a recalculation, cannot race the count.
    Returns (cycle, is_complete): is_complete is True when this approval reached the required number."""
    from apps.payroll.models import PayrollCommitteeDecision, PayrollCycle

    note = (note or '').strip()
    with transaction.atomic():
        cycle = PayrollCycle.objects.select_for_update(of=('self',)).select_related('branch').get(pk=cycle_id)
        denied = access_error(user, cycle)
        if denied:
            raise CommitteeDecisionError(denied, http_status=403)
        blocked = decision_block_reason(user, cycle)
        if blocked:
            raise CommitteeDecisionError(blocked, http_status=409)
        if not is_approved and not note:
            raise CommitteeDecisionError('Say what must be corrected before sending the payroll back.')

        totals = cycle_totals(cycle)
        PayrollCommitteeDecision.objects.create(
            cycle=cycle, level=LEVEL_1, member=user, is_approved=is_approved, note=note,
            payslip_count=totals['payslip_count'], net_pay_total=totals['net'],
        )
        is_complete = is_approved and current_decisions(cycle).filter(is_approved=True).count() >= required_approvals()
        if is_complete:
            cycle.committee_l1_approved_at = timezone.now()
            cycle.save(update_fields=['committee_l1_approved_at', 'updated_at'])
        _audit(
            user, cycle, 'payroll_committee_l1_approved' if is_approved else 'payroll_committee_l1_sent_back',
            {'note': note, 'payslip_count': totals['payslip_count'], 'net_pay_total': str(totals['net']),
             'committee_complete': is_complete},
            ip_address,
        )
        transaction.on_commit(lambda: _notify_decision(cycle, user, is_approved, is_complete, note))
    logger.info('Cycle %s: committee member %s %s', cycle.id, user.pk, 'approved' if is_approved else 'sent back')
    return cycle, is_complete


def on_payroll_calculated(cycle, actor, ip_address: str | None = None) -> None:
    """Call after every successful Process / Recalculate. Records who calculated it (they may not approve it), ends any committee
    review of the earlier figures, and asks the committee to review the new ones."""
    from apps.payroll.models import PayrollCycle

    with transaction.atomic():
        cycle = PayrollCycle.objects.select_for_update(of=('self',)).select_related('branch').get(pk=cycle.pk)
        reset_count = cycle.committee_decisions.filter(is_current=True).update(is_current=False)
        was_approved = cycle.committee_l1_approved_at is not None
        cycle.processed_by = actor
        cycle.processed_at = timezone.now()
        cycle.committee_l1_approved_at = None
        cycle.save(update_fields=['processed_by', 'processed_at', 'committee_l1_approved_at', 'updated_at'])
        if reset_count or was_approved:
            _audit(actor, cycle, 'payroll_committee_review_reset',
                   {'superseded_decisions': reset_count, 'was_approved': was_approved}, ip_address)
        if is_enabled():
            transaction.on_commit(lambda: _notify_review_required(cycle))


def on_payslip_edited(cycle, editor, ip_address: str | None = None) -> bool:
    """Call after a draft payslip's pay figures are edited. If the committee had already approved this payroll, that approval judged
    figures that no longer exist: it ends, the decisions stay as history, and the committee reviews again. True when an approval was reset."""
    from apps.payroll.models import PayrollCycle

    with transaction.atomic():
        cycle = PayrollCycle.objects.select_for_update(of=('self',)).select_related('branch').get(pk=cycle.pk)
        if cycle.committee_l1_approved_at is None:
            return False
        superseded = cycle.committee_decisions.filter(is_current=True).update(is_current=False)
        cycle.committee_l1_approved_at = None
        cycle.save(update_fields=['committee_l1_approved_at', 'updated_at'])
        _audit(editor, cycle, 'payroll_committee_review_reset',
               {'superseded_decisions': superseded, 'was_approved': True, 'reason': 'a payslip was edited after approval'}, ip_address)
        if is_enabled():
            transaction.on_commit(lambda: _notify_review_required(cycle))
    return True


def _notify_review_required(cycle) -> None:
    try:
        from apps.payroll.notifications import notify_committee_review_required
        notify_committee_review_required(cycle)
    except Exception:
        logger.exception('Failed to notify the payroll committee for cycle %s', cycle.id)


def _notify_decision(cycle, member, is_approved: bool, is_complete: bool, note: str) -> None:
    try:
        from apps.payroll.notifications import notify_committee_decision
        notify_committee_decision(cycle, member, is_approved=is_approved, is_complete=is_complete, note=note)
    except Exception:
        logger.exception('Failed to send the committee decision notice for cycle %s', cycle.id)
