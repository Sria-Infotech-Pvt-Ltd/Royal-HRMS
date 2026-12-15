"""
Two API areas, each gated by its own module (apps.tenants.feature_gate):

/api/performance/  — Performance Management ('performance')
  GET POST          goals/                      own / team / HR scope · assign (single or bulk)
  GET PATCH DELETE  goals/<id>/                 DELETE cancels the goal (history kept)
  GET POST          goals/<id>/progress/        progress history · update (employee, manager, HR)
  POST              goals/<id>/verify/          manager / HR verify or correct the reported value
  POST              goals/<id>/feedback/        manager feedback on a goal
  GET PATCH         settings/                   company-wide achievement thresholds
  GET POST          feedback/                   received / given / scope
  GET               employees/                  people the user may set goals / feedback for
  GET               my/   team/                 self-service and manager views
  GET               dashboard/   reports/ (?export=csv)

/api/appraisals/  — Appraisal Cycles ('appraisal')
  GET POST          scales/      GET PATCH scales/<id>/
  GET POST          templates/   GET PATCH templates/<id>/   POST templates/<id>/duplicate/
  GET POST          cycles/      GET PATCH cycles/<id>/      GET cycles/<id>/preview/
  POST              cycles/<id>/launch|close|cancel/
  GET               records/     GET records/<id>/
  POST              records/<id>/save|submit|return|acknowledge|reopen|reassign/
  GET               my/   dashboard/   reports/ (?export=csv)

Every rule is enforced here and in services.py; the frontend only displays.
"""
from __future__ import annotations

import csv
import io
import uuid

from django.db import transaction
from django.db.models import Avg, Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.permissions import has_perm, is_branch_restricted
from core.responses import error, get_client_ip, success

from apps.performance import services as svc
from apps.performance.models import (
    Appraisal, AppraisalAnswer, AppraisalCycle, Goal, PerformanceFeedback, RatingScale, ReviewTemplate,
)
from apps.performance.services import MODULE_APPRAISAL, MODULE_PERFORMANCE, PerformanceError

FORBIDDEN = 'You do not have permission to perform this action.'
PAGE_SIZE_MAX = 100


def _deny():
    return error(FORBIDDEN, http_status=status.HTTP_403_FORBIDDEN)


def _bad(exc: PerformanceError):
    return error(str(exc), data={exc.field: [str(exc)]} if exc.field else None, http_status=exc.status)


def _audit(request, module, action, obj_id, changes=None):
    from apps.accounts.models import AuditLog
    AuditLog.objects.create(user=request.user, action=action, module=module, object_id=str(obj_id),
                            changes=changes or {}, ip_address=get_client_ip(request))


def _s(v):
    return str(v) if v is not None else None


def _d(v):
    return v.isoformat() if v else None


def _person(u):
    return {'id': str(u.pk), 'name': u.full_name or u.email, 'employee_id': u.employee_id or '',
            'branch': u.branch or '', 'department': u.department or ''} if u else None


def _page(request, qs, row):
    try:
        page = max(int(request.query_params.get('page', 1)), 1)
        size = min(max(int(request.query_params.get('page_size', 20)), 1), PAGE_SIZE_MAX)
    except ValueError:
        page, size = 1, 20
    total = qs.count()
    items = qs[(page - 1) * size: page * size]
    return {'results': [row(x) for x in items], 'count': total, 'page': page, 'page_size': size}


def _uuid(value) -> str | None:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        return None


def _user_or_none(pk):
    from apps.accounts.models import User
    pk = _uuid(pk) if pk else None
    return User.objects.filter(pk=pk, is_active=True).first() if pk else None


def _filter_ids(qs, request, fields):
    """Apply ?<field>=<uuid> filters; an invalid id matches nothing."""
    for f in fields:
        v = request.query_params.get(f)
        if v:
            qs = qs.filter(**{f'{f}_id': _uuid(v)}) if _uuid(v) else qs.none()
    return qs


def _csv_safe(value):
    s = '' if value is None else str(value)
    return "'" + s if s[:1] in ('=', '+', '-', '@', '\t', '\r') else s


