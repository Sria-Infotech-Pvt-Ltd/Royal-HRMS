"""Payslip queries: an employee raises one on their own dispatched payslip during its query window; branch HR / branch admins
(payroll.query_respond) and payroll admins answer it. Who sees and answers which query is apps/payroll/payslip_queries.py."""
import logging

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.pagination import paginate, paginated_data
from core.permissions import has_perm as _has_perm
from core.responses import error, get_client_ip, success

from apps.accounts.models import AuditLog
from apps.payroll.models import EmployeePayslip, PayslipQuery
from apps.payroll.notifications import notify_payslip_query_answered, notify_payslip_query_raised
from apps.payroll.payslip_queries import answerable_queries_q, can_answer_queries
from apps.payroll.serializers import PayslipQuerySerializer

logger = logging.getLogger(__name__)

MAX_TEXT_LENGTH = 2000
_RELATED = ('payslip', 'payslip__employee', 'payslip__cycle', 'payslip__cycle__branch', 'raised_by', 'resolved_by')
_STATUS_FILTERS = {'open': [PayslipQuery.STATUS_OPEN], 'resolved': [PayslipQuery.STATUS_RESOLVED],
                   'all': [PayslipQuery.STATUS_OPEN, PayslipQuery.STATUS_RESOLVED]}


def _branch_of(payslip) -> str:
    branch = payslip.cycle.branch
    return branch.branch_name if branch else ''


class PayslipQueryListView(APIView):
    """GET: the queries this person answers (?status=open|resolved|all, default open; ?cycle=<id>), or with ?mine=1, or for
    someone who answers none, the queries they raised themselves (?payslip=<id>). POST: an employee raises a query."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        params = request.query_params
        if can_answer_queries(request.user) and params.get('mine') != '1':
            statuses = _STATUS_FILTERS.get(params.get('status', 'open'), _STATUS_FILTERS['open'])
            queries = PayslipQuery.objects.filter(answerable_queries_q(request.user), status__in=statuses)
            if params.get('cycle'):
                queries = queries.filter(payslip__cycle_id=params['cycle'])
            queries = queries.order_by('status', '-created_at')  # open first, newest first
        else:
            queries = PayslipQuery.objects.filter(raised_by=request.user).order_by('-created_at')
            if params.get('payslip'):
                queries = queries.filter(payslip_id=params['payslip'])
        page_obj, paginator = paginate(queries.select_related(*_RELATED), request)
        return success('Queries retrieved.', paginated_data(
            paginator, page_obj, PayslipQuerySerializer(page_obj.object_list, many=True).data))

    def post(self, request):
        if not _has_perm(request.user, 'payroll.view_own'):
            return error('You do not have permission to view payslips.', http_status=403)

        payslip_id = request.data.get('payslip')
        description = str(request.data.get('description', '')).strip()
        if not payslip_id or not description:
            return error('payslip and description are required.')
        if len(description) > MAX_TEXT_LENGTH:
            return error(f'Please keep the query under {MAX_TEXT_LENGTH} characters.')

        payslip = get_object_or_404(EmployeePayslip.objects.select_related('cycle', 'cycle__branch'),
                                    pk=payslip_id, employee=request.user)
        if payslip.status not in [EmployeePayslip.STATUS_SENT, EmployeePayslip.STATUS_ACKNOWLEDGED]:
            return error('Queries can only be raised on sent payslips.')
        if payslip.query_deadline and timezone.now() > payslip.query_deadline:
            return error('The query window for this payslip has closed.')

        with transaction.atomic():
            query = PayslipQuery.objects.create(payslip=payslip, raised_by=request.user, description=description)
            payslip.status = EmployeePayslip.STATUS_QUERIED
            payslip.save(update_fields=['status', 'updated_at'])
            AuditLog.objects.create(
                user=request.user, action='payslip_query_raised', module='payroll', object_id=str(query.pk),
                branch=_branch_of(payslip), changes={'payslip': str(payslip.pk), 'cycle': str(payslip.cycle_id)},
                ip_address=get_client_ip(request),
            )
        notify_payslip_query_raised(query)
        logger.info('Payslip query %s raised on payslip %s', query.pk, payslip.pk)
        return success('Query raised.', PayslipQuerySerializer(query).data, http_status=201)


class PayslipQueryResolveView(APIView):
    """Branch HR / branch admin or payroll admin answers an open query within their scope; the payslip becomes 'resolved'."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not can_answer_queries(request.user):
            return error('You cannot answer payslip queries.', http_status=403)
        # Out of scope reads as not found, so a query id from another branch reveals nothing.
        query = get_object_or_404(PayslipQuery.objects.filter(answerable_queries_q(request.user)).select_related(*_RELATED), pk=pk)
        if query.status != PayslipQuery.STATUS_OPEN:
            return error('This query has already been answered.')
        resolution_note = str(request.data.get('resolution_note', '')).strip()
        if not resolution_note:
            return error('resolution_note is required.')
        if len(resolution_note) > MAX_TEXT_LENGTH:
            return error(f'Please keep the answer under {MAX_TEXT_LENGTH} characters.')

        with transaction.atomic():
            query.status = PayslipQuery.STATUS_RESOLVED
            query.resolved_by = request.user
            query.resolution_note = resolution_note
            query.save(update_fields=['status', 'resolved_by', 'resolution_note', 'updated_at'])
            payslip = query.payslip
            if payslip.status == EmployeePayslip.STATUS_QUERIED:
                payslip.status = EmployeePayslip.STATUS_RESOLVED
                payslip.save(update_fields=['status', 'updated_at'])
            AuditLog.objects.create(
                user=request.user, action='payslip_query_resolved', module='payroll', object_id=str(query.pk),
                branch=_branch_of(payslip), changes={'payslip': str(payslip.pk), 'employee': str(payslip.employee_id)},
                ip_address=get_client_ip(request),
            )
        notify_payslip_query_answered(query)
        logger.info('Payslip query %s resolved', query.pk)
        return success('Query resolved.', PayslipQuerySerializer(query).data)
