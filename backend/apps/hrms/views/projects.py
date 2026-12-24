"""
Projects & Timesheets ('projects' module, gated in apps.tenants.feature_gate).

/api/projects/
  GET POST          projects/                    list (HR: all · employee: own) · create
  GET               projects/suggest-code/?name= preview of the next automatic Project ID
  GET PATCH         projects/settings/           company Project ID format + timesheet policy
  GET               projects/employees/          employees the user may assign
  GET PATCH         projects/<id>/               detail · edit (the Project ID never changes)
  GET POST          projects/<id>/members/       assignments · assign one or many employees
  PATCH DELETE      projects/members/<id>/       end (or reopen) · delete an unused assignment

/api/timesheets/
  GET PUT           timesheets/day/?date=        my day: shift, expected hours, projects · save draft
  GET               timesheets/                  ?view=mine|approvals|all
  GET               timesheets/<id>/   timesheets/<id>/history/ (approver, manager, HR)
  POST              timesheets/<id>/submit|approve|reject|return|reopen/

Timesheet hours are for project tracking only — nothing here touches attendance, leave,
overtime or payroll. Every rule is enforced here; the frontend only displays.

Workflow: draft → submitted → approved / rejected (final) / returned (edit and resubmit).
HR with timesheets.approve may reopen an approved timesheet (→ returned) with a reason.
At submission the day's attendance is compared with the logged hours (attendance_check):
discrepancies above the company tolerance, or attendance that can't be relied on, need a
justification and flag the timesheet for the approver. Nothing is decided automatically.
"""
from __future__ import annotations

import datetime
import re
import uuid
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.db.models import Count, ProtectedError, Q, Sum
from django.db.models.functions import Upper
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.permissions import has_perm, is_branch_restricted
from core.responses import error, get_client_ip, success

from apps.hrms.models import (
    DURATION_FULL, REQ_APPROVED, LeaveRequest, Project, ProjectMember, ProjectSettings, Timesheet, TimesheetEntry,
)

MODULE = 'projects'
FORBIDDEN = 'You do not have permission to perform this action.'
PAGE_SIZE_MAX = 100
DAY_MINUTES = 24 * 60
MAX_TOLERANCE = 240         # attendance discrepancy tolerance, minutes
MAX_BACKDATE = 365          # backdating limit, days
CODE_RE = re.compile(r'^[A-Z0-9][A-Z0-9-]{1,29}$')
HOURS_RE = re.compile(r'^(\d{1,2}):([0-5]\d)$')
# Words that carry no meaning in a project name; ignored when building the ID prefix.
STOP_WORDS = {'a', 'an', 'and', 'the', 'of', 'for', 'to', 'in', 'on', 'at', 'by', 'with', 'or'}
OPEN_STATUSES = (Timesheet.STATUS_DRAFT, Timesheet.STATUS_RETURNED)    # the employee may edit these


class ProjectError(Exception):
    def __init__(self, message: str, field: str = '', status_code: int = 400):
        super().__init__(message)
        self.field = field
        self.status_code = status_code


def _bad(exc: ProjectError):
    return error(str(exc), data={exc.field: [str(exc)]} if exc.field else None, http_status=exc.status_code)


def _deny():
    return error(FORBIDDEN, http_status=status.HTTP_403_FORBIDDEN)


def _audit(request, action, obj_id, changes=None):
    from apps.accounts.models import AuditLog
    AuditLog.objects.create(user=request.user, action=action, module=MODULE, object_id=str(obj_id),
                            changes=changes or {}, ip_address=get_client_ip(request))


def _notify(user, title, message, ntype, reference_id='', created_by=None):
    if user is None:
        return
    from apps.notifications.signals import _notify as notify
    notify(user, title, message, ntype, MODULE, reference_id, created_by)


def _uuid(value) -> str | None:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        return None


def _date(value, field, *, required=False):
    if value in (None, ''):
        if required:
            raise ProjectError('This field is required.', field)
        return None
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError:
        raise ProjectError('Enter a valid date (YYYY-MM-DD).', field) from None


def _text(data, field, max_len, *, required=False) -> str:
    value = data.get(field)
    if value is None:
        value = ''
    if not isinstance(value, str):
        raise ProjectError('Enter text.', field)
    value = value.strip()
    if required and not value:
        raise ProjectError('This field is required.', field)
    if len(value) > max_len:
        raise ProjectError(f'Use at most {max_len} characters.', field)
    return value


def _page(request, qs, row):
    try:
        page = max(int(request.query_params.get('page', 1)), 1)
        size = min(max(int(request.query_params.get('page_size', 20)), 1), PAGE_SIZE_MAX)
    except ValueError:
        page, size = 1, 20
    total = qs.count()
    return {'results': [row(x) for x in qs[(page - 1) * size: page * size]], 'count': total, 'page': page,
            'page_size': size}


def _person(u):
    return {'id': str(u.pk), 'name': u.full_name or u.email, 'employee_id': u.employee_id or '',
            'branch': u.branch or '', 'department': u.department or ''} if u else None


def _hours(minutes) -> str:
    return str((Decimal(minutes or 0) / 60).quantize(Decimal('0.01')))


# ── Access ────────────────────────────────────────────────────────────────────

def _company_wide(user, perm) -> bool:
    """System Admin, or a role holding `perm` that is not limited to one branch."""
    if getattr(user, 'is_superuser', False) or has_perm(user, 'settings.edit'):
        return True
    return has_perm(user, perm) and not is_branch_restricted(user)


def can_manage_projects(user) -> bool:
    return _company_wide(user, 'projects.manage')


def can_manage_settings(user) -> bool:
    return _company_wide(user, 'projects.manage_settings')


def hr_scope_q(user, *perms) -> Q | None:
    """Q over User for the employees `user` may handle with any of `perms`; None = nobody.
    A branch-restricted role only reaches its own branch (nobody when its branch is blank)."""
    if getattr(user, 'is_superuser', False) or has_perm(user, 'settings.edit'):
        return Q()
    if not any(has_perm(user, p) for p in perms):
        return None
    if is_branch_restricted(user):
        branch = (getattr(user, 'branch', '') or '').strip()
        return Q(branch__iexact=branch) if branch else None
    return Q()


def _prefixed(q: Q, prefix: str) -> Q:
    out = Q()
    out.connector, out.negated = q.connector, q.negated
    for child in q.children:
        out.children.append(_prefixed(child, prefix) if isinstance(child, Q) else (prefix + child[0], child[1]))
    return out


def _in_scope(user, employee, *perms) -> bool:
    q = hr_scope_q(user, *perms)
    if q is None:
        return False
    from apps.accounts.models import User
    return User.objects.filter(q, pk=employee.pk).exists()


def can_view_projects(user) -> bool:
    return any(has_perm(user, p) for p in ('projects.view', 'projects.manage', 'projects.assign')) or \
        can_manage_projects(user)


def assign_scope(user):
    from apps.accounts.models import User
    q = hr_scope_q(user, 'projects.assign', 'projects.manage')
    return User.objects.none() if q is None else User.objects.filter(q, is_active=True).exclude(is_superuser=True)


# ── Project ID ────────────────────────────────────────────────────────────────

def code_prefix(name: str) -> str:
    """First letter of each meaningful word, uppercased: Career Buddy → CB,
    Project Management System → PMS. One word → its first three letters (Payroll → PAY).
    Digits and symbols are ignored; a name without letters gives PRJ."""
    words = re.findall(r'[A-Za-z]+', name or '')
    meaningful = [w for w in words if w.lower() not in STOP_WORDS] or words
    if not meaningful:
        return 'PRJ'
    if len(meaningful) == 1:
        return meaningful[0][:3].upper()
    return ''.join(w[0] for w in meaningful[:6]).upper()


def code_taken(code: str, exclude_id=None) -> bool:
    qs = Project.objects.annotate(uc=Upper('project_code')).filter(uc=code.upper())
    if exclude_id:
        qs = qs.exclude(pk=exclude_id)
    return qs.exists()


def next_auto_code(name: str, digits: int, start: int) -> tuple[str, int]:
    """(code, sequence) — the first free code from `start` on. A number taken by a manual
    ID is skipped, never duplicated; a number longer than the format is kept whole."""
    prefix = code_prefix(name)
    seq = max(int(start), 1)
    for _ in range(100000):
        code = f'{prefix}{str(seq).zfill(digits)}'
        if not code_taken(code):
            return code, seq
        seq += 1
    raise ProjectError('Could not generate a free Project ID. Enter one manually.', 'project_code')


def clean_manual_code(value) -> str:
    code = (value or '').strip().upper() if isinstance(value, str) else ''
    if not code:
        raise ProjectError('Enter a Project ID.', 'project_code')
    if not CODE_RE.match(code):
        raise ProjectError('Use 2–30 letters, digits or hyphens, starting with a letter or digit.', 'project_code')
    return code


# ── Projects ──────────────────────────────────────────────────────────────────

def clean_project(data, project: Project | None = None) -> dict:
    out = {}
    if project is None or 'name' in data:
        out['name'] = _text(data, 'name', 150, required=True)
    if project is None or 'description' in data:
        out['description'] = _text(data, 'description', 5000)
    for f in ('start_date', 'end_date'):
        if project is None or f in data:
            out[f] = _date(data.get(f), f)
    start = out.get('start_date', project.start_date if project else None)
    end = out.get('end_date', project.end_date if project else None)
    if start and end and end < start:
        raise ProjectError('The end date must be on or after the start date.', 'end_date')
    if 'status' in data or project is None:
        st = data.get('status') or Project.STATUS_ACTIVE
        if st not in dict(Project.STATUS_CHOICES):
            raise ProjectError('Choose a valid status.', 'status')
        out['status'] = st
    if 'allow_entries_when_inactive' in data:
        out['allow_entries_when_inactive'] = bool(data.get('allow_entries_when_inactive'))
    return out