def _csv(name, header, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    for r in rows:
        w.writerow([_csv_safe(v) for v in r])
    resp = HttpResponse(buf.getvalue(), content_type='text/csv')
    resp['Content-Disposition'] = f'attachment; filename="{name}.csv"'
    return resp


def _search(qs, request, prefix=''):
    q = (request.query_params.get('search') or '').strip()
    if q:
        qs = qs.filter(Q(**{f'{prefix}full_name__icontains': q}) | Q(**{f'{prefix}employee_id__icontains': q}))
    for f in ('branch', 'department'):
        v = (request.query_params.get(f) or '').strip()
        if v:
            qs = qs.filter(**{f'{prefix}{f}__iexact': v})
    return qs


# ══ Performance Management ═══════════════════════════════════════════════════

def goal_out(g: Goal, user=None) -> dict:
    out = {
        'id': str(g.id), 'employee': _person(g.employee), 'cycle': str(g.cycle_id) if g.cycle_id else None,
        'cycle_name': g.cycle.name if g.cycle_id else '', 'title': g.title, 'description': g.description,
        'category': g.category, 'start_date': _d(g.start_date), 'due_date': _d(g.due_date),
        'measurement_type': g.measurement_type, 'target_value': _s(g.target_value),
        'actual_value': _s(g.actual_value), 'weightage': _s(g.weightage), 'progress': _s(g.progress),
        'achievement': _s(svc.goal_achievement(g)), 'status': g.status, 'evidence': g.evidence,
        'manager_feedback': g.manager_feedback, 'assigned_by': _person(g.assigned_by),
        'created_at': _d(g.created_at), 'updated_at': _d(g.updated_at),
    }
    r = svc.goal_result(g)
    out.update({
        'reported_value': _s(svc.reported_value(g)), 'reported_achievement': out['achievement'],
        'verification_status': g.verification_status, 'verified_value': _s(g.verified_value),
        'verified_achievement': _s(r['verified_achievement']), 'counted_achievement': _s(r['counted_achievement']),
        'verified_by': _person(g.verified_by), 'verified_at': _d(g.verified_at),
        'verification_note': g.verification_note, 'thresholds': {k: _s(v) for k, v in r['thresholds'].items()},
    })
    if user is not None:
        locked, frozen = svc.is_locked_for_employee(g), svc.is_frozen(g)
        open_ = g.status != Goal.STATUS_CANCELLED and not frozen and not (
            g.cycle_id and g.cycle.status in (AppraisalCycle.STATUS_COMPLETED, AppraisalCycle.STATUS_CANCELLED))
        out['can_manage'] = svc.can_manage_goal_for(user, g.employee)
        out['locked'], out['frozen'] = locked, frozen
        out['can_update_progress'] = open_ and (out['can_manage'] or (g.employee_id == user.pk and not locked))
        out['can_verify'] = open_ and out['can_manage']
    return out


def _goal_qs():
    return Goal.objects.select_related('employee', 'cycle', 'assigned_by', 'verified_by')


class GoalListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        u, p = request.user, request.query_params
        scope = p.get('scope', 'all')
        if scope == 'my':
            qs = _goal_qs().filter(employee=u)
        elif scope == 'team':
            qs = _goal_qs().filter(employee__reporting_manager=u)
        else:
            qs = _goal_qs().filter(svc.goal_scope_q(u))
        if p.get('status'):
            qs = qs.filter(status=p['status'])
        qs = _filter_ids(qs, request, ('cycle', 'employee'))
        qs = _search(qs, request, 'employee__').order_by('due_date', 'title')
        return success('Goals.', _page(request, qs, lambda g: goal_out(g, u)))

    def post(self, request):
        d, u = request.data, request.user
        try:
            fields = svc.clean_goal(d)
        except PerformanceError as exc:
            return _bad(exc)
        manageable = set(svc.scoped_employees(u, 'performance.manage_goals').values_list('pk', flat=True))
        manageable |= set(svc.direct_reports(u).values_list('pk', flat=True))
        manageable.discard(u.pk)
        from apps.accounts.models import User
        raw = d.get('employee_ids') or []
        if not isinstance(raw, list):
            return error('Invalid employee selection.')
        ids = {_uuid(x) for x in raw}
        if None in ids:
            return error('Invalid employee selection.')
        employees = User.objects.filter(is_active=True)
        if ids:
            employees = employees.filter(pk__in=ids)
        elif d.get('branches') or d.get('departments'):
            q = Q(pk__in=manageable)
            for key, field in (('branches', 'branch'), ('departments', 'department')):
                vals = d.get(key) or []
                if vals:
                    sub = Q()
                    for v in vals:
                        sub |= Q(**{f'{field}__iexact': v})
                    q &= sub
            employees = employees.filter(q)
        else:
            return error('Select at least one employee.', data={'employees': ['Select at least one employee.']})
        employees = list(employees)
        if ids and len(employees) != len(ids):
            return error('Some selected employees were not found.')
        if any(e.pk not in manageable for e in employees):
            return _deny()
        try:
            goals = svc.assign_goals(fields, employees, assigned_by=u)
        except PerformanceError as exc:
            return _bad(exc)
        for g in goals:
            _audit(request, MODULE_PERFORMANCE, 'goal_assigned', g.pk, {'employee': str(g.employee_id),
                                                                        'title': g.title, 'weightage': str(g.weightage)})
        return success(f'{len(goals)} goal(s) assigned.', [goal_out(g, u) for g in goals],
                       http_status=status.HTTP_201_CREATED)


class GoalDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get(self, request, pk):
        g = get_object_or_404(_goal_qs(), pk=pk)
        return g if svc.can_view_goal(request.user, g) else None

    def get(self, request, pk):
        g = self._get(request, pk)
        if g is None:
            return _deny()
        out = goal_out(g, request.user)
        out['updates'] = [{'progress': _s(x.progress), 'actual_value': _s(x.actual_value), 'comment': x.comment,
                           'by': _person(x.created_by), 'at': _d(x.created_at)} for x in g.updates.select_related('created_by')]
        return success('Goal.', out)

    def patch(self, request, pk):
        g = self._get(request, pk)
        if g is None or not svc.can_manage_goal_for(request.user, g.employee):
            return _deny()           # employees update progress only, through goals/<id>/progress/
        reason = (request.data.get('reason') or '').strip()
        try:
            svc.check_goal_open(g)
            if svc.is_locked_for_employee(g) and not reason:
                raise PerformanceError('Give a reason for changing a locked goal.', 'reason')
            fields = svc.clean_goal(request.data, goal=g)
            svc.check_goal_weightage(g.employee, fields.get('cycle', g.cycle), fields['weightage'], exclude_id=g.pk)
        except PerformanceError as exc:
            return _bad(exc)
        before = {k: str(getattr(g, k)) for k in ('title', 'target_value', 'measurement_type', 'weightage', 'due_date')}
        for k, v in fields.items():
            setattr(g, k, v)
        if before['target_value'] != str(g.target_value) or before['measurement_type'] != g.measurement_type:
            g.progress = svc.progress_of(g, svc.reported_value(g))      # recalculated against the new target
            if g.verification_status == Goal.VERIFY_VERIFIED:
                svc.clear_verification(g)
        g.status = svc.goal_status_after_progress(g)
        g.save()
        _audit(request, MODULE_PERFORMANCE, 'goal_updated', g.pk,
               {'before': before, 'after': {k: str(getattr(g, k)) for k in before}, 'reason': reason})
        return success('Goal updated.', goal_out(g, request.user))

    def delete(self, request, pk):
        g = self._get(request, pk)
        if g is None or not svc.can_manage_goal_for(request.user, g.employee):
            return _deny()
        if svc.is_frozen(g):
            return error('The appraisal for this goal is finalized; it cannot be cancelled.')
        g.status = Goal.STATUS_CANCELLED
        g.save(update_fields=['status', 'updated_at'])
        _audit(request, MODULE_PERFORMANCE, 'goal_cancelled', g.pk, {'employee': str(g.employee_id)})
        return success('Goal cancelled.', goal_out(g, request.user))


class GoalProgressView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        g = get_object_or_404(_goal_qs(), pk=pk)
        u = request.user
        if not (g.employee_id == u.pk or svc.can_manage_goal_for(u, g.employee)):
            return _deny()
        try:
            svc.record_progress(g, request.data, user=u)
        except PerformanceError as exc:
            return _bad(exc)
        _audit(request, MODULE_PERFORMANCE, 'goal_progress', g.pk,
               {'progress': str(g.progress), 'actual_value': _s(g.actual_value),
                'verification_status': g.verification_status, 'comment': request.data.get('comment', '')[:500]})
        return success('Progress updated.', goal_out(g, u))


class GoalVerifyView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        g = get_object_or_404(_goal_qs(), pk=pk)
        if not svc.can_view_goal(request.user, g):
            return _deny()
        reported = svc.reported_value(g)
        try:
            svc.verify_goal(g, request.data, user=request.user)
        except PerformanceError as exc:
            return _bad(exc)
        _audit(request, MODULE_PERFORMANCE, 'goal_verified', g.pk,
               {'reported_value': _s(reported), 'verified_value': _s(g.verified_value),
                'corrected': reported != g.verified_value, 'note': g.verification_note[:500]})
        return success('Goal verified.', goal_out(g, request.user))


def settings_out(st) -> dict:
    return {f: _s(svc.q2(getattr(st, f))) for f in svc.THRESHOLD_FIELDS} | {
        'updated_by': _person(st.updated_by) if st.pk else None, 'updated_at': _d(st.updated_at) if st.pk else None}


class PerformanceSettingsView(APIView):
    """Company-wide achievement thresholds (cycles may override them)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return success('Performance settings.', settings_out(svc.company_settings()))

    def patch(self, request):
        u = request.user
        if not (has_perm(u, 'settings.edit') or (has_perm(u, 'performance.manage_cycles') and not is_branch_restricted(u))):
            return _deny()
        st = svc.company_settings()
        try:
            fields = svc.clean_settings(request.data, st)
        except PerformanceError as exc:
            return _bad(exc)
        before = {f: _s(getattr(st, f)) for f in svc.THRESHOLD_FIELDS}
        for k, v in fields.items():
            setattr(st, k, v)
        st.updated_by = u
        st.save()
        _audit(request, MODULE_PERFORMANCE, 'settings_updated', st.pk,
               {'before': before, 'after': {f: _s(getattr(st, f)) for f in svc.THRESHOLD_FIELDS}})
        return success('Settings saved.', settings_out(st))


class GoalFeedbackView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        g = get_object_or_404(_goal_qs(), pk=pk)
        if not svc.can_manage_goal_for(request.user, g.employee):
            return _deny()
        text = (request.data.get('feedback') or '').strip()
        if not text:
            return error('Feedback is required.', data={'feedback': ['Feedback is required.']})
        g.manager_feedback = text[:5000]
        g.save(update_fields=['manager_feedback', 'updated_at'])
        svc._notify(g.employee, 'Goal Feedback', f'You have new feedback on your goal "{g.title}".',
                    'performance_goal_feedback', MODULE_PERFORMANCE, str(g.pk), request.user)
        return success('Feedback saved.', goal_out(g, request.user))


def feedback_out(f: PerformanceFeedback) -> dict:
    return {'id': str(f.id), 'recipient': _person(f.recipient), 'given_by': _person(f.given_by),
            'feedback_type': f.feedback_type, 'text': f.text, 'visible_to_employee': f.visible_to_employee,
            'created_at': _d(f.created_at)}


class FeedbackListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        u, scope = request.user, request.query_params.get('scope', 'received')
        qs = PerformanceFeedback.objects.select_related('recipient', 'given_by')
        if scope == 'received':
            qs = qs.filter(recipient=u, visible_to_employee=True)
        elif scope == 'given':
            qs = qs.filter(given_by=u)
        else:
            q = svc.widen(Q(recipient__reporting_manager=u) | Q(given_by=u),
                          svc.hr_scope_q(u, 'performance.view', 'performance.manage_feedback'), 'recipient__')
            qs = qs.filter(q).exclude(recipient=u)
        qs = _search(qs, request, 'recipient__')
        return success('Feedback.', _page(request, qs, feedback_out))

    def post(self, request):
        u, d = request.user, request.data
        recipient = _user_or_none(d.get('recipient'))
        if recipient is None:
            return error('Choose an employee.', data={'recipient': ['Choose an employee.']})
        if recipient.pk == u.pk:
            return error('You cannot give feedback to yourself.')
        if not (recipient.reporting_manager_id == u.pk or
                svc.in_hr_scope(u, recipient, 'performance.manage_feedback')):
            return _deny()
        text = (d.get('text') or '').strip()
        if not text:
            return error('Feedback text is required.', data={'text': ['Feedback text is required.']})
        ftype = d.get('feedback_type') or PerformanceFeedback.TYPE_GENERAL
        if ftype not in dict(PerformanceFeedback.TYPE_CHOICES):
            return error('Choose a valid feedback type.')
        visible = d.get('visible_to_employee', True) not in (False, 'false', '0', 0)
        f = PerformanceFeedback.objects.create(recipient=recipient, given_by=u, feedback_type=ftype,
                                               text=text[:5000], visible_to_employee=visible)
        if visible:
            svc._notify(recipient, 'New Performance Feedback', f'{u.full_name or u.email} shared feedback with you.',
                        'performance_feedback', MODULE_PERFORMANCE, str(f.pk), u)
        _audit(request, MODULE_PERFORMANCE, 'feedback_given', f.pk, {'recipient': str(recipient.pk)})
        return success('Feedback shared.', feedback_out(f), http_status=status.HTTP_201_CREATED)


class EmployeePickerView(APIView):
    """Employees the user may assign goals to or give feedback to."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from apps.accounts.models import User
        u = request.user
        perm = 'performance.manage_feedback' if request.query_params.get('purpose') == 'feedback' \
            else 'performance.manage_goals'
        ids = set(svc.scoped_employees(u, perm).values_list('pk', flat=True))
        ids |= set(svc.direct_reports(u).values_list('pk', flat=True))
        ids.discard(u.pk)
        qs = _search(User.objects.filter(pk__in=ids, is_active=True), request).order_by('full_name')[:500]
        return success('Employees.', [_person(x) for x in qs])


def _goal_stats(qs) -> dict:
    counts = dict(qs.values_list('status').annotate(n=Count('id')))
    total = sum(counts.values())
    active = total - counts.get(Goal.STATUS_CANCELLED, 0)
    done = counts.get(Goal.STATUS_COMPLETED, 0)
    return {'total': total, 'by_status': {k: counts.get(k, 0) for k, _ in Goal.STATUS_CHOICES},
            'completion_percent': round(done * 100 / active) if active else 0,
            'average_progress': _s(svc.q2(qs.exclude(status=Goal.STATUS_CANCELLED).aggregate(a=Avg('progress'))['a']
                                          or 0))}


def _hr_goal_qs(u):
    hr = svc.hr_scope_q(u, 'performance.view', 'performance.view_reports', 'performance.manage_goals')
    return None if hr is None else Goal.objects.filter(svc.prefix_q(hr, 'employee__'))


class PerformanceDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = _hr_goal_qs(request.user)
        if qs is None:
            return _deny()
        qs = _search(qs, request, 'employee__')
        out = _goal_stats(qs)
        out['by_department'] = [{'name': r['employee__department'] or '—', 'goals': r['n'],
                                 'average_progress': _s(svc.q2(r['avg'] or 0))}
                                for r in qs.exclude(status=Goal.STATUS_CANCELLED).values('employee__department')
                                .annotate(n=Count('id'), avg=Avg('progress')).order_by('employee__department')]
        out['by_branch'] = [{'name': r['employee__branch'] or '—', 'goals': r['n'],
                             'average_progress': _s(svc.q2(r['avg'] or 0))}
                            for r in qs.exclude(status=Goal.STATUS_CANCELLED).values('employee__branch')
                            .annotate(n=Count('id'), avg=Avg('progress')).order_by('employee__branch')]
        out['feedback_count'] = PerformanceFeedback.objects.filter(
            recipient__in=qs.values('employee_id')).count()
        return success('Performance dashboard.', out)


class PerformanceReportView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not has_perm(request.user, 'performance.view_reports'):
            return _deny()
        qs = _hr_goal_qs(request.user)
        if qs is None:
            return _deny()
        p = request.query_params
        qs = _search(qs.select_related('employee', 'cycle'), request, 'employee__')
        if p.get('status'):
            qs = qs.filter(status=p['status'])
        rows = [goal_out(g) for g in qs.order_by('employee__full_name', 'due_date')[:5000]]
        if p.get('export') == 'csv':
            return _csv('goals-report', ['Employee', 'Employee ID', 'Department', 'Branch', 'Goal', 'Category',
                                         'Cycle', 'Start', 'Due', 'Target', 'Actual', 'Weightage %', 'Progress %',
                                         'Achievement %', 'Status'],
                        [[r['employee']['name'], r['employee']['employee_id'], r['employee']['department'],
                          r['employee']['branch'], r['title'], r['category'], r['cycle_name'], r['start_date'],
                          r['due_date'], r['target_value'], r['actual_value'], r['weightage'], r['progress'],
                          r['achievement'], r['status']] for r in rows])
        return success('Goals report.', rows)


class MyPerformanceView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        u = request.user
        goals = _goal_qs().filter(employee=u)
        return success('My performance.', {
            'goals': [goal_out(g, u) for g in goals.order_by('due_date')],
            'stats': _goal_stats(goals),
            'feedback': [feedback_out(f) for f in PerformanceFeedback.objects.filter(
                recipient=u, visible_to_employee=True).select_related('given_by', 'recipient')[:100]],
            'has_team': svc.direct_reports(u).exists(),
        })


class TeamPerformanceView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        u = request.user
        team = list(svc.direct_reports(u).order_by('full_name'))
        rows = []
        for m in team:
            g = Goal.objects.filter(employee=m)
            rows.append({'employee': _person(m), **_goal_stats(g)})
        return success('Team performance.', {'members': rows})


# ══ Appraisal Cycles ═════════════════════════════════════════════════════════

def _can_view_setup(u):
    return any(has_perm(u, p) for p in ('performance.manage_templates', 'performance.manage_cycles',
                                         'performance.view', 'performance.finalize', 'performance.view_reports'))


def scale_out(s: RatingScale) -> dict:
    return {'id': str(s.id), 'name': s.name, 'min_value': _s(s.min_value), 'max_value': _s(s.max_value),
            'bands': s.bands, 'is_active': s.is_active, 'updated_at': _d(s.updated_at)}


class ScaleListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _can_view_setup(request.user):
            return _deny()
        return success('Rating scales.', [scale_out(s) for s in RatingScale.objects.all()])

    def post(self, request):
        if not has_perm(request.user, 'performance.manage_templates'):
            return _deny()
        try:
            fields = svc.clean_scale(request.data)
        except PerformanceError as exc:
            return _bad(exc)
        s = RatingScale.objects.create(created_by=request.user, **fields)
        _audit(request, MODULE_APPRAISAL, 'scale_created', s.pk, {'name': s.name})
        return success('Rating scale created.', scale_out(s), http_status=status.HTTP_201_CREATED)


class ScaleDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        if not _can_view_setup(request.user):
            return _deny()
        return success('Rating scale.', scale_out(get_object_or_404(RatingScale, pk=pk)))

    def patch(self, request, pk):
        if not has_perm(request.user, 'performance.manage_templates'):
            return _deny()
        s = get_object_or_404(RatingScale, pk=pk)
        try:
            fields = svc.clean_scale(request.data, s)
        except PerformanceError as exc:
            return _bad(exc)
        for k, v in fields.items():
            setattr(s, k, v)
        s.save()
        _audit(request, MODULE_APPRAISAL, 'scale_updated', s.pk, {'name': s.name})
        return success('Rating scale updated.', scale_out(s))

    def delete(self, request, pk):
        """Only a scale nothing refers to: no review template uses it and no launched cycle's frozen
        template snapshot was built from it. Otherwise 409 — deactivate it instead."""
        if not has_perm(request.user, 'performance.manage_templates'):
            return _deny()
        with transaction.atomic():
            s = get_object_or_404(RatingScale.objects.select_for_update(), pk=pk)
            templates = s.templates.count()
            cycles = AppraisalCycle.objects.filter(template_snapshot__scale__id=str(s.pk)).count()
            if templates or cycles:
                used = ', '.join(p for p in (templates and f'{templates} review template(s)',
                                             cycles and f'{cycles} appraisal cycle(s)') if p)
                return error(f'"{s.name}" is used by {used}, so it can\'t be deleted. Deactivate it instead to keep '
                             'it out of new templates.', data={'in_use': True, 'templates': templates, 'cycles': cycles},
                             http_status=status.HTTP_409_CONFLICT)
            name, sid = s.name, s.pk
            s.delete()
            _audit(request, MODULE_APPRAISAL, 'scale_deleted', sid, {'name': name})
        return success('Rating scale deleted.')


def template_out(t: ReviewTemplate, detail=False) -> dict:
    out = {'id': str(t.id), 'name': t.name, 'description': t.description, 'rating_scale': str(t.rating_scale_id),
           'rating_scale_name': t.rating_scale.name, 'is_active': t.is_active,
           'section_count': len(t.sections or []), 'updated_at': _d(t.updated_at)}
    if detail:
        out['sections'] = t.sections
    return out


def _apply_template(t: ReviewTemplate, d, creating: bool):
    name = (d.get('name', t.name) or '').strip()
    if not name:
        raise PerformanceError('Name is required.', 'name')
    t.name, t.description = name[:150], (d.get('description', t.description) or '').strip()[:5000]
    if 'rating_scale' in d or creating:
        sid = _uuid(d.get('rating_scale'))
        scale = RatingScale.objects.filter(pk=sid).first() if sid else None
        if scale is None:
            raise PerformanceError('Choose a rating scale.', 'rating_scale')
        t.rating_scale = scale
    if 'sections' in d or creating:
        t.sections = svc.validate_sections(d.get('sections'))
    if 'is_active' in d:
        t.is_active = bool(d.get('is_active'))


class TemplateListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _can_view_setup(request.user):
            return _deny()
        qs = ReviewTemplate.objects.select_related('rating_scale')
        if request.query_params.get('active') == '1':
            qs = qs.filter(is_active=True)
        return success('Review templates.', [template_out(t) for t in qs])

    def post(self, request):
        if not has_perm(request.user, 'performance.manage_templates'):
            return _deny()
        t = ReviewTemplate(created_by=request.user)
        try:
            _apply_template(t, request.data, creating=True)
        except PerformanceError as exc:
            return _bad(exc)
        t.save()
        _audit(request, MODULE_APPRAISAL, 'template_created', t.pk, {'name': t.name})
        return success('Template created.', template_out(t, detail=True), http_status=status.HTTP_201_CREATED)


class TemplateDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        if not _can_view_setup(request.user):
            return _deny()
        t = get_object_or_404(ReviewTemplate.objects.select_related('rating_scale'), pk=pk)
        out = template_out(t, detail=True)
        out['used_by_cycles'] = t.cycles.exclude(status=AppraisalCycle.STATUS_DRAFT).count()
        return success('Review template.', out)

    def patch(self, request, pk):
        if not has_perm(request.user, 'performance.manage_templates'):
            return _deny()
        t = get_object_or_404(ReviewTemplate.objects.select_related('rating_scale'), pk=pk)
        try:
            _apply_template(t, request.data, creating=False)
        except PerformanceError as exc:
            return _bad(exc)
        t.save()   # launched cycles keep their own snapshot — nothing else changes
        _audit(request, MODULE_APPRAISAL, 'template_updated', t.pk, {'name': t.name})
        return success('Template updated.', template_out(t, detail=True))

    def delete(self, request, pk):
        """Only a template no appraisal cycle uses (draft, active, closed or cancelled — employee
        appraisals belong to a cycle) and no cycle snapshot was built from. Otherwise 409."""
        if not has_perm(request.user, 'performance.manage_templates'):
            return _deny()
        with transaction.atomic():
            t = get_object_or_404(ReviewTemplate.objects.select_for_update(), pk=pk)
            cycles = AppraisalCycle.objects.filter(Q(template=t) | Q(template_snapshot__id=str(t.pk))).count()
            if cycles:
                return error(f'"{t.name}" is used by {cycles} appraisal cycle(s), so it can\'t be deleted. '
                             'Deactivate it instead to keep it out of new cycles.',
                             data={'in_use': True, 'cycles': cycles}, http_status=status.HTTP_409_CONFLICT)
            name, tid = t.name, t.pk
            t.delete()
            _audit(request, MODULE_APPRAISAL, 'template_deleted', tid, {'name': name})
        return success('Template deleted.')


class TemplateDuplicateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not has_perm(request.user, 'performance.manage_templates'):
            return _deny()
        src = get_object_or_404(ReviewTemplate, pk=pk)
        t = ReviewTemplate.objects.create(name=f'{src.name} (copy)'[:150], description=src.description,
                                          rating_scale=src.rating_scale, sections=src.sections, is_active=False,
                                          created_by=request.user)
        _audit(request, MODULE_APPRAISAL, 'template_duplicated', t.pk, {'source': str(src.pk)})
        return success('Template copied.', template_out(t, detail=True), http_status=status.HTTP_201_CREATED)


def cycle_out(c: AppraisalCycle, counts=None) -> dict:
    out = {
        'id': str(c.id), 'name': c.name, 'cycle_type': c.cycle_type, 'period_start': _d(c.period_start),
        'period_end': _d(c.period_end), 'template': str(c.template_id) if c.template_id else None,
        'template_name': (c.template_snapshot or {}).get('name') or (c.template.name if c.template_id else ''),
        'branches': c.branches, 'departments': c.departments, 'self_review_enabled': c.self_review_enabled,
        'self_review_start': _d(c.self_review_start), 'self_review_deadline': _d(c.self_review_deadline),
        'manager_review_deadline': _d(c.manager_review_deadline), 'final_review_deadline': _d(c.final_review_deadline),
        'final_reviewer': c.final_reviewer, 'requires_acknowledgement': c.requires_acknowledgement,
        'score_weights': c.score_weights, 'goal_achievement_cap': _s(c.goal_achievement_cap),
        'review_threshold': _s(c.review_threshold), 'upper_limit': _s(c.upper_limit),
        'effective_thresholds': {k: _s(v) for k, v in svc.thresholds_for(c).items()}, 'status': c.status,
        'launched_at': _d(c.launched_at), 'closed_at': _d(c.closed_at), 'cancel_reason': c.cancel_reason,
        'created_at': _d(c.created_at),
    }
    if counts is not None:
        out['counts'] = counts
    return out


def _stage_counts(qs) -> dict:
    counts = dict(qs.values_list('stage').annotate(n=Count('id')))
    return {k: counts.get(k, 0) for k, _ in Appraisal.STAGE_CHOICES} | {'total': sum(counts.values())}


DRAFT_FIELDS = ('name', 'cycle_type', 'period_start', 'period_end', 'template', 'branches', 'departments',
                'self_review_enabled', 'self_review_start', 'self_review_deadline', 'manager_review_deadline',
                'final_review_deadline', 'final_reviewer', 'requires_acknowledgement', 'score_weights',
                'goal_achievement_cap', 'review_threshold', 'upper_limit')
ACTIVE_FIELDS = ('name', 'self_review_deadline', 'manager_review_deadline', 'final_review_deadline')
DEADLINES = ('self_review_start', 'self_review_deadline', 'manager_review_deadline', 'final_review_deadline')


def _apply_cycle(c: AppraisalCycle, d, user, *, creating: bool) -> dict:
    allowed = DRAFT_FIELDS if c.status == AppraisalCycle.STATUS_DRAFT else ACTIVE_FIELDS
    blocked = [k for k in d if k in DRAFT_FIELDS and k not in allowed]
    if blocked:
        raise PerformanceError('This cycle has been launched; only its name and deadlines can change.', blocked[0])
    changes = {}
    if 'name' in d or creating:
        name = (d.get('name') or '').strip()
        if not name:
            raise PerformanceError('Name is required.', 'name')
        c.name = name[:150]
    if 'cycle_type' in d:
        if d['cycle_type'] not in dict(AppraisalCycle.TYPE_CHOICES):
            raise PerformanceError('Choose a valid cycle type.', 'cycle_type')
        c.cycle_type = d['cycle_type']
    for f in ('period_start', 'period_end') + DEADLINES:
        if f in d or (creating and f in ('period_start', 'period_end')):
            new = svc._date(d.get(f), f, required=f in ('period_start', 'period_end'))
            old = getattr(c, f)
            if c.status == AppraisalCycle.STATUS_ACTIVE and old and (new is None or new < old):
                raise PerformanceError('Deadlines of a launched cycle can only be extended.', f)
            if new != old:
                changes[f] = [_d(old), _d(new)]
            setattr(c, f, new)
    if c.period_end < c.period_start:
        raise PerformanceError('The review period ends before it starts.', 'period_end')
    chain = [getattr(c, f) for f in DEADLINES if getattr(c, f)]
    if chain != sorted(chain):
        raise PerformanceError('Deadlines must follow the order: self-review start, self-review, manager review, '
                               'final review.', 'final_review_deadline')
    if 'template' in d:
        tid = _uuid(d['template']) if d['template'] else None
        c.template = ReviewTemplate.objects.filter(pk=tid, is_active=True).first() if tid else None
        if d['template'] and c.template is None:
            raise PerformanceError('Choose an active review template.', 'template')
    for f in ('branches', 'departments'):
        if f in d:
            vals = d.get(f) or []
            if not isinstance(vals, list):
                raise PerformanceError('Invalid selection.', f)
            setattr(c, f, sorted({str(v).strip()[:100] for v in vals if str(v).strip()}))
    if is_branch_restricted(user):
        c.branches = [svc._branch(user)] if svc._branch(user) else []
    for f in ('self_review_enabled', 'requires_acknowledgement'):
        if f in d:
            setattr(c, f, bool(d[f]))
    if 'final_reviewer' in d:
        if d['final_reviewer'] not in dict(AppraisalCycle.FINAL_CHOICES):
            raise PerformanceError('Choose who does the final review.', 'final_reviewer')
        c.final_reviewer = d['final_reviewer']
    if 'score_weights' in d or creating:
        c.score_weights = svc.clean_weights(d.get('score_weights') or {'evaluation': 100},
                                            goals_allowed=svc.module_on(MODULE_PERFORMANCE))
    for f in ('goal_achievement_cap', 'review_threshold', 'upper_limit'):
        if f in d:      # empty = use the company default
            setattr(c, f, svc.to_decimal(d[f], f, minimum=100, maximum=10000))
    limits = svc.thresholds_for(c)
    svc.check_thresholds(limits['review_threshold'], limits['upper_limit'], limits['scoring_cap'], 'review_threshold')
    return changes


def _cycle_hr(u):
    return any(has_perm(u, p) for p in svc.HR_VIEW_PERMS)


class CycleListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        u = request.user
        if not _cycle_hr(u):
            return _deny()
        qs = AppraisalCycle.objects.select_related('template')
        if request.query_params.get('status'):
            qs = qs.filter(status=request.query_params['status'])
        scope = svc.hr_scope_q(u, *svc.HR_VIEW_PERMS)
        rows = []
        for c in qs:
            a = c.appraisals.all() if scope is None else c.appraisals.filter(svc.prefix_q(scope, 'employee__'))
            rows.append(cycle_out(c, _stage_counts(a)))
        return success('Appraisal cycles.', rows)

    def post(self, request):
        if not has_perm(request.user, 'performance.manage_cycles'):
            return _deny()
        c = AppraisalCycle(created_by=request.user)
        try:
            _apply_cycle(c, request.data, request.user, creating=True)
        except PerformanceError as exc:
            return _bad(exc)
        c.save()
        _audit(request, MODULE_APPRAISAL, 'cycle_created', c.pk, {'name': c.name})
        return success('Appraisal cycle created.', cycle_out(c), http_status=status.HTTP_201_CREATED)


class CycleDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        if not _cycle_hr(request.user):
            return _deny()
        c = get_object_or_404(AppraisalCycle.objects.select_related('template'), pk=pk)
        scope = svc.hr_scope_q(request.user, *svc.HR_VIEW_PERMS)
        a = c.appraisals.filter(svc.prefix_q(scope, 'employee__')) if scope is not None else c.appraisals.none()
        return success('Appraisal cycle.', cycle_out(c, _stage_counts(a)))

    def patch(self, request, pk):
        if not has_perm(request.user, 'performance.manage_cycles'):
            return _deny()
        with transaction.atomic():
            c = get_object_or_404(AppraisalCycle.objects.select_for_update(), pk=pk)
            if c.status not in (AppraisalCycle.STATUS_DRAFT, AppraisalCycle.STATUS_ACTIVE):
                return error('A completed or cancelled cycle cannot be changed.')
            try:
                changes = _apply_cycle(c, request.data, request.user, creating=False)
            except PerformanceError as exc:
                return _bad(exc)
            c.save()
        _audit(request, MODULE_APPRAISAL, 'cycle_updated', c.pk, {'name': c.name, 'dates': changes})
        return success('Appraisal cycle updated.', cycle_out(c))


class CyclePreviewView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        if not has_perm(request.user, 'performance.manage_cycles'):
            return _deny()
        c = get_object_or_404(AppraisalCycle, pk=pk)
        emps = list(svc.eligible_employees(c, request.user).select_related('reporting_manager', 'reporting_approver')[:2000])
        return success('Eligible employees.', {
            'count': len(emps),
            'employees': [_person(e) | {
                'manager': _person(svc._eligible_approver(e, e.reporting_manager)),
                'reporting_approver': _person(svc._eligible_approver(e, e.reporting_approver))} for e in emps],
        })


class CycleActionView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk, action):
        if not has_perm(request.user, 'performance.manage_cycles'):
            return _deny()
        c = get_object_or_404(AppraisalCycle.objects.select_related('template__rating_scale'), pk=pk)
        try:
            if action == 'launch':
                n = svc.launch_cycle(c, user=request.user)
                msg, extra = f'Cycle launched for {n} employee(s).', {'appraisals_created': n}
            elif action == 'close':
                svc.close_cycle(c, user=request.user)
                msg, extra = 'Cycle closed.', {}
            elif action == 'cancel':
                svc.cancel_cycle(c, user=request.user, reason=request.data.get('reason', ''))
                msg, extra = 'Cycle cancelled.', {'reason': c.cancel_reason}
            else:
                return error('Unknown action.', http_status=status.HTTP_404_NOT_FOUND)
        except PerformanceError as exc:
            return _bad(exc)
        c.refresh_from_db()
        _audit(request, MODULE_APPRAISAL, f'cycle_{action}', c.pk, {'name': c.name, **extra})
        return success(msg, cycle_out(c))


