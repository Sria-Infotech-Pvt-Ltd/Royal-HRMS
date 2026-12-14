"""GET admin/attestation/ - the HR work list of enrolled phones whose key proof is not verified (scoped to the manager's branch)."""
from django.db.models import Count

from apps.auto_attendance.models import AutoDevice, EmployeeAutoEligibility
from apps.auto_attendance.services import rules
from apps.auto_attendance.services.scope import scope_branch_id
from apps.auto_attendance.views.admin_views import AdminAPIView
from apps.auto_attendance.views.base import mapped
from core.pagination import paginate, paginated_data
from core.responses import success


class AdminAttestationView(AdminAPIView):
    @mapped
    def get(self, request):
        self.require_manage(request)
        eligible = EmployeeAutoEligibility.objects.filter(effective_to__isnull=True, is_enabled=True)
        branch_id = scope_branch_id(request.user)
        if branch_id is not None:
            eligible = eligible.filter(monitoring_branch_id=branch_id)
        devices = AutoDevice.objects.filter(revoked_at__isnull=True, registry__employee_id__in=eligible.values('employee_id'))
        counts = {row['attestation_status']: row['total'] for row in devices.values('attestation_status').annotate(total=Count('id'))}
        wanted = request.query_params.get('status')
        listed = devices.filter(attestation_status=wanted) if wanted else devices.exclude(attestation_status='VERIFIED')
        page, paginator = paginate(listed.select_related('registry__employee').order_by('-registered_at'), request)
        rows = [
            {'employeeId': str(d.registry.employee_id), 'name': d.registry.employee.full_name, 'status': d.attestation_status,
             'reasons': (d.attestation_detail or {}).get('reasons', []), 'attestedAt': d.attested_at, 'registeredAt': d.registered_at,
             'model': (d.metadata or {}).get('model')}
            for d in page
        ]
        return success('Device attestation.', {'mode': rules.get('attestation_mode'), 'counts': counts, **paginated_data(paginator, page, rows)})
