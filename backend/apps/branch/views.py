import logging

from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.db.models.deletion import ProtectedError
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from core.permissions import has_perm as _has_perm
from core.responses import error, first_error, get_client_ip, success

from apps.accounts.models import AuditLog
from apps.branch.models import Branch, City, State
from apps.branch.serializers import BranchOptionSerializer, BranchSerializer, CitySerializer, StateSerializer
from apps.branch.services_cities import ensure_state_districts
from apps.branch.geo import coordinate_errors, location_warnings
from apps.branch.utils import (
    branch_assigned_employee_count, branch_employee_counts, generate_branch_code, sync_employee_branch_names,
)

logger = logging.getLogger(__name__)

_PERM_DENIED = 'You do not have permission to perform this action.'


def _branch_out_of_scope(user, branch) -> bool:
    """
    Non-org-wide users (no settings.edit — e.g. Branch Admin) may only edit
    their own assigned branch's record, never another one. settings.edit
    holders (system_admin) bypass this entirely, same as every other scope
    check in this codebase. Mirrors _employee_out_of_branch_scope in
    apps/accounts/views.py.
    """
    if _has_perm(user, 'settings.edit'):
        return False
    return (user.branch or '').strip().lower() != (branch.branch_name or '').strip().lower()


# ─── State & City (cascading dropdowns) ──────────────────────────────────────

class StateListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        states = State.objects.filter(is_active=True)
        return success('States retrieved successfully.', data=StateSerializer(states, many=True).data)


class CityListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, state_id):
        try:
            state = State.objects.get(pk=state_id, is_active=True)
        except State.DoesNotExist:
            return error('State not found.', http_status=status.HTTP_404_NOT_FOUND)
        # The City table holds only a short list of towns; add the state's other districts so every one can be chosen.
        ensure_state_districts(state)
        cities = state.cities.filter(is_active=True)
        return success('Cities retrieved successfully.', data=CitySerializer(cities, many=True).data)


# ─── Branch code preview ──────────────────────────────────────────────────────

