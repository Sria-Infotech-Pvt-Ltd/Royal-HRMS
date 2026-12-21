"""HR's "Resend emails" on the Payslips step: the payslip email again, PDF attached, to each employee of a dispatched cycle
whose email did not go out (refused by the mail server, or never tried). See services_payslip_email. Refused while payslip
emails are switched off (PAYSLIP_EMAIL_ENABLED); a payslip whose email was skipped that way is never resent."""
import logging

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.payroll.models import PayrollCycle
from apps.payroll.notifications import email_payslips_again
from apps.payroll.services_payslip_email import (
    EMAILS_SWITCHED_OFF, payslip_emails_enabled, payslips_to_email_again, record_resend,
)
from apps.payroll.views.shared import _resolve_user_branch
from core.permissions import has_perm as _has_perm
from core.responses import error, get_client_ip, success

logger = logging.getLogger(__name__)


class ResendPayslipEmailsView(APIView):
    """Queue the emails on the same background thread as dispatch; the Payslips step shows each result as it lands."""

    permission_classes = [IsAuthenticated]

    def post(self, request, cycle_pk):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can resend payslip emails.', http_status=403)
        cycle = get_object_or_404(PayrollCycle, pk=cycle_pk)
        # The same branch scoping as the cycle's payslip list: without org-wide settings rights, only one's own branch.
        if not _has_perm(request.user, 'settings.edit'):
            branch = _resolve_user_branch(request.user)
            if branch is None or cycle.branch_id != branch.id:
                return error('Payroll cycle not found.', http_status=404)
        if not payslip_emails_enabled():
            return error(EMAILS_SWITCHED_OFF, http_status=409)

        with transaction.atomic():
            # One resend at a time per cycle: a second click waits until the first is recorded, then finds those payslips
            # already going out, so nobody is queued twice.
            cycle = PayrollCycle.objects.select_for_update().get(pk=cycle.pk)
            payslip_ids = payslips_to_email_again(cycle)
            if not payslip_ids:
                return error('Every dispatched payslip has been emailed or is still being sent.')
            record_resend(cycle, payslip_ids, request.user, get_client_ip(request))
            email_payslips_again(payslip_ids)

        logger.info('Payslip emails of cycle %s queued again for %s employee(s) by user %s',
                    cycle_pk, len(payslip_ids), request.user.pk)
        return success(f'Sending {len(payslip_ids)} payslip email(s) again.', {'count': len(payslip_ids)})