def create_project(data, *, user) -> Project:
    fields = clean_project(data)
    mode = data.get('code_mode') or Project.ID_AUTO
    if mode not in (Project.ID_AUTO, Project.ID_MANUAL):
        raise ProjectError('Choose Auto Suggest or Manual Entry.', 'code_mode')
    with transaction.atomic():
        if mode == Project.ID_MANUAL:
            code, seq = clean_manual_code(data.get('project_code')), None
            if code_taken(code):
                raise ProjectError(f'Project ID {code} already exists.', 'project_code')
        else:
            # Lock the company sequence: two projects created at once get different numbers.
            ProjectSettings.get()
            cfg = ProjectSettings.objects.select_for_update().get(pk=1)
            code, seq = next_auto_code(fields['name'], cfg.suffix_digits, cfg.next_sequence)
            cfg.next_sequence = seq + 1
            cfg.save(update_fields=['next_sequence', 'updated_at'])
        try:
            with transaction.atomic():
                return Project.objects.create(project_code=code, code_mode=mode, sequence_number=seq,
                                              created_by=user, updated_by=user, **fields)
        except IntegrityError:
            raise ProjectError(f'Project ID {code} already exists.', 'project_code') from None


def project_out(p: Project, *, detail=False) -> dict:
    today = timezone.localdate()
    out = {
        'id': str(p.id), 'project_code': p.project_code, 'name': p.name, 'description': p.description,
        'start_date': p.start_date.isoformat() if p.start_date else None,
        'end_date': p.end_date.isoformat() if p.end_date else None, 'status': p.status,
        'allow_entries_when_inactive': p.allow_entries_when_inactive, 'code_mode': p.code_mode,
        'created_by': _person(p.created_by), 'created_at': p.created_at.isoformat(),
    }
    if hasattr(p, 'active_members'):
        out['active_members'] = p.active_members      # working on it today
        out['members'] = p.member_count               # today + starting later (not ended)
    if detail:
        approved = TimesheetEntry.objects.filter(project=p, timesheet__status=Timesheet.STATUS_APPROVED) \
            .aggregate(m=Sum('minutes'))['m']
        out['approved_hours'] = _hours(approved)
        # Any hours in any timesheet status — such a project can only be archived, never deleted.
        out['has_recorded_hours'] = TimesheetEntry.objects.filter(project=p).exists()
        not_ended = p.members.filter(Q(end_date__isnull=True) | Q(end_date__gte=today))
        out['active_members'] = not_ended.filter(start_date__lte=today).count()
        out['members'] = not_ended.count()
        out['assignments_total'] = p.members.count()          # incl. ended ones (all go with a delete)
        out['can_assign'] = p.status == Project.STATUS_ACTIVE
    return out


def _member_count_annotation():
    today = timezone.localdate()
    return Count('members', filter=Q(members__end_date__isnull=True) | Q(members__end_date__gte=today), distinct=True)


def _active_members_annotation():
    today = timezone.localdate()
    return Count('members', filter=Q(members__start_date__lte=today) &
                 (Q(members__end_date__isnull=True) | Q(members__end_date__gte=today)), distinct=True)


class ProjectListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Project.objects.select_related('created_by')
        if request.query_params.get('mine') == '1' or not can_view_projects(request.user):
            qs = qs.filter(pk__in=ProjectMember.objects.filter(employee=request.user).values('project_id'))
        st = request.query_params.get('status')
        if st:
            qs = qs.filter(status=st)
        q = (request.query_params.get('search') or '').strip()
        if q:
            qs = qs.filter(Q(project_code__icontains=q) | Q(name__icontains=q))
        qs = qs.annotate(active_members=_active_members_annotation(),
                         member_count=_member_count_annotation()).order_by('-created_at')
        return success('Projects.', _page(request, qs, project_out))

    def post(self, request):
        if not can_manage_projects(request.user):
            return _deny()
        try:
            p = create_project(request.data, user=request.user)
        except ProjectError as exc:
            return _bad(exc)
        _audit(request, 'project_created', p.pk, {'project_code': p.project_code, 'name': p.name,
                                                   'code_mode': p.code_mode})
        return success('Project created.', project_out(p, detail=True), status.HTTP_201_CREATED)