def appraisal_row(a: Appraisal) -> dict:
    return {'id': str(a.id), 'cycle': str(a.cycle_id), 'cycle_name': a.cycle.name, 'cycle_status': a.cycle.status,
            'employee': _person(a.employee), 'manager': _person(a.manager), 'final_reviewer': _person(a.final_reviewer),
            'stage': a.stage, 'final_score': _s(a.final_score), 'final_label': a.final_label,
            'returned': bool(a.return_comment), 'finalized_at': _d(a.finalized_at),
            'acknowledged_at': _d(a.acknowledged_at), 'reopen_count': a.reopen_count,
            'period_start': _d(a.cycle.period_start), 'period_end': _d(a.cycle.period_end)}


def _appraisal_qs():
    return Appraisal.objects.select_related('cycle', 'employee', 'manager', 'final_reviewer')


DONE = (Appraisal.STAGE_FINALIZED, Appraisal.STAGE_ACKNOWLEDGED)


def _visible_answers(a: Appraisal, u) -> list:
    """Self answers: the employee, and reviewers once submitted. Manager / final ratings: the
    reviewers and HR, and the employee once the appraisal is finalized."""
    reviewer = a.employee_id != u.pk
    done = a.stage in DONE
    out = []
    for x in a.answers.all():
        if x.role == AppraisalAnswer.ROLE_SELF:
            ok = not reviewer or a.self_submitted_at is not None
        else:
            ok = reviewer or done
            if reviewer and x.role == AppraisalAnswer.ROLE_FINAL and a.manager_id == u.pk and not done:
                ok = a.final_reviewer_id == u.pk
        if ok:
            out.append({'question_key': x.question_key, 'role': x.role, 'rating': _s(x.rating), 'comment': x.comment})
    return out