class BranchPreviewCodeView(APIView):
    """Returns what branch code would be generated for a given city (preview only)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'branches.create'):
            return error(_PERM_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        city_id   = request.query_params.get('city_id')
        city_name = (request.query_params.get('city_name') or '').strip()

        if city_id:
            try:
                city_id = int(city_id)
            except (TypeError, ValueError):
                return error('city_id must be a valid integer.')
            try:
                city = City.objects.select_related('state').get(pk=city_id, is_active=True)
            except City.DoesNotExist:
                return error('City not found.', http_status=status.HTTP_404_NOT_FOUND)
            with transaction.atomic():
                code = generate_branch_code(city.name)
            return success(
                'Company Code preview generated.',
                data={'branch_code': code, 'city': city.name, 'state': city.state.name},
            )

        if city_name:
            # City not created yet (user is typing a new one) — the code only
            # depends on the name string, so preview it without a City row.
            with transaction.atomic():
                code = generate_branch_code(city_name)
            return success(
                'Company Code preview generated.',
                data={'branch_code': code, 'city': city_name, 'state': None},
            )

        return error('city_id or city_name query parameter is required.')


# ─── Branch CRUD ──────────────────────────────────────────────────────────────

class BranchListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        may_view = _has_perm(request.user, 'branches.view')
        # Hiring needs a Company Code (the Hire wizard's Employment step requires one), so whoever may hire can list them,
        # in the same scope, but as names only: without branches.view the list came back refused and the wizard's Company
        # code dropdown just said "No matches".
        names_only = not may_view and _has_perm(request.user, 'employees.create')
        if not (may_view or names_only):
            return error(_PERM_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        qs = Branch.objects.select_related('state', 'city', 'gst_registration', 'hr').all()
        # Same scoping already applied to editing a branch (_branch_out_of_scope)
        # and to every other module (employees, leave, attendance) — a
        # non-org-wide user (no settings.edit) only sees their own branch,
        # not every branch in the company.
        if not _has_perm(request.user, 'settings.edit') and request.user.branch:
            qs = qs.filter(branch_name__iexact=request.user.branch)
        if status_filter := request.query_params.get('status'):
            allowed_statuses = {Branch.STATUS_ACTIVE, Branch.STATUS_INACTIVE}
            if status_filter not in allowed_statuses:
                return error(f'status must be one of: {", ".join(sorted(allowed_statuses))}.')
            qs = qs.filter(status=status_filter)
        if state_id := request.query_params.get('state'):
            try:
                qs = qs.filter(state_id=int(state_id))
            except (TypeError, ValueError):
                return error('state filter must be a valid integer ID.')
        if city_id := request.query_params.get('city'):
            try:
                qs = qs.filter(city_id=int(city_id))
            except (TypeError, ValueError):
                return error('city filter must be a valid integer ID.')

        try:
            page_num  = max(1, int(request.query_params.get('page', 1)))
            page_size = min(50, max(1, int(request.query_params.get('page_size', 10))))
        except (ValueError, TypeError):
            page_num, page_size = 1, 10

        paginator = Paginator(qs, page_size)
        page_obj  = paginator.get_page(page_num)

        if names_only:
            results = BranchOptionSerializer(page_obj.object_list, many=True).data
        else:
            results = BranchSerializer(
                page_obj.object_list, many=True,
                context={'branch_counts': branch_employee_counts()},
            ).data

        return success('Company Codes retrieved successfully.', data={
            'count':       paginator.count,
            'page':        page_obj.number,
            'page_size':   page_size,
            'total_pages': paginator.num_pages,
            'results':     results,
        })

    def post(self, request):
        if not _has_perm(request.user, 'branches.create'):
            return error(_PERM_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        serializer = BranchSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)
        try:
            branch = serializer.save()
        except IntegrityError:
            return error(
                'A branch with this code already exists.',
                http_status=status.HTTP_409_CONFLICT,
            )
        AuditLog.objects.create(
            user=request.user, action='branch_created', module='branch',
            object_id=str(branch.pk),
            changes={'branch_code': branch.branch_code, 'branch_name': branch.branch_name},
            ip_address=get_client_ip(request),
        )
        logger.info('Branch "%s" created by %s', branch.branch_code, request.user.email)
        return success(
            'Company Code created successfully.',
            data=BranchSerializer(branch).data,
            http_status=status.HTTP_201_CREATED,
        )


class BranchDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_branch(self, pk):
        try:
            return Branch.objects.select_related('state', 'city', 'gst_registration').get(pk=pk)
        except Branch.DoesNotExist:
            return None

    def _cascade_hr(self, branch: Branch, old_hr_id) -> None:
        """When branch HR changes, update hr field for all employees in that branch
        who were pointing at the old HR (preserves manual overrides).
        """
        if branch.hr_id == old_hr_id:
            return
        from apps.accounts.models import User
        base_qs = User.objects.filter(branch__iexact=branch.branch_name, is_active=True)
        if branch.hr_id:
            base_qs = base_qs.exclude(pk=branch.hr_id)

        if branch.hr_id:
            # Update employees whose hr still points at the old HR value
            base_qs.filter(hr_id=old_hr_id).update(hr_id=branch.hr_id)
        else:
            base_qs.filter(hr_id=old_hr_id).update(hr=None)

    def get(self, request, pk):
        if not _has_perm(request.user, 'branches.view'):
            return error(_PERM_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        branch = self._get_branch(pk)
        if not branch:
            return error('Company Code not found.', http_status=status.HTTP_404_NOT_FOUND)
        if _branch_out_of_scope(request.user, branch):
            return error('Company Code not found.', http_status=status.HTTP_404_NOT_FOUND)
        return success('Company Code retrieved successfully.', data=BranchSerializer(branch).data)

    def put(self, request, pk):
        if not _has_perm(request.user, 'branches.edit'):
            return error(_PERM_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        branch = self._get_branch(pk)
        if not branch:
            return error('Company Code not found.', http_status=status.HTTP_404_NOT_FOUND)
        if _branch_out_of_scope(request.user, branch):
            return error(_PERM_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        old_hr_id = branch.hr_id
        old_name = branch.branch_name
        serializer = BranchSerializer(branch, data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)
        try:
            with transaction.atomic():
                updated = serializer.save()
                if updated.branch_name != old_name:
                    sync_employee_branch_names(updated)
        except IntegrityError:
            return error(
                'A branch with this name or code already exists.',
                http_status=status.HTTP_409_CONFLICT,
            )
        self._cascade_hr(updated, old_hr_id)
        AuditLog.objects.create(
            user=request.user, action='branch_updated', module='branch',
            object_id=str(updated.pk),
            changes={'branch_code': updated.branch_code, 'branch_name': updated.branch_name},
            ip_address=get_client_ip(request),
        )
        logger.info('Branch "%s" updated by %s', updated.branch_code, request.user.email)
        return success('Company Code updated successfully.', data=BranchSerializer(updated).data)

    def patch(self, request, pk):
        if not _has_perm(request.user, 'branches.edit'):
            return error(_PERM_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        branch = self._get_branch(pk)
        if not branch:
            return error('Company Code not found.', http_status=status.HTTP_404_NOT_FOUND)
        if _branch_out_of_scope(request.user, branch):
            return error(_PERM_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        old_hr_id = branch.hr_id
        old_name = branch.branch_name
        serializer = BranchSerializer(branch, data=request.data, partial=True)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)
        try:
            with transaction.atomic():
                updated = serializer.save()
                if updated.branch_name != old_name:
                    sync_employee_branch_names(updated)
        except IntegrityError:
            return error(
                'A branch with this name or code already exists.',
                http_status=status.HTTP_409_CONFLICT,
            )
        self._cascade_hr(updated, old_hr_id)
        AuditLog.objects.create(
            user=request.user, action='branch_updated', module='branch',
            object_id=str(updated.pk),
            changes={'branch_code': updated.branch_code, 'branch_name': updated.branch_name},
            ip_address=get_client_ip(request),
        )
        logger.info('Branch "%s" patched by %s', updated.branch_code, request.user.email)
        return success('Company Code updated successfully.', data=BranchSerializer(updated).data)

    def post(self, request, pk):
        return self.put(request, pk)

    def delete(self, request, pk):
        if not _has_perm(request.user, 'branches.delete'):
            return error(_PERM_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        branch = self._get_branch(pk)
        if not branch:
            return error('Company Code not found.', http_status=status.HTTP_404_NOT_FOUND)
        code = branch.branch_code

        # User.branch_fk is SET_NULL (and User.branch is free text), so deleting a Branch row never
        # raises ProtectedError on an employee's account — this explicit count is the only thing that
        # actually blocks deletion while employees are still assigned to it.
        employee_count = branch_assigned_employee_count(branch)
        if employee_count:
            return error(
                f'Cannot delete branch "{code}" — {employee_count} employee'
                f'{"s" if employee_count != 1 else ""} still assigned to it. '
                'Reassign or remove them before deleting this branch.',
                http_status=status.HTTP_409_CONFLICT,
            )

        try:
            branch.delete()
        except ProtectedError:
            return error(
                f'Cannot delete branch "{code}" — it is referenced by employee records. '
                'Reassign or remove them first.',
                http_status=status.HTTP_409_CONFLICT,
            )
        AuditLog.objects.create(
            user=request.user, action='branch_deleted', module='branch',
            object_id=str(branch.pk),
            changes={'branch_code': code, 'branch_name': branch.branch_name},
            ip_address=get_client_ip(request),
        )
        logger.info('Branch "%s" deleted by %s', code, request.user.email)
        return success(f'Company Code "{code}" deleted successfully.')


# ─── Branch Geofencing ───────────────────────────────────────────────────────

class BranchGeofencingView(APIView):
    """
    GET  /api/branch/branches/<pk>/geofencing/  — read current geofence config
    PUT  /api/branch/branches/<pk>/geofencing/  — set latitude, longitude, radius, enabled flag
    """

    permission_classes = [IsAuthenticated]

    def _get_branch(self, pk):
        try:
            return Branch.objects.get(pk=pk)
        except Branch.DoesNotExist:
            return None

    def get(self, request, pk):
        if not _has_perm(request.user, 'branches.view'):
            return error(_PERM_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        branch = self._get_branch(pk)
        if not branch:
            return error('Company Code not found.', http_status=status.HTTP_404_NOT_FOUND)
        return success('Geofencing config retrieved successfully.', data={
            'id':                   branch.pk,
            'branch_name':          branch.branch_name,
            'branch_code':          branch.branch_code,
            'latitude':             str(branch.latitude) if branch.latitude is not None else None,
            'longitude':            str(branch.longitude) if branch.longitude is not None else None,
            'allowed_radius_meters': branch.allowed_radius_meters,
            'geofencing_enabled':   branch.geofencing_enabled,
            'has_coordinates':      branch.has_coordinates,
        })

    def put(self, request, pk):
        if not _has_perm(request.user, 'branches.edit'):
            return error(_PERM_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        branch = self._get_branch(pk)
        if not branch:
            return error('Company Code not found.', http_status=status.HTTP_404_NOT_FOUND)
        if _branch_out_of_scope(request.user, branch):
            return error(_PERM_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        from rest_framework import serializers as drf_serializers

        class GeofencingSerializer(drf_serializers.Serializer):
            latitude              = drf_serializers.FloatField(required=False, allow_null=True)
            longitude             = drf_serializers.FloatField(required=False, allow_null=True)
            allowed_radius_meters = drf_serializers.IntegerField(min_value=10, max_value=5000, required=False)
            geofencing_enabled    = drf_serializers.BooleanField(required=False)

            def validate(self, attrs):
                lat = attrs.get('latitude')
                lon = attrs.get('longitude')
                problems = coordinate_errors(lat, lon)
                if problems:
                    raise drf_serializers.ValidationError(problems)
                return attrs

        serializer = GeofencingSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors,
                         http_status=status.HTTP_422_UNPROCESSABLE_ENTITY)

        data = serializer.validated_data
        if 'latitude'              in data: branch.latitude              = data['latitude']
        if 'longitude'             in data: branch.longitude             = data['longitude']
        if 'allowed_radius_meters' in data: branch.allowed_radius_meters = data['allowed_radius_meters']
        if 'geofencing_enabled'    in data: branch.geofencing_enabled    = data['geofencing_enabled']

        # Validate after applying: can't enable without coordinates (sent now or already on branch)
        if branch.geofencing_enabled and not branch.has_coordinates:
            return error(
                'Set latitude and longitude before enabling geofencing.',
                http_status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        branch.save(update_fields=['latitude', 'longitude', 'allowed_radius_meters', 'geofencing_enabled', 'updated_at'])

        AuditLog.objects.create(
            user=request.user, action='branch_geofencing_updated', module='branch',
            object_id=str(branch.pk),
            changes={
                'latitude':             str(branch.latitude),
                'longitude':            str(branch.longitude),
                'allowed_radius_meters': branch.allowed_radius_meters,
                'geofencing_enabled':   branch.geofencing_enabled,
            },
            ip_address=get_client_ip(request),
        )
        logger.info('Branch "%s" geofencing updated by %s', branch.branch_code, request.user.email)

        warnings = location_warnings(branch.latitude, branch.longitude, branch.state.name, branch.city.name)
        return success('Geofencing configuration updated successfully.', data={
            'location_warnings':     warnings,
            'id':                    branch.pk,
            'branch_name':           branch.branch_name,
            'branch_code':           branch.branch_code,
            'latitude':              str(branch.latitude) if branch.latitude is not None else None,
            'longitude':             str(branch.longitude) if branch.longitude is not None else None,
            'allowed_radius_meters': branch.allowed_radius_meters,
            'geofencing_enabled':    branch.geofencing_enabled,
            'has_coordinates':       branch.has_coordinates,
        })


# ─── Stats ────────────────────────────────────────────────────────────────────

class BranchStatsView(APIView):
    """
    Returns dashboard counts:
      total_employees, total_branches, total_active_branches,
      total_inactive_branches, total_cities
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'branches.view'):
            return error(_PERM_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        total_branches = Branch.objects.count()
        total_active = Branch.objects.filter(status=Branch.STATUS_ACTIVE).count()
        # Same definition as the per-branch counts and every other headcount (services_headcount): the Admin account
        # has no employee record, so it is not part of the workforce.
        from apps.accounts.services_headcount import current_workforce
        total_employees = current_workforce().count()
        total_cities = Branch.objects.values('city').distinct().count()
        return success('Company Code statistics retrieved successfully.', data={
            'total_employees': total_employees,
            'total_branches': total_branches,
            'total_active_branches': total_active,
            'total_inactive_branches': total_branches - total_active,
            'total_cities': total_cities,
        })


# ─── Distribution (bar graph) ─────────────────────────────────────────────────

class BranchDistributionView(APIView):
    """
    Returns employee count per branch for the bar chart.
    Response: [{"branch": "Bengaluru HQ", "employees": 4}, ...]
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'branches.view'):
            return error(_PERM_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        branch_counts = branch_employee_counts()

        branches = (
            Branch.objects
            .filter(status=Branch.STATUS_ACTIVE)
            .values('id', 'branch_name', 'branch_code')
        )
        data = sorted(
            [
                {
                    'branch': b['branch_name'],
                    'branch_code': b['branch_code'],
                    'employees': branch_counts.get(b['id'], 0),
                }
                for b in branches
            ],
            key=lambda x: x['employees'],
            reverse=True,
        )
        return success('Employee distribution by Company Code retrieved successfully.', data=data)


class BranchLocationCheckView(APIView):
    """
    POST /api/branch/branches/check-location/  {latitude, longitude, state, city}

    Used by the branch form while the admin types coordinates: says whether they are valid at all and, if so,
    whether they look wrong for the chosen state / city. Saves nothing.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not _has_perm(request.user, 'branches.view'):
            return error(_PERM_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        def _number(key):
            raw = request.data.get(key)
            if raw in (None, ''):
                return None
            try:
                return float(raw)
            except (TypeError, ValueError):
                return 'invalid'

        latitude, longitude = _number('latitude'), _number('longitude')
        if 'invalid' in (latitude, longitude):
            return error('Latitude and longitude must be numbers.', http_status=status.HTTP_400_BAD_REQUEST)

        errors = coordinate_errors(latitude, longitude)
        state = State.objects.filter(pk=request.data.get('state')).first() if request.data.get('state') else None
        city = City.objects.filter(pk=request.data.get('city')).first() if request.data.get('city') else None
        warnings = [] if errors else location_warnings(
            latitude, longitude, state.name if state else None, city.name if city else None,
        )
        return success('Location checked.', data={'is_valid': not errors, 'errors': errors, 'warnings': warnings})