class ProjectCodeSuggestView(APIView):
    """A preview only: the number is taken when the project is actually created."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not can_manage_projects(request.user):
            return _deny()
        name = (request.query_params.get('name') or '').strip()
        if not name:
            return error('Enter the project name.', {'name': ['Enter the project name.']})
        cfg = ProjectSettings.get()
        try:
            code, seq = next_auto_code(name, cfg.suffix_digits, cfg.next_sequence)
        except ProjectError as exc:
            return _bad(exc)
        return success('Suggested Project ID.', {'suggested_code': code, 'prefix': code_prefix(name),
                                                 'sequence': seq, 'suffix_digits': cfg.suffix_digits})


def settings_out(cfg: ProjectSettings) -> dict:
    return {'suffix_digits': cfg.suffix_digits, 'next_sequence': cfg.next_sequence,
            'require_full_hours_to_submit': cfg.require_full_hours_to_submit,
            'discrepancy_tolerance_minutes': cfg.discrepancy_tolerance_minutes,
            'backdate_limit_days': cfg.backdate_limit_days,
            'updated_at': cfg.updated_at.isoformat() if cfg.updated_by_id else None,
            'updated_by': _person(cfg.updated_by)}


class ProjectSettingsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not (can_manage_settings(request.user) or can_manage_projects(request.user)):
            return _deny()
        return success('Project settings.', settings_out(ProjectSettings.get()))

    def patch(self, request):
        if not can_manage_settings(request.user):
            return _deny()
        data = request.data
        if 'next_sequence' in data:
            return error('The project sequence cannot be changed.', {'next_sequence': ['Read only.']})
        with transaction.atomic():
            ProjectSettings.get()
            cfg = ProjectSettings.objects.select_for_update().get(pk=1)
            before = settings_out(cfg)
            if 'suffix_digits' in data:
                try:
                    digits = int(data.get('suffix_digits'))
                except (TypeError, ValueError):
                    digits = 0
                if digits not in dict(ProjectSettings.SUFFIX_CHOICES):
                    return error('Choose 001, 0001 or 00001.', {'suffix_digits': ['Choose 3, 4 or 5 digits.']})
                cfg.suffix_digits = digits
            if 'require_full_hours_to_submit' in data:
                v = data.get('require_full_hours_to_submit')
                if not isinstance(v, bool):
                    return error('Enter true or false.', {'require_full_hours_to_submit': ['Enter true or false.']})
                cfg.require_full_hours_to_submit = v
            if 'discrepancy_tolerance_minutes' in data:
                v = data.get('discrepancy_tolerance_minutes')
                if isinstance(v, bool) or not isinstance(v, (int, str)) or not str(v).strip().isdigit()                         or not 0 <= int(v) <= MAX_TOLERANCE:
                    msg = f'Enter whole minutes from 0 to {MAX_TOLERANCE}.'
                    return error(msg, {'discrepancy_tolerance_minutes': [msg]})
                cfg.discrepancy_tolerance_minutes = int(v)
            if 'backdate_limit_days' in data:
                v = data.get('backdate_limit_days')
                if v in (None, ''):
                    cfg.backdate_limit_days = None              # no limit
                elif isinstance(v, bool) or not str(v).strip().isdigit() or not 1 <= int(v) <= MAX_BACKDATE:
                    msg = f'Enter whole days from 1 to {MAX_BACKDATE}, or leave it empty for no limit.'
                    return error(msg, {'backdate_limit_days': [msg]})
                else:
                    cfg.backdate_limit_days = int(v)
            cfg.updated_by = request.user
            cfg.save()
        keys = ('suffix_digits', 'require_full_hours_to_submit', 'discrepancy_tolerance_minutes',
                'backdate_limit_days')
        after = settings_out(cfg)
        _audit(request, 'project_settings_updated', cfg.pk,
               {'before': {k: before[k] for k in keys}, 'after': {k: after[k] for k in keys}})
        return success('Project settings saved.', settings_out(cfg))


class ProjectDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get(self, request, pk):
        p = get_object_or_404(Project.objects.select_related('created_by'), pk=pk)
        if not (can_view_projects(request.user) or p.members.filter(employee=request.user).exists()):
            return None
        return p

    def get(self, request, pk):
        p = self._get(request, pk)
        return success('Project.', project_out(p, detail=True)) if p else _deny()

    def patch(self, request, pk):
        if not can_manage_projects(request.user):
            return _deny()
        p = get_object_or_404(Project, pk=pk)
        code = request.data.get('project_code')
        if code is not None and str(code).strip().upper() != p.project_code.upper():
            return error('The Project ID cannot be changed after the project is created.',
                         {'project_code': ['Read only.']})
        try:
            fields = clean_project(request.data, p)
        except ProjectError as exc:
            return _bad(exc)
        changes = {k: [str(getattr(p, k)), str(v)] for k, v in fields.items() if getattr(p, k) != v}
        for k, v in fields.items():
            setattr(p, k, v)
        p.updated_by = request.user
        p.save()
        if changes:
            _audit(request, 'project_updated', p.pk, changes)
        return success('Project saved.', project_out(p, detail=True))

    def delete(self, request, pk):
        """Delete a project that was never used: no hours in any timesheet (draft,
        submitted, returned, approved or rejected). Its assignments, which hold no
        hours, go with it. A project with hours can only be archived.

        Checked under a row lock on the project, so hours saved while the delete
        waits are seen; the database foreign keys (PROTECT) are the final guard —
        if hours still slip in, nothing is deleted."""
        if not can_manage_projects(request.user):
            return _deny()
        try:
            with transaction.atomic():
                p = Project.objects.select_for_update(of=('self',)).select_related('created_by').filter(pk=pk).first()
                if p is None:
                    return error('Project not found. It may already have been deleted.',
                                 http_status=status.HTTP_404_NOT_FOUND)
                days = TimesheetEntry.objects.filter(project=p).values('timesheet').distinct().count()
                if days:
                    return error(f'Hours were recorded against {p.project_code} on {days} timesheet day(s), so it '
                                 'cannot be deleted. Archive it instead to keep the timesheet history.',
                                 http_status=status.HTTP_409_CONFLICT)
                members = list(ProjectMember.objects.filter(project=p).select_related('employee'))
                details = {
                    'project_code': p.project_code, 'name': p.name, 'status': p.status,
                    'description': (p.description or '')[:500],
                    'start_date': p.start_date.isoformat() if p.start_date else None,
                    'end_date': p.end_date.isoformat() if p.end_date else None,
                    'created_by': (p.created_by.full_name or p.created_by.email) if p.created_by else None,
                    'created_at': p.created_at.isoformat(),
                    'assignments_removed': len(members),
                    'assigned_employees': sorted({m.employee.employee_id or m.employee.email for m in members}),
                    'deleted_by': request.user.full_name or request.user.email,
                    'deleted_at': timezone.now().isoformat(),
                }
                ProjectMember.objects.filter(project=p).delete()
                p.delete()
                _audit(request, 'project_deleted', pk, details)
        except (ProtectedError, IntegrityError):
            return error('This project is in use (hours were just recorded) and was not deleted. '
                         'Archive it instead.', http_status=status.HTTP_409_CONFLICT)
        return success(f'Project {details["project_code"]} — {details["name"]} was deleted.')


# ── Assignments ───────────────────────────────────────────────────────────────

def member_out(m: ProjectMember) -> dict:
    today = timezone.localdate()
    return {'id': str(m.id), 'project': str(m.project_id), 'project_code': m.project.project_code,
            'project_name': m.project.name, 'employee': _person(m.employee),
            'start_date': m.start_date.isoformat(), 'end_date': m.end_date.isoformat() if m.end_date else None,
            'is_active': m.covers(today), 'upcoming': m.start_date > today,
            'assigned_by': _person(m.assigned_by), 'created_at': m.created_at.isoformat()}


def _overlaps(project, employee, start, end, exclude_id=None) -> bool:
    qs = ProjectMember.objects.filter(project=project, employee=employee)
    if exclude_id:
        qs = qs.exclude(pk=exclude_id)
    if end is not None:
        qs = qs.filter(start_date__lte=end)
    return qs.filter(Q(end_date__isnull=True) | Q(end_date__gte=start)).exists()


def _check_within_project(project, start, end):
    if project.start_date and start < project.start_date:
        raise ProjectError(f'The project starts on {project.start_date:%d %b %Y}.', 'start_date')
    if project.end_date and (end is None or end > project.end_date):
        raise ProjectError(f'The project ends on {project.end_date:%d %b %Y}; set an end date on or before it.',
                           'end_date')


def not_assignable_message(project: Project) -> str:
    label = dict(Project.STATUS_CHOICES).get(project.status, project.status)
    return (f'Employees can be assigned only to an Active project. {project.project_code} is {label}; '
            'make it Active to assign employees. Existing assignments are kept.')


def assign_members(project: Project, data, *, user) -> list[ProjectMember]:
    if project.status != Project.STATUS_ACTIVE:
        raise ProjectError(not_assignable_message(project))
    ids = data.get('employee_ids')
    if not isinstance(ids, list) or not ids:
        raise ProjectError('Choose at least one employee.', 'employee_ids')
    clean_ids = {_uuid(i) for i in ids}
    if None in clean_ids:
        raise ProjectError('One of the employees is not valid.', 'employee_ids')
    start = _date(data.get('start_date'), 'start_date', required=True)
    end = _date(data.get('end_date'), 'end_date')
    if end and end < start:
        raise ProjectError('The end date must be on or after the start date.', 'end_date')
    _check_within_project(project, start, end)
    employees = list(assign_scope(user).filter(pk__in=clean_ids))
    if len(employees) != len(clean_ids):
        raise ProjectError('You can assign only active employees you manage.', 'employee_ids', 403)
    with transaction.atomic():
        Project.objects.select_for_update().get(pk=project.pk)   # one assignment change per project at a time
        clashes = [e.full_name or e.email for e in employees if _overlaps(project, e, start, end)]
        if clashes:
            raise ProjectError(f'Already assigned to this project for these dates: {", ".join(sorted(clashes))}.',
                               'employee_ids')
        created = [ProjectMember.objects.create(project=project, employee=e, start_date=start, end_date=end,
                                                assigned_by=user) for e in employees]
    for m in created:
        _notify(m.employee, 'Assigned to a Project',
                f'You have been assigned to {project.project_code} — {project.name} from {start:%d %b %Y}.',
                'project_assigned', str(project.pk), user)
    return created


class ProjectMembersView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        p = get_object_or_404(Project, pk=pk)
        scope = hr_scope_q(request.user, 'projects.view', 'projects.assign', 'projects.manage')
        if scope is None:
            return _deny()
        qs = p.members.select_related('employee', 'project', 'assigned_by').filter(_prefixed(scope, 'employee__'))
        state = request.query_params.get('state')
        today = timezone.localdate()
        active_q = Q(start_date__lte=today) & (Q(end_date__isnull=True) | Q(end_date__gte=today))
        not_ended_q = Q(end_date__isnull=True) | Q(end_date__gte=today)
        if state == 'active':
            qs = qs.filter(active_q)
        elif state == 'current':            # active now or starting later
            qs = qs.filter(not_ended_q)
        elif state == 'ended':
            qs = qs.exclude(not_ended_q)
        elif state == 'inactive':
            qs = qs.exclude(active_q)
        q = (request.query_params.get('search') or '').strip()
        if q:
            qs = qs.filter(Q(employee__full_name__icontains=q) | Q(employee__employee_id__icontains=q))
        return success('Assignments.', _page(request, qs.order_by('employee__full_name', '-start_date'), member_out))

    def post(self, request, pk):
        if hr_scope_q(request.user, 'projects.assign', 'projects.manage') is None:
            return _deny()
        p = get_object_or_404(Project, pk=pk)
        try:
            created = assign_members(p, request.data, user=request.user)
        except ProjectError as exc:
            return _bad(exc)
        _audit(request, 'project_members_assigned', p.pk,
               {'employees': [m.employee.employee_id or str(m.employee_id) for m in created],
                'start_date': str(created[0].start_date), 'end_date': str(created[0].end_date)})
        return success(f'{len(created)} employee(s) assigned.', [member_out(m) for m in created],
                       status.HTTP_201_CREATED)


class ProjectMemberDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get(self, request, pk):
        m = get_object_or_404(ProjectMember.objects.select_related('project', 'employee', 'assigned_by'), pk=pk)
        return m if _in_scope(request.user, m.employee, 'projects.assign', 'projects.manage') else None

    def patch(self, request, pk):
        """End an assignment (end_date) or reopen it (end_date = null). History is kept."""
        m = self._get(request, pk)
        if m is None:
            return _deny()
        try:
            if 'end_date' not in request.data:
                raise ProjectError('Enter the end date.', 'end_date')
            end = _date(request.data.get('end_date'), 'end_date')
            if end and end < m.start_date:
                raise ProjectError('The end date must be on or after the start date.', 'end_date')
            if m.project.end_date and (end is None or end > m.project.end_date):
                raise ProjectError(f'The project ends on {m.project.end_date:%d %b %Y}.', 'end_date')
            extends = m.end_date is not None and (end is None or end > m.end_date)
            if extends and m.project.status != Project.STATUS_ACTIVE:
                raise ProjectError(not_assignable_message(m.project), 'end_date')
            with transaction.atomic():
                Project.objects.select_for_update().get(pk=m.project_id)
                if _overlaps(m.project, m.employee, m.start_date, end, exclude_id=m.pk):
                    raise ProjectError('This would overlap another assignment of the employee to this project.',
                                       'end_date')
                before = m.end_date
                m.end_date, m.ended_by = end, request.user
                m.save(update_fields=['end_date', 'ended_by', 'updated_at'])
        except ProjectError as exc:
            return _bad(exc)
        _audit(request, 'project_member_updated', m.pk, {'end_date': [str(before), str(end)],
                                                         'project': m.project.project_code})
        return success('Assignment saved.', member_out(m))

    def delete(self, request, pk):
        """Only an assignment that was never used in a timesheet; otherwise end it instead."""
        m = self._get(request, pk)
        if m is None:
            return _deny()
        used = TimesheetEntry.objects.filter(project=m.project, timesheet__employee=m.employee,
                                             timesheet__work_date__gte=m.start_date)
        if m.end_date:
            used = used.filter(timesheet__work_date__lte=m.end_date)
        if used.exists():
            return error('Hours were logged against this assignment. End it instead of deleting it.')
        _audit(request, 'project_member_deleted', m.pk, {'project': m.project.project_code,
                                                         'employee': m.employee.employee_id})
        m.delete()
        return success('Assignment deleted.')


class ProjectEmployeesView(APIView):
    """Employees the user may assign to projects (branch-limited for Branch Admins)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if hr_scope_q(request.user, 'projects.assign', 'projects.manage') is None:
            return _deny()
        qs = assign_scope(request.user)
        q = (request.query_params.get('search') or '').strip()
        if q:
            qs = qs.filter(Q(full_name__icontains=q) | Q(employee_id__icontains=q))
        for f in ('branch', 'department'):
            v = (request.query_params.get(f) or '').strip()
            if v:
                qs = qs.filter(**{f'{f}__iexact': v})
        # ?project=<id>: mark who already has a current (not ended) assignment to it, so the
        # picker can show them as assigned instead of failing on the overlap check later.
        assigned = {}
        pid = _uuid(request.query_params.get('project'))
        if pid:
            today = timezone.localdate()
            for m in ProjectMember.objects.filter(project_id=pid).filter(
                    Q(end_date__isnull=True) | Q(end_date__gte=today)).order_by('start_date'):
                assigned.setdefault(m.employee_id, m)
        out = []
        for u in qs.order_by('full_name'):
            row = _person(u)
            m = assigned.get(u.pk)
            if pid:
                row['assignment'] = {'start_date': m.start_date.isoformat(),
                                     'end_date': m.end_date.isoformat() if m.end_date else None} if m else None
            out.append(row)
        # Full list (already limited to the user's scope) so the picker's Select all covers everyone.
        return success('Employees.', out)