def appraisal_detail(a: Appraisal, u) -> dict:
    out = appraisal_row(a)
    reviewer = a.employee_id != u.pk
    show_scores = reviewer or a.stage in DONE
    snap = a.cycle.template_snapshot or {}
    role = svc.actor_role(u, a)
    out.update({
        'template': {'name': snap.get('name', ''), 'sections': snap.get('sections', []), 'scale': snap.get('scale', {})},
        'score_weights': a.cycle.score_weights, 'answers': _visible_answers(a, u),
        'scores': {k: _s(getattr(a, k)) for k in ('evaluation_score', 'competency_score', 'goal_achievement',
                                                  'goal_score', 'final_score')} | {'final_label': a.final_label}
        if show_scores else None,
        'return_comment': a.return_comment, 'acknowledgement_comment': a.acknowledgement_comment,
        'deadlines': {f: _d(getattr(a.cycle, f)) for f in DEADLINES},
        'my_role': role,
        'can': {
            'save': role is not None, 'submit': role is not None,
            'return': role == AppraisalAnswer.ROLE_FINAL or (role == AppraisalAnswer.ROLE_MANAGER
                                                             and a.cycle.self_review_enabled),
            'acknowledge': a.employee_id == u.pk and a.stage == Appraisal.STAGE_FINALIZED,
            'reopen': a.stage in DONE and a.cycle.status == AppraisalCycle.STATUS_ACTIVE
            and svc.is_hr_for(u, a, 'performance.finalize'),
            'reassign': a.stage not in DONE + (Appraisal.STAGE_CANCELLED,)
            and svc.is_hr_for(u, a, 'performance.manage_cycles'),
        },
        'events': [{'action': e.action, 'from_stage': e.from_stage, 'to_stage': e.to_stage, 'comment': e.comment,
                    'by': _person(e.actor), 'at': _d(e.created_at)}
                   for e in a.events.select_related('actor')] if reviewer or a.stage in DONE else
                  [{'action': e.action, 'to_stage': e.to_stage, 'comment': e.comment if e.action == 'returned' else '',
                    'at': _d(e.created_at)} for e in a.events.all()],
    })
    frozen = a.stage in DONE and bool(a.goal_snapshot)
    out['goals'] = a.goal_snapshot if frozen else svc.goal_snapshot(a)
    out['goals_frozen'] = frozen
    out['goals_unverified'] = 0 if frozen else svc.unverified_goals(a)
    return out


class AppraisalListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        u, p = request.user, request.query_params
        hr = svc.hr_scope_q(u, *svc.HR_VIEW_PERMS)
        if hr is None:
            return _deny()
        qs = _appraisal_qs().filter(svc.prefix_q(hr, 'employee__'))
        qs = _filter_ids(qs, request, ('cycle',))
        if p.get('stage'):
            qs = qs.filter(stage=p['stage'])
        qs = _search(qs, request, 'employee__').order_by('cycle__name', 'employee__full_name')
        return success('Appraisals.', _page(request, qs, appraisal_row))


class AppraisalDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        a = get_object_or_404(_appraisal_qs(), pk=pk)
        if not svc.can_view_appraisal(request.user, a):
            return _deny()
        return success('Appraisal.', appraisal_detail(a, request.user))


class AppraisalActionView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk, action):
        u, d = request.user, request.data
        a = get_object_or_404(_appraisal_qs(), pk=pk)
        if not svc.can_view_appraisal(u, a):
            return _deny()
        before = {'stage': a.stage, 'final_score': _s(a.final_score)}
        try:
            if action == 'save':
                with transaction.atomic():
                    a = svc._locked(a)
                    role = svc.actor_role(u, a)
                    if role is None:
                        return _deny()
                    svc.save_answers(a, role, d.get('answers') or [], user=u)
                msg = 'Draft saved.'
            elif action == 'submit':
                a = svc.submit(a, user=u, answers=d.get('answers'))
                msg = 'Appraisal finalized.' if a.stage in DONE else 'Submitted.'
            elif action == 'return':
                a = svc.return_for_correction(a, user=u, comment=d.get('comment', ''))
                msg = 'Returned for correction.'
            elif action == 'acknowledge':
                a = svc.acknowledge(a, user=u, comment=d.get('comment', ''))
                msg = 'Appraisal acknowledged.'
            elif action == 'reopen':
                a = svc.reopen(a, user=u, reason=d.get('reason', ''))
                msg = 'Appraisal reopened.'
            elif action == 'reassign':
                kw = {}
                for field in ('manager', 'final_reviewer'):
                    if field in d:
                        who = _user_or_none(d.get(field))
                        if d.get(field) and who is None:
                            return error('Reviewer not found.', data={field: ['Reviewer not found.']})
                        kw[field], kw[f'set_{"final" if field == "final_reviewer" else "manager"}'] = who, True
                a = svc.reassign(a, user=u, **kw)
                msg = 'Reviewers updated.'
            else:
                return error('Unknown action.', http_status=status.HTTP_404_NOT_FOUND)
        except PerformanceError as exc:
            return _bad(exc)
        if action != 'save':
            a.refresh_from_db()
            _audit(request, MODULE_APPRAISAL, f'appraisal_{action}', a.pk,
                   {'employee': str(a.employee_id), 'before': before,
                    'after': {'stage': a.stage, 'final_score': _s(a.final_score)}})
        a = _appraisal_qs().get(pk=a.pk)
        return success(msg, appraisal_detail(a, u))


class MyAppraisalsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        u = request.user
        mine = _appraisal_qs().filter(employee=u).exclude(cycle__status=AppraisalCycle.STATUS_DRAFT) \
            .order_by('-cycle__period_start')
        to_review = _appraisal_qs().filter(cycle__status=AppraisalCycle.STATUS_ACTIVE).exclude(employee=u).filter(
            Q(stage=Appraisal.STAGE_MANAGER, manager=u) | Q(stage=Appraisal.STAGE_FINAL, final_reviewer=u))
        hr_final = svc.hr_scope_q(u, 'performance.finalize')
        hr_cover = svc.hr_scope_q(u, 'performance.manage_cycles', 'performance.finalize')
        extra = Q(pk__in=[])
        if hr_final is not None:
            extra |= Q(stage=Appraisal.STAGE_FINAL) & svc.prefix_q(hr_final, 'employee__')
        if hr_cover is not None:
            extra |= Q(stage=Appraisal.STAGE_MANAGER, manager__isnull=True) & svc.prefix_q(hr_cover, 'employee__')
        hr_pending = _appraisal_qs().filter(cycle__status=AppraisalCycle.STATUS_ACTIVE).exclude(employee=u) \
            .filter(extra).exclude(pk__in=to_review.values('pk'))
        team = _appraisal_qs().filter(manager=u).exclude(employee=u).exclude(cycle__status=AppraisalCycle.STATUS_DRAFT)
        return success('My appraisals.', {
            'mine': [appraisal_row(a) | ({} if a.stage in DONE else {'final_score': None, 'final_label': ''})
                     for a in mine],
            'to_review': [appraisal_row(a) for a in to_review.order_by('cycle__name', 'employee__full_name')],
            'hr_pending': [appraisal_row(a) for a in hr_pending.order_by('cycle__name', 'employee__full_name')[:200]],
            'team': [appraisal_row(a) for a in team.order_by('-cycle__period_start', 'employee__full_name')[:500]],
        })


