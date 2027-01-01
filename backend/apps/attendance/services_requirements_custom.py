"""
Requirements HR creates themselves ("custom requirements"): the employee confirms a statement HR wrote (a safety briefing, a code
of conduct ...). They behave like the built-in ones everywhere else: a mode (off / warn / block), a deadline, waivers, the
who-is-missing report and the clock-in gate all work on the key.

Who one applies to is narrowed by `scope` (branches, org units, designations, named employees; empty = everyone). Changing the statement clears
the confirmations, so people confirm the new wording. Archiving switches the requirement off and keeps its history.
"""
from __future__ import annotations

import datetime
import uuid

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from apps.attendance.models import AttendanceCustomRequirement, AttendanceRequirement, AttendanceRequirementConfirmation
from apps.attendance.services_requirements_registry import Requirement

CUSTOM_PREFIX = 'custom_'
CONFIRM_URL = '/dashboard/my-attendance'
MAX_ACTIVE = 50
MAX_LABEL = 120
MAX_STATEMENT = 1000
MAX_SCOPE_ENTRIES = 100
SCOPE_KEYS = ('branches', 'orgUnits', 'designations', 'employees')
AUDIT_MODULE = 'attendance'


class CustomRequirementError(ValueError):
    """A user-facing validation problem (shown as a 400)."""


def new_key() -> str:
    return CUSTOM_PREFIX + uuid.uuid4().hex   # 7 + 32 characters, within the 40 of AttendanceRequirement.key


def clean_scope(scope) -> dict:
    """Keep only the known lists, as de-duplicated strings; raise when something is not a list or is too long."""
    if scope in (None, ''):
        return {}
    if not isinstance(scope, dict):
        raise CustomRequirementError('Who it applies to is not valid.')
    cleaned = {}
    for key in SCOPE_KEYS:
        values = scope.get(key) or []
        if not isinstance(values, list) or len(values) > MAX_SCOPE_ENTRIES:
            raise CustomRequirementError('Who it applies to is not valid.')
        unique = list(dict.fromkeys(str(value).strip() for value in values if str(value).strip()))
        if any(len(value) > 100 for value in unique):
            raise CustomRequirementError('Who it applies to is not valid.')
        if key == 'employees':
            try:
                unique = [str(uuid.UUID(value)) for value in unique]
            except ValueError as exc:
                raise CustomRequirementError('Who it applies to is not valid.') from exc
        if unique:
            cleaned[key] = unique
    return cleaned


def applicable_ids(scope: dict, employee_ids: list) -> set:
    """The people among `employee_ids` this scope applies to (a few queries, whatever the number of people)."""
    users = get_user_model().objects.filter(pk__in=employee_ids)
    if scope.get('branches'):
        users = users.filter(branch_fk_id__in=scope['branches'])
    if scope.get('designations'):
        users = users.filter(designation__in=scope['designations'])
    if scope.get('employees'):
        users = users.filter(pk__in=scope['employees'])
    matching = set(users.values_list('pk', flat=True))
    if scope.get('orgUnits') and matching:
        from apps.accounts.models import Placement

        today = timezone.localdate()
        in_units = Placement.objects.filter(
            employee_id__in=matching, effective_from__lte=today, position__org_unit_id__in=scope['orgUnits'],
        ).exclude(effective_to__lt=today).values_list('employee_id', flat=True)
        matching &= set(in_units)
    return matching


def _as_requirement(row: AttendanceCustomRequirement) -> Requirement:
    def evaluate(employee_ids: list) -> dict:
        applies = applicable_ids(row.scope or {}, employee_ids)
        confirmed = set(
            AttendanceRequirementConfirmation.objects.filter(requirement=row, employee_id__in=applies).values_list('employee_id', flat=True)
        )
        return {pk: (pk in confirmed) if pk in applies else None for pk in employee_ids}

    return Requirement(row.key, row.label, CONFIRM_URL, evaluate)


def custom_requirements() -> tuple:
    return tuple(_as_requirement(row) for row in AttendanceCustomRequirement.objects.filter(is_archived=False))


def custom_requirement_for(key: str):
    if not key.startswith(CUSTOM_PREFIX):
        return None
    row = AttendanceCustomRequirement.objects.filter(key=key).first()
    return _as_requirement(row) if row else None


def _audit(request, action: str, row: AttendanceCustomRequirement, changes: dict) -> None:
    from apps.accounts.models import AuditLog
    from core.responses import get_client_ip

    AuditLog.objects.create(
        user=request.user, action=action, module=AUDIT_MODULE, object_id=str(row.pk), changes={'key': row.key, **changes},
        ip_address=get_client_ip(request),
    )


def _clean_text(label: str, statement: str) -> tuple:
    label, statement = (label or '').strip(), (statement or '').strip()
    if not 3 <= len(label) <= MAX_LABEL:
        raise CustomRequirementError(f'Give the requirement a name of 3 to {MAX_LABEL} characters.')
    if not 10 <= len(statement) <= MAX_STATEMENT:
        raise CustomRequirementError(f'Write what the employee confirms, in 10 to {MAX_STATEMENT} characters.')
    return label, statement