# ── Expected hours (shift on the date) ────────────────────────────────────────

def _shift_minutes(start, end) -> int:
    """Shift length in minutes; an end at or before the start runs past midnight
    (same rule as WorkingHoursPolicy.standard_working_hours)."""
    s = start.hour * 60 + start.minute
    e = end.hour * 60 + end.minute
    return (e - s) if e > s else (e + DAY_MINUTES - s)


def day_info(employee, day: datetime.date) -> dict:
    """The employee's shift and expected working minutes on `day`, through the same resolvers
    attendance uses: the shift assigned on that date (else the company working hours), the
    holiday calendar of their branch, their weekly offs on that date, and approved leave."""
    from core.cache_service import AttendanceSettingsCacheService, HolidayCacheService, ShiftCacheService, \
        WeeklyOffCacheService
    shift = ShiftCacheService.get_effective(employee, day)
    if shift.policy_code is None:
        cfg = AttendanceSettingsCacheService.get()
        if cfg is None or getattr(cfg, 'working_hours', None) is None:
            raise ProjectError('No shift is assigned to you and the company has no working hours set up. '
                               'Please contact HR.', 'date')
    brk = int(shift.break_minutes or 0)
    net = max(_shift_minutes(shift.start_time, shift.end_time) - brk, 0)
    info = {'shift_code': shift.policy_code or '', 'shift_start': shift.start_time, 'shift_end': shift.end_time,
            'break_minutes': brk, 'shift_minutes': net, 'holiday_name': ''}
    branch = getattr(employee, 'branch', '') or ''
    holidays = HolidayCacheService.get_holidays_with_names(day, day, branch)
    leave = (LeaveRequest.objects.filter(employee=employee, status=REQ_APPROVED, start_date__lte=day,
                                         end_date__gte=day).order_by('-created_at').first())
    if holidays:
        info.update(day_type=Timesheet.DAY_HOLIDAY, expected_minutes=0, holiday_name=holidays[0]['name'])
    elif day.strftime('%A').lower() in WeeklyOffCacheService.get_effective(employee, day):
        info.update(day_type=Timesheet.DAY_WEEKLY_OFF, expected_minutes=0)
    elif leave and leave.duration == DURATION_FULL:
        info.update(day_type=Timesheet.DAY_LEAVE, expected_minutes=0)
    elif leave:
        info.update(day_type=Timesheet.DAY_HALF_LEAVE, expected_minutes=net // 2)
    else:
        info.update(day_type=Timesheet.DAY_WORKING, expected_minutes=net)
    return info


def _apply_snapshot(ts: Timesheet, info: dict):
    ts.day_type = info['day_type']
    ts.shift_code = info['shift_code']
    ts.shift_start, ts.shift_end = info['shift_start'], info['shift_end']
    ts.break_minutes, ts.expected_minutes = info['break_minutes'], info['expected_minutes']


def _snapshot_info(ts: Timesheet) -> dict:
    return {'day_type': ts.day_type, 'shift_code': ts.shift_code, 'shift_start': ts.shift_start,
            'shift_end': ts.shift_end, 'break_minutes': ts.break_minutes, 'expected_minutes': ts.expected_minutes,
            'holiday_name': ''}


def info_out(info: dict) -> dict:
    t = lambda v: v.strftime('%H:%M') if v else None  # noqa: E731
    return {'day_type': info['day_type'], 'shift_code': info['shift_code'], 'shift_start': t(info['shift_start']),
            'shift_end': t(info['shift_end']), 'break_minutes': info['break_minutes'],
            'expected_minutes': info['expected_minutes'], 'expected_hours': _hours(info['expected_minutes']),
            'holiday_name': info.get('holiday_name', '')}


def loggable_projects(employee, day):
    """Projects the employee may log hours against on `day`: assigned on that date, and the
    project is active (or explicitly allows entries) and running on that date."""
    member_ids = [m.project_id for m in ProjectMember.objects.filter(employee=employee, start_date__lte=day)
                  .filter(Q(end_date__isnull=True) | Q(end_date__gte=day))]
    return (Project.objects.filter(pk__in=member_ids)
            .filter(Q(status=Project.STATUS_ACTIVE) | Q(allow_entries_when_inactive=True))
            .filter(Q(start_date__isnull=True) | Q(start_date__lte=day))
            .filter(Q(end_date__isnull=True) | Q(end_date__gte=day))
            .order_by('project_code'))


def parse_minutes(value, field) -> int:
    """Hours as a decimal (3, 2.5, 0.25) or H:MM (2:30) → whole minutes."""
    if isinstance(value, bool) or value in (None, ''):
        raise ProjectError('Enter the hours.', field)
    text = str(value).strip()
    m = HOURS_RE.match(text)
    if m:
        minutes = int(m.group(1)) * 60 + int(m.group(2))
    else:
        try:
            d = Decimal(text)
        except InvalidOperation:
            raise ProjectError('Enter hours like 2.5 or 2:30.', field) from None
        if not d.is_finite() or d.as_tuple().exponent < -2:
            raise ProjectError('Enter hours like 2.5 or 2:30.', field)
        exact = d * 60
        if exact != exact.to_integral_value():
            raise ProjectError('Hours must come to whole minutes (e.g. 0.25 = 15 minutes).', field)
        minutes = int(exact)
    if minutes <= 0:
        raise ProjectError('Hours must be more than zero.', field)
    if minutes > DAY_MINUTES:
        raise ProjectError('A day has at most 24 hours.', field)
    return minutes


TASK_MAX = 150


def clean_entries(employee, day, entries) -> list[tuple[Project, str, int, str]]:
    """(project, task, minutes, description) per row. A project may appear more than once, one row
    per distinct task (case-insensitive); with a single row the task stays optional."""
    if not isinstance(entries, list):
        raise ProjectError('Entries must be a list.', 'entries')
    allowed = {str(p.pk): p for p in loggable_projects(employee, day)}
    out, seen, per_project = [], set(), {}
    for i, e in enumerate(entries):
        if not isinstance(e, dict):
            raise ProjectError('Each entry needs a project and hours.', 'entries')
        pid = _uuid(e.get('project'))
        if pid is None:
            raise ProjectError(f'Entry {i + 1}: choose a project.', 'entries')
        task = e.get('task') or ''
        if not isinstance(task, str) or len(task.strip()) > TASK_MAX:
            raise ProjectError(f'Entry {i + 1}: use at most {TASK_MAX} characters for the task.', 'entries')
        task = ' '.join(task.split())
        key = (pid, task.lower())
        if key in seen:
            raise ProjectError(f'Entry {i + 1}: this project and task are listed twice.', 'entries')
        seen.add(key)
        per_project[pid] = per_project.get(pid, 0) + 1
        if pid not in allowed:
            raise ProjectError(f'Entry {i + 1}: you are not assigned to this project on {day:%d %b %Y}, '
                               'or it does not accept hours.', 'entries', 403)
        minutes = parse_minutes(e.get('hours'), 'entries')
        note = e.get('description') or ''
        if not isinstance(note, str) or len(note.strip()) > 1000:
            raise ProjectError(f'Entry {i + 1}: use at most 1000 characters for the description.', 'entries')
        out.append((allowed[pid], task, minutes, note.strip()))
    for p, task, _, _ in out:
        if per_project[str(p.pk)] > 1 and not task:
            raise ProjectError(f'{p.project_code} is listed more than once: name the task of each row.', 'entries')
    total = sum(m for _, _, m, _ in out)
    if total > DAY_MINUTES:
        raise ProjectError('The hours of one day add up to more than 24.', 'entries')
    return out


def _check_day(employee, day, *, returned=False):
    if day > timezone.localdate():
        raise ProjectError('Timesheets cannot be filled for future dates.', 'date')
    doj = getattr(employee, 'date_of_joining', None)
    if doj and day < doj:
        raise ProjectError('This date is before your date of joining.', 'date')
    from apps.hrms.services_separation import beyond_employment
    after_exit = beyond_employment(employee, day)
    if after_exit:
        raise ProjectError(after_exit, 'date')
    # Optional company backdating limit. A timesheet returned for correction may always be fixed.
    earliest = earliest_fill_date()
    if earliest and day < earliest and not returned:
        raise ProjectError(f'Timesheets can be filled only from {earliest:%d %b %Y} '
                           f'(the last {ProjectSettings.get().backdate_limit_days} days).', 'date')


def earliest_fill_date():
    limit = ProjectSettings.get().backdate_limit_days
    return timezone.localdate() - datetime.timedelta(days=limit) if limit else None


# ── Attendance check ──────────────────────────────────────────────────────────
# Compares the project hours with the employee's attendance for the day. It only supports the
# approver's review: nothing is rejected automatically and attendance is only read, never changed.
# Worked minutes are taken from the punches (see attendance_state) with the shift's own break.

ATT_VERIFIED = 'verified'               # complete attendance record
ATT_MISSING = 'missing'                 # working day with no attendance
ATT_INCOMPLETE = 'incomplete'           # clocked in, no clock-out
ATT_PENDING = 'pending_correction'      # a punch correction is waiting for approval
ATT_INVALID = 'invalid_punch'           # an unresolved invalid punch on the day
ATT_UNVERIFIABLE = 'unverifiable'       # overlapping shifts: punches can't be told apart
ATT_NOT_EXPECTED = 'not_expected'       # holiday / weekly off / leave without punches
ATT_NOT_TRACKED = 'not_tracked'         # the company does not use the attendance module
UNRELIABLE = (ATT_MISSING, ATT_INCOMPLETE, ATT_PENDING, ATT_INVALID)


def _attendance_on() -> bool:
    from apps.tenants.access import current_tenant
    tenant = current_tenant()
    return True if tenant is None else tenant.has_module('attendance')


def _pair_punches(punches) -> tuple[int, bool]:
    """(closed minutes, has open session) — the same IN→OUT pairing the attendance processor uses
    (AttendanceProcessorService._calculate): a repeated IN replaces the earlier one, an OUT with no
    IN before it is ignored, and a trailing IN is an open session. Read-only; nothing is saved."""
    from apps.attendance.models import AttendancePunch
    minutes, last_in = 0, None
    for p in punches:
        if p.punch_type == AttendancePunch.PUNCH_IN:
            last_in = p.punched_at
        elif p.punch_type == AttendancePunch.PUNCH_OUT and last_in is not None:
            minutes += int((p.punched_at - last_in).total_seconds() / 60)
            last_in = None
    return minutes, last_in is not None


def _at(day, t):
    return timezone.make_aware(datetime.datetime.combine(day, t))


def _overnight_window(employee, day, info):
    """(from, to) datetimes holding the punches of an overnight shift that starts on `day`, or None
    when they can't be separated safely. The window reaches halfway into the off-shift gap on
    both sides (so consecutive night shifts never share punches) and is cut at the neighbouring
    days' own shifts, so a shift change never pulls in an unrelated day's punches."""
    from core.cache_service import ShiftCacheService
    one = datetime.timedelta(days=1)
    start, end = _at(day, info['shift_start']), _at(day + one, info['shift_end'])
    half_gap = (datetime.timedelta(days=1) - (end - start)) / 2
    lo, hi = start - half_gap, end + half_gap
    prev, nxt = ShiftCacheService.get_effective(employee, day - one), ShiftCacheService.get_effective(employee, day + one)
    prev_end = _at(day if prev.end_time <= prev.start_time else day - one, prev.end_time)
    next_start = _at(day + one, nxt.start_time)
    if prev_end > start or next_start < end:
        return None                                   # overlapping shifts: can't tell whose punches they are
    return max(lo, prev_end), min(hi, next_start)


def attendance_state(employee, day, info) -> dict:
    """The day's attendance hours for timesheet verification only. Worked time comes from the
    punches with the attendance module's own pairing, minus the break of the shift that applied on
    the date (company break when no shift is assigned) — deducted once. Attendance records,
    payroll, LOP and overtime keep their own figures; nothing here changes them.
      * day shifts: the punches of the calendar date, exactly as attendance groups them;
      * overnight shifts: the punches between the shift's window (see _overnight_window), so the
        next-morning clock-out counts for the shift's start date;
      * no punches but an HR-entered / imported record: its clock-in to clock-out span."""
    from apps.attendance.models import AttendanceCorrection, AttendancePunch, AttendanceRecord, InvalidPunch
    out = {'status': ATT_NOT_TRACKED, 'minutes': None, 'recorded_minutes': None, 'source': '', 'work_mode': '',
           'punch_in': None, 'punch_out': None, 'corrected': False}
    if not _attendance_on():
        return out
    one = datetime.timedelta(days=1)
    rec = AttendanceRecord.objects.filter(employee=employee, date=day).first()
    if rec is not None:
        out.update(work_mode=rec.work_mode, recorded_minutes=rec.total_working_minutes)
    overnight = bool(info.get('shift_start') and info.get('shift_end') and info['shift_end'] <= info['shift_start'])
    dates = [day, day + one] if overnight else [day]
    corrections = AttendanceCorrection.objects.filter(employee=employee, date__in=dates,
                                                      kind=AttendanceCorrection.KIND_PUNCH)
    out['corrected'] = corrections.filter(status=AttendanceCorrection.STATUS_APPROVED).exists()
    working = info['day_type'] in (Timesheet.DAY_WORKING, Timesheet.DAY_HALF_LEAVE)
    brk = int(info.get('break_minutes') or 0)

    if overnight:
        window = _overnight_window(employee, day, info)
        if window is None:
            out['status'] = ATT_UNVERIFIABLE
            return out
        punches = list(AttendancePunch.objects.filter(employee=employee, punched_at__gte=window[0],
                                                      punched_at__lt=window[1]).order_by('punched_at'))
    else:
        punches = list(AttendancePunch.objects.filter(employee=employee, punched_at__date=day).order_by('punched_at'))

    if corrections.filter(status=AttendanceCorrection.STATUS_PENDING).exists():
        out['status'] = ATT_PENDING
        return out
    if InvalidPunch.objects.filter(punch__in=punches, status=InvalidPunch.STATUS_OPEN).exists():
        out['status'] = ATT_INVALID
        return out

    if punches:
        ins = [p for p in punches if p.punch_type == AttendancePunch.PUNCH_IN]
        outs = [p for p in punches if p.punch_type == AttendancePunch.PUNCH_OUT]
        out['punch_in'] = timezone.localtime(ins[0].punched_at).strftime('%H:%M') if ins else None
        out['punch_out'] = timezone.localtime(outs[-1].punched_at).strftime('%H:%M') if outs else None
        closed, open_session = _pair_punches(punches)
        out['source'] = 'punches'
        if open_session or not closed:
            out['status'] = ATT_INCOMPLETE
            out['minutes'] = max(closed - brk, 0) if closed else None
        else:
            out['status'], out['minutes'] = ATT_VERIFIED, max(closed - brk, 0)
        return out

    if rec is not None and rec.first_punch_in and rec.last_punch_out:
        # Entered by HR or imported without punch events: use the recorded span.
        span = (_shift_minutes(rec.first_punch_in, rec.last_punch_out)
                if rec.first_punch_in != rec.last_punch_out else 0)
        out.update(status=ATT_VERIFIED, minutes=max(span - brk, 0), source='record',
                   punch_in=rec.first_punch_in.strftime('%H:%M'), punch_out=rec.last_punch_out.strftime('%H:%M'))
        return out
    if rec is not None and rec.first_punch_in:
        out.update(status=ATT_INCOMPLETE, source='record', punch_in=rec.first_punch_in.strftime('%H:%M'))
        return out
    out['status'] = ATT_MISSING if working else ATT_NOT_EXPECTED
    out['minutes'] = 0 if working else None
    return out


def attendance_check(employee, day, info, logged_minutes, tolerance) -> dict:
    """Attendance state plus the discrepancy against the logged hours and what it requires."""
    att = attendance_state(employee, day, info)
    working = info['day_type'] in (Timesheet.DAY_WORKING, Timesheet.DAY_HALF_LEAVE)
    discrepancy = 0
    if att['status'] == ATT_VERIFIED:
        discrepancy = max(logged_minutes - att['minutes'], 0)
    over = discrepancy > tolerance
    flagged = att['status'] in UNRELIABLE + (ATT_UNVERIFIABLE,) or over
    # On holidays / weekly offs / leave every logged hour is already "additional" and needs that
    # reason, so the same day never asks for a second justification.
    needs_reason = working and logged_minutes > 0 and (att['status'] in UNRELIABLE or over)
    return {**att, 'discrepancy_minutes': discrepancy, 'tolerance_minutes': tolerance, 'flagged': flagged,
            'needs_justification': needs_reason}


def check_out(chk: dict) -> dict:
    return {**chk, 'minutes_hours': _hours(chk['minutes']) if chk['minutes'] is not None else None,
            'discrepancy_hours': _hours(chk['discrepancy_minutes'])}


# ── Timesheets ────────────────────────────────────────────────────────────────

def _approver_for(employee):
    m = employee.reporting_manager
    return m if m and m.is_active and m.pk != employee.pk else None


def _approvers_at_submission(employee):
    """(L1, L2) for a new submission. With a Timesheet approval rule (the employee's
    branch, else the company default) or an employee override, the shared approval
    engine decides (L2 optional); without any, the reporting manager approves alone,
    as before. None at L1 = HR in scope approves."""
    from apps.accounts.models import ApprovalWorkflowRule, EmployeeApprovalOverride
    from apps.accounts.services_approval import effective_rule, resolve_approval_chain
    wf = ApprovalWorkflowRule.WORKFLOW_TIMESHEET
    if effective_rule(employee, wf) is None and not EmployeeApprovalOverride.objects.filter(
            employee=employee, workflow_type=wf).exists():
        return _approver_for(employee), None
    l1, l2 = resolve_approval_chain(employee, wf)
    if l1 is None:                 # no eligible L1: the L2 approver becomes the only level
        l1, l2 = l2, None
    if l2 is not None and l1 is not None and l2.pk == l1.pk:
        l2 = None
    return l1, l2


def current_approver(ts: Timesheet):
    """Who decides the timesheet now: L1 approver, or L2 once approved at L1."""
    return ts.l2_approver if ts.approval_level == 2 else ts.approver


def _hr_approvers(employee):
    from apps.accounts.models import RolePermission, User
    role_ids = RolePermission.objects.filter(
        permission__codename__in=('timesheets.approve', 'settings.edit')).values_list('role_id', flat=True)
    users = User.objects.filter(is_active=True, role_id__in=role_ids).exclude(pk=employee.pk)
    return [u for u in users if _in_scope(u, employee, 'timesheets.approve')][:20]


def can_approve(user, ts: Timesheet) -> bool:
    if ts.employee_id == user.pk:
        return False
    approver = current_approver(ts)
    if approver is not None and approver.is_active and approver.pk != ts.employee_id:
        return approver.pk == user.pk
    return _in_scope(user, ts.employee, 'timesheets.approve')   # HR fallback: no eligible approver


def can_reopen(user, ts: Timesheet) -> bool:
    """Only HR holding timesheets.approve (in scope), never for their own timesheet."""
    return (ts.status == Timesheet.STATUS_APPROVED and ts.employee_id != user.pk
            and has_perm(user, 'timesheets.approve') and _in_scope(user, ts.employee, 'timesheets.approve'))


def visible_q(user) -> Q:
    base = Q(employee=user) | Q(approver=user) | Q(l2_approver=user) | Q(employee__reporting_manager=user)
    hr = hr_scope_q(user, 'projects.view', 'timesheets.approve')
    if hr is None:
        return base
    if not hr.children:
        return Q()
    return base | _prefixed(hr, 'employee__')


def approvals_q(user) -> Q:
    """Submitted timesheets `user` may decide (mirrors can_approve)."""
    l1, l2 = Q(approval_level__lt=2), Q(approval_level=2)
    mine = (l1 & Q(approver=user, approver__is_active=True)) | (l2 & Q(l2_approver=user, l2_approver__is_active=True))
    hr = hr_scope_q(user, 'timesheets.approve')
    if hr is not None:
        no_manager = ((l1 & (Q(approver__isnull=True) | Q(approver__is_active=False)))
                      | (l2 & (Q(l2_approver__isnull=True) | Q(l2_approver__is_active=False))))
        mine |= no_manager & (_prefixed(hr, 'employee__') if hr.children else Q(pk__isnull=False))
    return Q(status=Timesheet.STATUS_SUBMITTED) & mine & ~Q(employee=user)


def timesheet_out(ts: Timesheet, user=None, *, live=False) -> dict:
    entries = [{'id': str(e.id), 'project': str(e.project_id), 'project_code': e.project.project_code,
                'project_name': e.project.name, 'task': e.task, 'minutes': e.minutes, 'hours': _hours(e.minutes),
                'description': e.description} for e in ts.entries.all()]
    out = {'id': str(ts.id), 'employee': _person(ts.employee), 'work_date': ts.work_date.isoformat(),
           'status': ts.status, **info_out(_snapshot_info(ts)), 'entries': entries,
           'total_minutes': ts.total_minutes, 'total_hours': _hours(ts.total_minutes),
           'remaining_minutes': max(ts.expected_minutes - ts.total_minutes, 0),
           'remaining_hours': _hours(max(ts.expected_minutes - ts.total_minutes, 0)),
           'additional_minutes': ts.additional_minutes, 'additional_hours': _hours(ts.additional_minutes),
           'additional_reason': ts.additional_reason, 'approver': _person(ts.approver),
           'l2_approver': _person(ts.l2_approver), 'approval_level': ts.approval_level,
           'current_approver': _person(current_approver(ts)),
           'l1_approved_by': _person(ts.l1_approved_by),
           'l1_approved_at': ts.l1_approved_at.isoformat() if ts.l1_approved_at else None,
           'attendance_status': ts.attendance_status, 'attendance_minutes': ts.attendance_minutes,
           'attendance_hours': _hours(ts.attendance_minutes) if ts.attendance_minutes is not None else None,
           'discrepancy_minutes': ts.discrepancy_minutes, 'discrepancy_hours': _hours(ts.discrepancy_minutes),
           'discrepancy_reason': ts.discrepancy_reason, 'flagged': ts.flagged,
           'submitted_at': ts.submitted_at.isoformat() if ts.submitted_at else None,
           'actioned_by': _person(ts.actioned_by),
           'actioned_at': ts.actioned_at.isoformat() if ts.actioned_at else None, 'remarks': ts.remarks}
    if live and ts.status == Timesheet.STATUS_SUBMITTED:
        # The approver sees today's attendance, which may have been corrected after submission.
        try:
            now = attendance_check(ts.employee, ts.work_date, _snapshot_info(ts), ts.total_minutes,
                                   ProjectSettings.get().discrepancy_tolerance_minutes)
            out['attendance_now'] = check_out(now)
            out['attendance_changed'] = (now['status'], now['minutes']) != (ts.attendance_status,
                                                                           ts.attendance_minutes)
        except ProjectError:
            pass
    if user is not None:
        out['can_approve'] = ts.status == Timesheet.STATUS_SUBMITTED and can_approve(user, ts)
        out['can_reopen'] = can_reopen(user, ts)
        out['can_view_history'] = can_view_history(user, ts)
        out['can_edit'] = ts.employee_id == user.pk and ts.status in OPEN_STATUSES
    return out


def _with_related(qs):
    return (qs.select_related('employee', 'approver', 'l2_approver', 'l1_approved_by', 'actioned_by')
            .prefetch_related('entries__project'))


def _week(employee, day):
    """Monday–Sunday around `day`: expected (saved snapshot, else live) and logged minutes per day."""
    monday = day - datetime.timedelta(days=day.weekday())
    sheets = {t.work_date: t for t in Timesheet.objects.filter(
        employee=employee, work_date__range=(monday, monday + datetime.timedelta(days=6)))}
    days, exp_total, log_total = [], 0, 0
    for i in range(7):
        d = monday + datetime.timedelta(days=i)
        ts = sheets.get(d)
        if ts is not None and ts.status != Timesheet.STATUS_DRAFT:
            expected, kind = ts.expected_minutes, ts.day_type
        else:
            try:
                info = day_info(employee, d)
                expected, kind = info['expected_minutes'], info['day_type']
            except ProjectError:
                expected, kind = 0, ''
        logged = ts.total_minutes if ts else 0
        exp_total += expected
        log_total += logged
        days.append({'date': d.isoformat(), 'day_type': kind, 'expected_minutes': expected,
                     'logged_minutes': logged, 'status': ts.status if ts else None})
    return {'days': days, 'expected_minutes': exp_total, 'logged_minutes': log_total,
            'expected_hours': _hours(exp_total), 'logged_hours': _hours(log_total),
            'additional_minutes': max(log_total - exp_total, 0),
            'additional_hours': _hours(max(log_total - exp_total, 0))}


def save_draft(employee, day, data) -> Timesheet:
    existing = Timesheet.objects.filter(employee=employee, work_date=day).values_list('status', flat=True).first()
    _check_day(employee, day, returned=existing == Timesheet.STATUS_RETURNED)
    entries = clean_entries(employee, day, data.get('entries', []))
    reason = _text(data, 'additional_reason', 2000)
    justification = _text(data, 'discrepancy_reason', 2000)
    info = day_info(employee, day)
    with transaction.atomic():
        ts, _ = Timesheet.objects.get_or_create(employee=employee, work_date=day)
        ts = Timesheet.objects.select_for_update(of=('self',)).get(pk=ts.pk)
        if ts.status == Timesheet.STATUS_REJECTED:
            raise ProjectError('This timesheet was rejected. A rejected timesheet is final and cannot be changed.',
                               status_code=409)
        if ts.status not in OPEN_STATUSES:
            raise ProjectError('This timesheet is already submitted or approved and cannot be changed.',
                               status_code=409)
        _apply_snapshot(ts, info)
        ts.entries.all().delete()
        TimesheetEntry.objects.bulk_create([TimesheetEntry(timesheet=ts, project=p, task=t, minutes=m, description=n)
                                            for p, t, m, n in entries])
        ts.total_minutes = sum(m for _, _, m, _ in entries)
        ts.additional_minutes = max(ts.total_minutes - ts.expected_minutes, 0)
        ts.additional_reason = reason
        ts.discrepancy_reason = justification
        if ts.status != Timesheet.STATUS_RETURNED:      # a returned timesheet stays "returned" until resubmitted
            ts.status = Timesheet.STATUS_DRAFT
        ts.save()
    return ts


def _entries_snapshot(entries) -> list:
    return [{'project': e.project.project_code, 'task': e.task, 'minutes': e.minutes, 'description': e.description}
            for e in entries]


def _last_submission(ts: Timesheet):
    from apps.accounts.models import AuditLog
    log = (AuditLog.objects.filter(module=MODULE, object_id=str(ts.pk),
                                   action__in=('timesheet_submitted', 'timesheet_resubmitted'))
           .order_by('-created_at').first())
    return (log.changes or {}).get('entries') if log else None


def submit_timesheet(ts: Timesheet, *, user) -> tuple[Timesheet, dict]:
    """Returns the timesheet and the audit details (entries, totals, justifications, changes)."""
    if ts.employee_id != user.pk:
        raise ProjectError(FORBIDDEN, status_code=403)
    with transaction.atomic():
        ts = Timesheet.objects.select_for_update(of=('self',)).select_related('employee').get(pk=ts.pk)
        entries, resubmission = _prepare_submission(ts)
        ts.save()
    return ts, _after_submission(ts, entries, resubmission, user)


def _prepare_submission(ts: Timesheet):
    """Every submission check on a locked timesheet, setting the submitted state in memory only
    (the caller saves). Raises ProjectError and changes nothing in the database when a check fails."""
    if ts.status not in OPEN_STATUSES:
        raise ProjectError('This timesheet has already been submitted.' if ts.status != Timesheet.STATUS_REJECTED
                           else 'This timesheet was rejected and cannot be resubmitted.', status_code=409)
    resubmission = ts.status == Timesheet.STATUS_RETURNED
    _check_day(ts.employee, ts.work_date, returned=resubmission)
    entries = list(ts.entries.select_related('project'))
    if not entries:
        raise ProjectError('Add the hours of at least one project before submitting.', 'entries')
    # Re-check: an assignment or project may have changed since the draft was saved.
    allowed = {p.pk for p in loggable_projects(ts.employee, ts.work_date)}
    for e in entries:
        if e.project_id not in allowed:
            raise ProjectError(f'{e.project.project_code} no longer accepts your hours for this date. '
                               'Remove it and save again.', 'entries')
        if not e.description.strip():
            label = f'{e.project.project_code} ({e.task})' if e.task else e.project.project_code
            raise ProjectError(f'{label}: describe the work done before submitting.',
                               'description')
    # Freeze the shift and expected hours that apply now.
    info = day_info(ts.employee, ts.work_date)
    _apply_snapshot(ts, info)
    ts.total_minutes = sum(e.minutes for e in entries)
    ts.additional_minutes = max(ts.total_minutes - ts.expected_minutes, 0)
    cfg = ProjectSettings.get()
    if cfg.require_full_hours_to_submit and ts.total_minutes < ts.expected_minutes:
        raise ProjectError(f'Your company requires the full {_hours(ts.expected_minutes)} hours before '
                           'submitting.', 'entries')
    if ts.additional_minutes and not ts.additional_reason.strip():
        raise ProjectError('Explain the additional hours (more than your expected hours for this day).',
                           'additional_reason')
    chk = attendance_check(ts.employee, ts.work_date, info, ts.total_minutes, cfg.discrepancy_tolerance_minutes)
    if chk['needs_justification'] and not ts.discrepancy_reason.strip():
        if chk['status'] == ATT_VERIFIED:
            msg = (f'Your logged project hours exceed your recorded attendance working hours by '
                   f'{_fmt(chk["discrepancy_minutes"])}. Please provide a justification before submitting.')
        else:
            msg = (f'Your attendance for this day is {ATT_LABEL[chk["status"]]}. Please provide a '
                   'justification before submitting.')
        raise ProjectError(msg, 'discrepancy_reason')
    if not chk['needs_justification']:
        ts.discrepancy_reason = ''
    ts.attendance_status, ts.attendance_minutes = chk['status'], chk['minutes']
    ts.discrepancy_minutes, ts.flagged = chk['discrepancy_minutes'], chk['flagged']
    ts.approver, ts.l2_approver = _approvers_at_submission(ts.employee)
    ts.approval_level, ts.l1_approved_by, ts.l1_approved_at = 1, None, None
    ts.status, ts.submitted_at = Timesheet.STATUS_SUBMITTED, timezone.now()
    ts.actioned_by, ts.actioned_at = None, None
    return entries, resubmission


def _after_submission(ts: Timesheet, entries, resubmission: bool, user) -> dict:
    """Audit details and the approver notification of a saved submission."""
    snap = _entries_snapshot(entries)
    details = {'employee': ts.employee.employee_id, 'date': str(ts.work_date), 'entries': snap,
               'total_minutes': ts.total_minutes, 'expected_minutes': ts.expected_minutes,
               'additional_minutes': ts.additional_minutes, 'additional_reason': ts.additional_reason,
               'attendance_status': ts.attendance_status, 'attendance_minutes': ts.attendance_minutes,
               'discrepancy_minutes': ts.discrepancy_minutes, 'discrepancy_reason': ts.discrepancy_reason,
               'flagged': ts.flagged}
    if resubmission:
        previous = _last_submission(ts)
        if previous is not None:
            details['previous_entries'] = previous
    who = ts.employee.full_name or ts.employee.email
    verb = 'resubmitted' if resubmission else 'submitted'
    msg = (f'{who} {verb} the timesheet of {ts.work_date:%d %b %Y} ({_hours(ts.total_minutes)} h)'
           + (' — flagged for review.' if ts.flagged else '.'))
    for u in ([ts.approver] if ts.approver else _hr_approvers(ts.employee)):
        _notify(u, 'Timesheet Resubmitted' if resubmission else 'Timesheet Awaiting Approval', msg,
                f'timesheet_{verb}', str(ts.pk), user)
    return {'action': f'timesheet_{verb}', **details}


def submit_week(employee, day, *, user) -> list[tuple[Timesheet, dict]]:
    """Submits every draft / returned day (with hours) of the Monday–Sunday week around `day`,
    all or nothing: each day goes through the same checks as a single-day submit, and if any
    day fails nothing is saved — the ProjectError carries the per-day problems. Approvers,
    audit details and notifications are exactly those of a single-day submit, per day."""
    if employee.pk != user.pk:
        raise ProjectError(FORBIDDEN, status_code=403)
    monday = day - datetime.timedelta(days=day.weekday())
    with transaction.atomic():
        sheets = list(Timesheet.objects.select_for_update(of=('self',)).select_related('employee')
                      .filter(employee=employee, status__in=OPEN_STATUSES,
                              work_date__range=(monday, monday + datetime.timedelta(days=6)),
                              pk__in=TimesheetEntry.objects.values('timesheet_id'))
                      .order_by('work_date'))
        if not sheets:
            raise ProjectError('Nothing to submit for this week: no draft or returned day with hours.', 'week')
        prepared, problems = [], []
        for ts in sheets:
            try:
                prepared.append((ts, *_prepare_submission(ts)))
            except ProjectError as exc:
                problems.append({'date': ts.work_date.isoformat(), 'message': str(exc), 'field': exc.field})
        if problems:
            exc = ProjectError(f'Nothing was submitted. Fix {len(problems)} '
                               f'day{"s" if len(problems) > 1 else ""} and try again.', 'week')
            exc.days = problems
            raise exc
        for ts, _, _ in prepared:
            ts.save()
    return [(ts, _after_submission(ts, entries, resubmission, user)) for ts, entries, resubmission in prepared]


DECISIONS = {'approve': Timesheet.STATUS_APPROVED, 'reject': Timesheet.STATUS_REJECTED,
             'return': Timesheet.STATUS_RETURNED}
DECISION_WORD = {'approve': 'approved', 'reject': 'rejected', 'return': 'returned for correction'}


def decide(ts: Timesheet, *, user, action: str, remarks: str) -> Timesheet:
    with transaction.atomic():
        ts = (Timesheet.objects.select_for_update(of=('self',))
              .select_related('employee', 'approver', 'l2_approver').get(pk=ts.pk))
        if ts.status != Timesheet.STATUS_SUBMITTED:
            raise ProjectError('Only a submitted timesheet can be approved, rejected or returned.', status_code=409)
        if not can_approve(user, ts):
            raise ProjectError(FORBIDDEN, status_code=403)
        if action != 'approve' and not remarks:
            raise ProjectError(f'Give a reason for {"rejecting" if action == "reject" else "returning"} it.',
                               'remarks')
        if action == 'approve' and ts.approval_level < 2 and ts.l2_approver_id:
            # Approved at L1: now waiting for the L2 approver; still "submitted".
            ts.approval_level, ts.l1_approved_by, ts.l1_approved_at = 2, user, timezone.now()
            ts.remarks = remarks
            ts.save()
            moved = True
        else:
            ts.status = DECISIONS[action]
            ts.actioned_by, ts.actioned_at, ts.remarks = user, timezone.now(), remarks
            ts.save()
            moved = False
    if moved:
        who = ts.employee.full_name or ts.employee.email
        next_up = ts.l2_approver if ts.l2_approver.is_active else None
        for u in ([next_up] if next_up else _hr_approvers(ts.employee)):
            _notify(u, 'Timesheet Awaiting Approval',
                    f'{who}\'s timesheet of {ts.work_date:%d %b %Y} was approved at L1 and is waiting for your '
                    'approval.' + (' Flagged for review.' if ts.flagged else ''),
                    'timesheet_l1_approved', str(ts.pk), user)
        _notify(ts.employee, 'Timesheet Approved at L1',
                f'Your timesheet of {ts.work_date:%d %b %Y} was approved at L1 and is waiting for final approval.',
                'timesheet_l1_approved', str(ts.pk), user)
        return ts
    word = DECISION_WORD[action]
    _notify(ts.employee, f'Timesheet {word[0].upper() + word[1:]}',
            f'Your timesheet of {ts.work_date:%d %b %Y} was {word}.' + (f' Reason: {remarks}' if remarks else ''),
            f'timesheet_{action}{"d" if action != "return" else "ed"}', str(ts.pk), user)
    return ts


def reopen(ts: Timesheet, *, user, reason: str) -> tuple[Timesheet, dict]:
    if not reason:
        raise ProjectError('Give a reason for reopening it.', 'remarks')
    with transaction.atomic():
        ts = Timesheet.objects.select_for_update(of=('self',)).select_related('employee', 'actioned_by').get(pk=ts.pk)
        if ts.status != Timesheet.STATUS_APPROVED:
            raise ProjectError('Only an approved timesheet can be reopened.', status_code=409)
        if not can_reopen(user, ts):
            raise ProjectError(FORBIDDEN, status_code=403)
        previous = {'approved_by': ts.actioned_by.employee_id if ts.actioned_by else None,
                    'approved_at': ts.actioned_at.isoformat() if ts.actioned_at else None,
                    'approval_remarks': ts.remarks, 'total_minutes': ts.total_minutes,
                    'entries': _entries_snapshot(ts.entries.select_related('project'))}
        ts.status = Timesheet.STATUS_RETURNED
        ts.actioned_by, ts.actioned_at, ts.remarks = user, timezone.now(), reason
        ts.save()
    _notify(ts.employee, 'Timesheet Reopened',
            f'Your approved timesheet of {ts.work_date:%d %b %Y} was reopened for correction. Reason: {reason}',
            'timesheet_reopened', str(ts.pk), user)
    return ts, {'employee': ts.employee.employee_id, 'date': str(ts.work_date), 'reason': reason,
                'previous_approval': previous}


ATT_LABEL = {ATT_VERIFIED: 'verified', ATT_MISSING: 'missing', ATT_INCOMPLETE: 'incomplete',
             ATT_PENDING: 'waiting for a correction approval', ATT_INVALID: 'affected by an invalid punch',
             ATT_UNVERIFIABLE: 'not verifiable automatically', ATT_NOT_EXPECTED: 'not expected',
             ATT_NOT_TRACKED: 'not tracked'}


def _fmt(minutes: int) -> str:
    h, m = divmod(int(minutes), 60)
    return f'{h}h {m}m' if m else f'{h}h'


class TimesheetWeekSubmitView(APIView):
    """Submit Week: every draft / returned day with hours in the week of `date`, all or nothing."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            day = _date(request.data.get('date'), 'date', required=True)
            done = submit_week(request.user, day, user=request.user)
        except ProjectError as exc:
            days = getattr(exc, 'days', None)
            if days is None:
                return _bad(exc)
            return error(str(exc), data={'week': [str(exc)], 'days': days})
        for ts, details in done:
            _audit(request, details.pop('action'), ts.pk, details)
        n = len(done)
        return success(f'{n} day{"s" if n > 1 else ""} submitted for approval.', {
            'submitted': [{'id': str(ts.pk), 'date': ts.work_date.isoformat()} for ts, _ in done],
            'week': _week(request.user, day),
        })


class TimesheetDayView(APIView):
    """My timesheet for one day, with the shift, attendance and projects that apply on it."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        try:
            day = _date(request.query_params.get('date') or timezone.localdate(), 'date')
            ts = _with_related(Timesheet.objects.filter(employee=user, work_date=day)).first()
            frozen = ts is not None and ts.status not in OPEN_STATUSES
            info = _snapshot_info(ts) if frozen else day_info(user, day)
            if frozen and info['day_type'] == Timesheet.DAY_HOLIDAY:
                from core.cache_service import HolidayCacheService
                h = HolidayCacheService.get_holidays_with_names(day, day, user.branch or '')
                info['holiday_name'] = h[0]['name'] if h else ''
        except ProjectError as exc:
            return _bad(exc)
        open_projects = list(loggable_projects(user, day))
        projects = [{'id': str(p.pk), 'project_code': p.project_code, 'name': p.name, 'status': p.status}
                    for p in open_projects]
        # The employee's other assignments, so the page can say why they take no hours on this date.
        open_ids = {p.pk for p in open_projects}
        other = []
        for m in (ProjectMember.objects.filter(employee=user).filter(Q(end_date__isnull=True) | Q(end_date__gte=day))
                  .exclude(project_id__in=open_ids).select_related('project').order_by('start_date')):
            if m.start_date > day:
                reason = 'starts_later'
            elif m.project.status != Project.STATUS_ACTIVE:
                reason = 'project_inactive'
            else:
                reason = 'outside_project_dates'
            other.append({'project_code': m.project.project_code, 'name': m.project.name, 'reason': reason,
                          'status': m.project.status, 'start_date': m.start_date.isoformat()})
        cfg = ProjectSettings.get()
        earliest = earliest_fill_date()
        # Live attendance for an editable day (the page recalculates the discrepancy as hours are
        # typed from these figures); a submitted / decided day shows what was saved.
        attendance = None if frozen else check_out(attendance_check(
            user, day, info, ts.total_minutes if ts else 0, cfg.discrepancy_tolerance_minutes))
        return success('Timesheet day.', {
            'date': day.isoformat(), 'is_future': day > timezone.localdate(), **info_out(info),
            'projects': projects, 'other_assignments': other,
            'timesheet': timesheet_out(ts, user) if ts else None, 'attendance': attendance,
            'week': _week(user, day), 'require_full_hours_to_submit': cfg.require_full_hours_to_submit,
            'earliest_date': earliest.isoformat() if earliest else None,
            'outside_backdate_limit': bool(earliest and day < earliest
                                           and not (ts and ts.status == Timesheet.STATUS_RETURNED)),
        })

    def put(self, request):
        try:
            day = _date(request.data.get('date'), 'date', required=True)
            ts = save_draft(request.user, day, request.data)
        except ProjectError as exc:
            return _bad(exc)
        except IntegrityError:
            return error('This timesheet was changed at the same time. Please try again.',
                         http_status=status.HTTP_409_CONFLICT)
        return success('Timesheet saved as draft.', timesheet_out(_with_related(Timesheet.objects).get(pk=ts.pk),
                                                                  request.user))


class TimesheetListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        view = request.query_params.get('view') or 'mine'
        qs = _with_related(Timesheet.objects.all())
        if view == 'mine':
            qs = qs.filter(employee=user)
        elif view == 'approvals':
            qs = qs.filter(approvals_q(user))
        elif view == 'all':
            qs = qs.filter(visible_q(user)).exclude(employee=user)
        else:
            return error('Unknown view.', {'view': ['Use mine, approvals or all.']})
        st = request.query_params.get('status')
        if st:
            qs = qs.filter(status=st)
        if request.query_params.get('flagged') == '1':
            qs = qs.filter(flagged=True)
        emp = request.query_params.get('employee')
        if emp:
            qs = qs.filter(employee_id=_uuid(emp)) if _uuid(emp) else qs.none()
        proj = request.query_params.get('project')
        if proj:
            qs = qs.filter(entries__project_id=_uuid(proj)).distinct() if _uuid(proj) else qs.none()
        try:
            frm = _date(request.query_params.get('date_from'), 'date_from')
            to = _date(request.query_params.get('date_to'), 'date_to')
        except ProjectError as exc:
            return _bad(exc)
        if frm:
            qs = qs.filter(work_date__gte=frm)
        if to:
            qs = qs.filter(work_date__lte=to)
        q = (request.query_params.get('search') or '').strip()
        if q and view != 'mine':
            qs = qs.filter(Q(employee__full_name__icontains=q) | Q(employee__employee_id__icontains=q))
        return success('Timesheets.', _page(request, qs.order_by('-work_date', 'employee__full_name'),
                                            lambda t: timesheet_out(t, user)))


class TimesheetDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        ts = _with_related(Timesheet.objects.filter(visible_q(request.user))).filter(pk=pk).first()
        if ts is None:
            return error('Timesheet not found.', http_status=status.HTTP_404_NOT_FOUND)
        return success('Timesheet.', timesheet_out(ts, request.user, live=True))


class TimesheetActionView(APIView):
    permission_classes = [IsAuthenticated]
    MESSAGES = {'submit': 'Timesheet submitted.', 'approve': 'Timesheet approved.', 'reject': 'Timesheet rejected.',
                'return': 'Timesheet returned for correction.', 'reopen': 'Timesheet reopened for correction.'}

    def post(self, request, pk, action):
        if action not in self.MESSAGES:
            return error('Unknown action.', http_status=status.HTTP_404_NOT_FOUND)
        ts = Timesheet.objects.filter(visible_q(request.user)).filter(pk=pk).first()
        if ts is None:
            return error('Timesheet not found.', http_status=status.HTTP_404_NOT_FOUND)
        remarks = request.data.get('remarks') or ''
        if not isinstance(remarks, str) or len(remarks.strip()) > 2000:
            return error('Use at most 2000 characters for the remarks.', {'remarks': ['Too long.']})
        remarks = remarks.strip()
        try:
            if action == 'submit':
                ts, details = submit_timesheet(ts, user=request.user)
                _audit(request, details.pop('action'), ts.pk, details)
            elif action == 'reopen':
                ts, details = reopen(ts, user=request.user, reason=remarks)
                _audit(request, 'timesheet_reopened', ts.pk, details)
            else:
                ts = decide(ts, user=request.user, action=action, remarks=remarks)
                l1_only = action == 'approve' and ts.status == Timesheet.STATUS_SUBMITTED
                _audit(request, 'timesheet_l1_approved' if l1_only
                       else f'timesheet_{action}{"ed" if action == "return" else "d"}', ts.pk, {
                    'employee': ts.employee.employee_id, 'date': str(ts.work_date), 'reason': remarks,
                    'total_minutes': ts.total_minutes, 'additional_minutes': ts.additional_minutes,
                    'attendance_status': ts.attendance_status, 'discrepancy_minutes': ts.discrepancy_minutes,
                    'flagged': ts.flagged})
        except ProjectError as exc:
            return _bad(exc)
        message = self.MESSAGES[action]
        if action == 'approve' and ts.status == Timesheet.STATUS_SUBMITTED:
            message = 'Approved at L1. The timesheet is now waiting for L2 approval.'
        return success(message,
                       timesheet_out(_with_related(Timesheet.objects).get(pk=ts.pk), request.user, live=True))


HISTORY_LABEL = {'timesheet_submitted': 'Submitted', 'timesheet_resubmitted': 'Resubmitted after correction',
                 'timesheet_l1_approved': 'Approved at L1 — waiting for L2',
                 'timesheet_approved': 'Approved', 'timesheet_rejected': 'Rejected',
                 'timesheet_returned': 'Returned for correction', 'timesheet_reopened': 'Reopened for correction'}


def can_view_history(user, ts: Timesheet) -> bool:
    """The approver, the employee's reporting manager and HR in scope — not the employee."""
    if ts.employee_id == user.pk:
        return False
    if user.pk in (ts.approver_id, ts.l2_approver_id) or ts.employee.reporting_manager_id == user.pk:
        return True
    return _in_scope(user, ts.employee, 'projects.view', 'timesheets.approve')


class TimesheetHistoryView(APIView):
    """The timesheet's audit trail, read from the existing AuditLog rows (no copy is kept)."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        from apps.accounts.models import AuditLog
        ts = Timesheet.objects.filter(visible_q(request.user)).select_related('employee').filter(pk=pk).first()
        if ts is None:
            return error('Timesheet not found.', http_status=status.HTTP_404_NOT_FOUND)
        if not can_view_history(request.user, ts):
            return _deny()
        logs = (AuditLog.objects.filter(module=MODULE, object_id=str(ts.pk), action__in=HISTORY_LABEL)
                .select_related('user').order_by('created_at'))
        keep = ('reason', 'total_minutes', 'expected_minutes', 'additional_minutes', 'additional_reason',
                'attendance_status', 'attendance_minutes', 'discrepancy_minutes', 'discrepancy_reason', 'flagged',
                'entries', 'previous_entries', 'previous_approval')
        rows = [{'action': log.action, 'label': HISTORY_LABEL[log.action], 'at': log.created_at.isoformat(),
                 'by': _person(log.user), **{k: v for k, v in (log.changes or {}).items() if k in keep}}
                for log in logs]
        return success('Timesheet history.', rows)