def _hr_appraisals(u):
    hr = svc.hr_scope_q(u, *svc.HR_VIEW_PERMS)
    return None if hr is None else _appraisal_qs().filter(svc.prefix_q(hr, 'employee__'))


class AppraisalDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = _hr_appraisals(request.user)
        if qs is None:
            return _deny()
        qs = _search(_filter_ids(qs, request, ('cycle',)), request, 'employee__')
        done = qs.filter(stage__in=DONE)
        dist = dict(done.values_list('final_label').annotate(n=Count('id')))
        group = lambda f: [{'name': r[f] or '—', 'count': r['n'], 'average': _s(svc.q2(r['avg'])) if r['avg'] else None}
                           for r in done.values(f).annotate(n=Count('id'), avg=Avg('final_score')).order_by(f)]
        return success('Appraisal dashboard.', {
            'active_cycles': AppraisalCycle.objects.filter(status=AppraisalCycle.STATUS_ACTIVE).count(),
            'stages': _stage_counts(qs),
            'average_rating': _s(svc.q2(done.aggregate(a=Avg('final_score'))['a'])) if done.exists() else None,
            'rating_distribution': [{'label': k or 'Unrated', 'count': v} for k, v in sorted(dist.items())],
            'by_department': group('employee__department'), 'by_branch': group('employee__branch'),
        })


