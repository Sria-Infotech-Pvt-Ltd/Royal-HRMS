import logging
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated

from core.responses import success, error, first_error, get_client_ip
from core.permissions import has_perm as _has_perm
from apps.accounts.models import AuditLog
from apps.payroll.models import PayrollSettings
from apps.payroll.serializers import PayrollSettingsSerializer
from apps.payroll.views.shared import _is_admin

logger = logging.getLogger(__name__)

# The payroll committee check on calculated pay (services_committee.py). A payroll admin runs payroll, so they must not be able
# to switch off the check on their own run: only a settings admin may change these, and every change is audited.
COMMITTEE_FIELDS = ('committee_approval_enabled', 'committee_l1_required_approvals')


class PayrollSettingsView(APIView):
    """GET — return current settings (create defaults if none exist).
       PUT — update settings. HR admin and system_admin only; the committee fields need a settings admin."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        settings_obj, _ = PayrollSettings.objects.get_or_create(
            pk=PayrollSettings.objects.values_list('pk', flat=True).first()
            or '00000000-0000-0000-0000-000000000001',
            defaults={
                'id': '00000000-0000-0000-0000-000000000001',
            },
        )
        serializer = PayrollSettingsSerializer(settings_obj)
        return success('Payroll settings retrieved.', serializer.data)

    def put(self, request):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can update payroll settings.', http_status=403)

        settings_obj = PayrollSettings.objects.first()
        if settings_obj is None:
            settings_obj = PayrollSettings()

        serializer = PayrollSettingsSerializer(settings_obj, data=request.data, partial=True)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))

        before = {field: getattr(settings_obj, field) for field in COMMITTEE_FIELDS}
        committee_changes = {
            field: value for field, value in serializer.validated_data.items()
            if field in COMMITTEE_FIELDS and before[field] != value
        }
        if committee_changes and not _is_admin(request.user):
            return error('Only a settings administrator can change payroll committee approval.', http_status=403)

        serializer.save()
        logger.info('Payroll settings updated by %s', request.user.email)
        if committee_changes:
            AuditLog.objects.create(
                user=request.user, action='payroll_committee_settings_changed', module='payroll',
                object_id=str(settings_obj.pk),
                changes={'before': {field: before[field] for field in committee_changes}, 'after': committee_changes},
                ip_address=get_client_ip(request),
            )
        return success('Payroll settings updated.', serializer.data)
