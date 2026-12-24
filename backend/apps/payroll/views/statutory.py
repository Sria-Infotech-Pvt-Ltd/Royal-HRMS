import logging
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from django.db import transaction
from django.shortcuts import get_object_or_404

from core.responses import success, error, first_error, get_client_ip
from core.permissions import has_perm as _has_perm
from apps.accounts.models import AuditLog
from apps.payroll.models import StatutoryConfig
from apps.payroll.serializers import StatutoryConfigSerializer
from apps.branch.models import State

logger = logging.getLogger(__name__)

_READ_DENIED = 'You do not have permission to view statutory configuration.'
_READ_PERMISSIONS = ('payroll.view', 'payroll.edit', 'payroll.create', 'settings.edit')


def _can_read_statutory(user) -> bool:
    """Reading the PF/ESI/PT/LWF rules is for payroll and settings roles, not every logged-in employee (PAY-034)."""
    return any(_has_perm(user, code) for code in _READ_PERMISSIONS)


class StatutoryConfigListView(APIView):
    """List all state statutory configs / create one for a state."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _can_read_statutory(request.user):
            return error(_READ_DENIED, http_status=403)
        configs = StatutoryConfig.objects.select_related('state').order_by('state__name')
        serializer = StatutoryConfigSerializer(configs, many=True)
        return success('Statutory configs retrieved.', serializer.data)

    def post(self, request):
        if not _has_perm(request.user, 'payroll.create'):
            return error('Only HR admin can create statutory configs.', http_status=403)

        state_id = request.data.get('state')
        if StatutoryConfig.objects.filter(state_id=state_id).exists():
            return error('Statutory config for this state already exists. Use PUT to update.')

        serializer = StatutoryConfigSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))

        config = serializer.save()
        logger.info('StatutoryConfig created for state %s by %s', config.state.name, request.user.email)
        return success('Statutory config created.', StatutoryConfigSerializer(config).data, http_status=201)


class StatutoryConfigDetailView(APIView):
    """Retrieve / update statutory config for a state."""

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        if not _can_read_statutory(request.user):
            return error(_READ_DENIED, http_status=403)
        config = get_object_or_404(StatutoryConfig, pk=pk)
        return success('Statutory config retrieved.', StatutoryConfigSerializer(config).data)

    def put(self, request, pk):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can update statutory configs.', http_status=403)

        config = get_object_or_404(StatutoryConfig, pk=pk)
        before = StatutoryConfigSerializer(config).data
        serializer = StatutoryConfigSerializer(config, data=request.data, partial=True)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))

        with transaction.atomic():
            serializer.save()
            after = serializer.data
            changed = {
                field: {'before': before.get(field), 'after': value}
                for field, value in after.items()
                if field != 'updated_at' and before.get(field) != value
            }
            if changed:
                # These settings decide who pays PF, ESI, PT and LWF, so every change is on record.
                AuditLog.objects.create(
                    user=request.user,
                    action='statutory_config_updated',
                    module='payroll',
                    object_id=str(config.pk),
                    branch=request.user.branch,
                    ip_address=get_client_ip(request),
                    changes={'state': config.state.name, 'changes': changed},
                )
        logger.info('StatutoryConfig for %s updated by %s', config.state.name, request.user.email)
        return success('Statutory config updated.', after)


class StatutoryConfigByStateView(APIView):
    """GET statutory config by state ID (convenience endpoint for the frontend)."""

    permission_classes = [IsAuthenticated]

    def get(self, request, state_pk):
        if not _can_read_statutory(request.user):
            return error(_READ_DENIED, http_status=403)
        state = get_object_or_404(State, pk=state_pk)
        config = StatutoryConfig.objects.filter(state=state).first()
        if config is None:
            return error('No statutory config exists for this state yet.', http_status=404)
        return success('Statutory config retrieved.', StatutoryConfigSerializer(config).data)