class AppraisalReportView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not has_perm(request.user, 'performance.view_reports'):
            return _deny()
        qs = _hr_appraisals(request.user)
        if qs is None:
            return _deny()
        p = request.query_params
        qs = _filter_ids(qs, request, ('cycle',))
        if p.get('stage'):
            qs = qs.filter(stage=p['stage'])
        qs = _search(qs, request, 'employee__').order_by('cycle__name', 'employee__full_name')[:5000]
        rows = []
        for a in qs:
            r = appraisal_row(a)
            r.update({k: _s(getattr(a, k)) for k in ('evaluation_score', 'competency_score', 'goal_achievement',
                                                     'goal_score')})
            rows.append(r)
        if p.get('export') == 'csv':
            return _csv('appraisal-report', ['Cycle', 'Employee', 'Employee ID', 'Department', 'Branch', 'Manager',
                                             'Stage', 'Evaluation', 'Competencies', 'Goal achievement %', 'Goal score',
                                             'Final score', 'Rating', 'Finalized', 'Acknowledged'],
                        [[r['cycle_name'], r['employee']['name'], r['employee']['employee_id'],
                          r['employee']['department'], r['employee']['branch'],
                          (r['manager'] or {}).get('name', ''), r['stage'], r['evaluation_score'],
                          r['competency_score'], r['goal_achievement'], r['goal_score'], r['final_score'],
                          r['final_label'], (r['finalized_at'] or '')[:10], (r['acknowledged_at'] or '')[:10]]
                         for r in rows])
        return success('Appraisal report.', rows)
