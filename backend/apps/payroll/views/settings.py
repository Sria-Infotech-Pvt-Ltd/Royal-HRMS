import logging
from django.db import transaction
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated

from core.responses import success, error, first_error, get_client_ip
from core.permissions import has_perm as _has_perm
from apps.accounts.models import AuditLog
from apps.payroll.models import PayrollSettings
from apps.payroll.serializers import PayrollSettingsSerializer
from apps.payroll.services_eps_ceiling import EpsCeilingRefused, latest_eps_ceiling, requested_change, save_eps_ceiling
from apps.payroll.views.shared import _is_admin

logger = logging.getLogger(__name__)

# The payroll committee check on calculated pay (services_committee.py). A payroll admin runs payroll, so they must not be able
# to switch off the check on their own run: only a settings admin may change these, and every change is audited.
COMMITTEE_FIELDS = ('committee_approval_enabled', 'committee_l1_required_approvals', 'separate_payroll_release_required')
# The "What Annual CTC includes" switches were removed: employer contributions are always paid on top of CTC.
ADMIN_FIELDS = COMMITTEE_FIELDS
# The dated EPS wage ceiling (services_eps_ceiling) is also a settings admin's change: it moves every employer PF split.
ADMIN_ONLY_MESSAGE = 'Only a settings administrator can change payroll committee approval or the EPS wage ceiling.'


def _refused(exc: EpsCeilingRefused):
    return error(str(exc), data={'errors': {exc.field: [str(exc)]}})


class PayrollSettingsView(APIView):
    """GET — return current settings (create defaults if none exist), with the EPS wage ceiling.
       PUT — update settings. HR admin and system_admin only; the committee fields and the EPS wage ceiling need a
       settings admin."""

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
        return success('Payroll settings retrieved.', {**serializer.data, **latest_eps_ceiling()})

    def put(self, request):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can update payroll settings.', http_status=403)

        settings_obj = PayrollSettings.objects.first()
        if settings_obj is None:
            settings_obj = PayrollSettings()

        serializer = PayrollSettingsSerializer(settings_obj, data=request.data, partial=True)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))

        before = {field: getattr(settings_obj, field) for field in ADMIN_FIELDS}
        admin_changes = {
            field: value for field, value in serializer.validated_data.items()
            if field in ADMIN_FIELDS and before[field] != value
        }
        try:
            eps_change = requested_change(request.data)
        except EpsCeilingRefused as exc:
            return _refused(exc)
        if (admin_changes or eps_change) and not _is_admin(request.user):
            return error(ADMIN_ONLY_MESSAGE, http_status=403)

        try:
            with transaction.atomic():
                serializer.save()
                if eps_change:
                    save_eps_ceiling(*eps_change, user=request.user, ip_address=get_client_ip(request))
        except EpsCeilingRefused as exc:
            return _refused(exc)
        logger.info('Payroll settings updated by user %s', request.user.pk)
        if admin_changes:
            AuditLog.objects.create(
                user=request.user, action='payroll_committee_settings_changed', module='payroll',
                object_id=str(settings_obj.pk),
                changes={'before': {field: before[field] for field in admin_changes}, 'after': admin_changes},
                ip_address=get_client_ip(request),
            )
        return success('Payroll settings updated.', {**serializer.data, **latest_eps_ceiling()})