def _check_scope_exists(scope: dict) -> None:
    from apps.accounts.models import OrgUnit
    from apps.branch.models import Branch

    for key, model in (('branches', Branch), ('orgUnits', OrgUnit), ('employees', get_user_model())):
        wanted = set(scope.get(key, []))
        try:
            found = {str(pk) for pk in model.objects.filter(pk__in=wanted).values_list('pk', flat=True)} if wanted else set()
        except (ValueError, TypeError) as exc:   # an id of the wrong shape
            raise CustomRequirementError('Who it applies to is not valid.') from exc
        if wanted - found:
            raise CustomRequirementError('One of the chosen branches, org units or employees no longer exists.')


@transaction.atomic
def create_custom(request, label: str, statement: str, scope) -> AttendanceCustomRequirement:
    label, statement = _clean_text(label, statement)
    scope = clean_scope(scope)
    _check_scope_exists(scope)
    if AttendanceCustomRequirement.objects.filter(is_archived=False).count() >= MAX_ACTIVE:
        raise CustomRequirementError(f'You can have at most {MAX_ACTIVE} custom requirements. Archive one you no longer need.')
    row = AttendanceCustomRequirement.objects.create(
        key=new_key(), label=label, statement=statement, scope=scope, created_by=request.user,
    )
    AttendanceRequirement.objects.get_or_create(key=row.key, defaults={'updated_by': request.user})   # starts OFF
    _audit(request, 'attendance_requirement_created', row, {'label': label, 'scope': scope})
    return row


@transaction.atomic
def update_custom(request, row: AttendanceCustomRequirement, label: str, statement: str, scope) -> AttendanceCustomRequirement:
    if row.is_archived:
        raise CustomRequirementError('This requirement is archived.')
    label, statement = _clean_text(label, statement)
    scope = clean_scope(scope)
    _check_scope_exists(scope)
    reworded = statement != row.statement
    changes = {'label': [row.label, label], 'scope': [row.scope, scope], 'statement_changed': reworded}
    row.label, row.statement, row.scope = label, statement, scope
    row.save()
    if reworded:
        AttendanceRequirementConfirmation.objects.filter(requirement=row).delete()   # everyone confirms the new wording
    _audit(request, 'attendance_requirement_edited', row, changes)
    return row


@transaction.atomic
def archive_custom(request, row: AttendanceCustomRequirement) -> None:
    if row.is_archived:
        raise CustomRequirementError('This requirement is already archived.')
    row.is_archived = True
    row.save(update_fields=['is_archived', 'updated_at'])
    AttendanceRequirement.objects.filter(key=row.key).update(mode=AttendanceRequirement.MODE_OFF, updated_at=timezone.now())
    _audit(request, 'attendance_requirement_archived', row, {})


def confirm(request, key: str) -> AttendanceRequirementConfirmation:
    """The signed-in employee confirms a custom requirement that applies to them (once; confirming again changes nothing)."""
    row = AttendanceCustomRequirement.objects.filter(key=key, is_archived=False).first()
    if row is None or request.user.pk not in applicable_ids(row.scope or {}, [request.user.pk]):
        raise CustomRequirementError('This requirement is not on your checklist.')
    confirmation, created = AttendanceRequirementConfirmation.objects.get_or_create(
        employee=request.user, requirement=row, defaults={'confirmed_at': timezone.now()},
    )
    if created:
        _audit(request, 'attendance_requirement_confirmed', row, {'employee': str(request.user.pk)})
    return confirmation


def options() -> dict:
    """What HR can narrow by: branches, org units and the designations in use."""
    from apps.accounts.models import OrgUnit
    from apps.branch.models import Branch

    designations = (
        get_user_model().objects.filter(is_active=True, login_disabled=False).exclude(designation='')
        .values_list('designation', flat=True).distinct().order_by('designation')
    )
    return {
        'branches': [{'id': str(pk), 'name': name} for pk, name in Branch.objects.order_by('branch_name').values_list('pk', 'branch_name')],
        'orgUnits': [{'id': str(pk), 'name': name} for pk, name in OrgUnit.objects.order_by('name').values_list('pk', 'name')],
        'designations': list(designations),
    }


def search_employees(queryset, search: str, limit: int = 20) -> list:
    """Active people matching a name, employee code or email, for the "specific employees" picker (names only, newest names first by A-Z)."""
    from django.db.models import Q

    search = (search or '').strip()[:100]
    if search:
        queryset = queryset.filter(Q(full_name__icontains=search) | Q(employee_id__icontains=search) | Q(email__icontains=search))
    return [
        {'id': str(pk), 'name': name or code, 'code': code}
        for pk, name, code in queryset.order_by('full_name', 'pk').values_list('pk', 'full_name', 'employee_id')[:limit]
    ]


def details(row: AttendanceCustomRequirement) -> dict:
    chosen = (row.scope or {}).get('employees') or []
    named = get_user_model().objects.filter(pk__in=chosen).values_list('pk', 'full_name', 'employee_id') if chosen else []
    return {
        'statement': row.statement, 'scope': row.scope or {}, 'createdAt': row.created_at.isoformat(),
        'scopeEmployees': [{'id': str(pk), 'name': name or code, 'code': code} for pk, name, code in named],
    }
