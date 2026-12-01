"""
Business rules for Performance Management and Appraisal Cycles: who may see what,
validation, rating calculation and the appraisal workflow. Views stay thin; every rule
the browser could bypass lives here.
"""
from __future__ import annotations

import datetime
import uuid
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from core.permissions import has_perm, is_branch_restricted

from apps.performance.models import (
    Appraisal, AppraisalAnswer, AppraisalCycle, AppraisalEvent, Goal, GoalUpdate, PerformanceSettings, RatingScale,
    ReviewTemplate,
)

MODULE_PERFORMANCE = 'performance'
MODULE_APPRAISAL = 'appraisal'
TWO = Decimal('0.01')
HUNDRED = Decimal('100')
RATED_TYPES = ('kpi', 'competency', 'rating')
QUESTION_TYPES = RATED_TYPES + ('text',)
SCORE_COMPONENTS = ('evaluation', 'competencies', 'goals')
MAX_AMOUNT = Decimal('1000000000000')        # goal value columns hold 12 digits before the decimal point
THRESHOLD_FIELDS = ('review_threshold', 'upper_limit', 'scoring_cap')


class PerformanceError(Exception):
    def __init__(self, message: str, field: str = '', status: int = 400):
        super().__init__(message)
        self.field = field
        self.status = status


def q2(value) -> Decimal:
    return Decimal(value).quantize(TWO, rounding=ROUND_HALF_UP)


def to_decimal(value, field: str, *, required=False, minimum=None, maximum=None) -> Decimal | None:
    if value in (None, ''):
        if required:
            raise PerformanceError('This field is required.', field)
        return None
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise PerformanceError('Enter a valid number.', field) from None
    if not d.is_finite():
        raise PerformanceError('Enter a valid number.', field)
    if d.as_tuple().exponent < -2:
        raise PerformanceError('Use at most 2 decimal places.', field)
    if abs(d) >= MAX_AMOUNT:
        raise PerformanceError('This number is too large.', field)
    if minimum is not None and d < Decimal(str(minimum)):
        raise PerformanceError(f'Must be at least {minimum}.', field)
    if maximum is not None and d > Decimal(str(maximum)):
        raise PerformanceError(f'Must be at most {maximum}.', field)
    return q2(d)


def module_on(key: str) -> bool:
    from apps.tenants.access import current_tenant
    tenant = current_tenant()
    return True if tenant is None else tenant.has_module(key)


# ── Scope ─────────────────────────────────────────────────────────────────────

def _branch(user) -> str:
    return (getattr(user, 'branch', '') or '').strip()


def hr_scope_q(user, *perms) -> Q | None:
    """Q over User for the employees `user` may handle with any of `perms`; None = nobody.
    Company-wide for System Admin (settings.edit); a branch-restricted role only sees its
    own branch (none when its branch is blank)."""
    if getattr(user, 'is_superuser', False) or has_perm(user, 'settings.edit'):
        return Q()
    if not any(has_perm(user, p) for p in perms):
        return None
    if is_branch_restricted(user):
        branch = _branch(user)
        return Q(branch__iexact=branch) if branch else None
    return Q()


def in_hr_scope(user, employee, *perms) -> bool:
    q = hr_scope_q(user, *perms)
    if q is None:
        return False
    from apps.accounts.models import User
    return User.objects.filter(q, pk=employee.pk).exists()


def prefix_q(q: Q, prefix: str) -> Q:
    out = Q()
    out.connector, out.negated = q.connector, q.negated
    for child in q.children:
        if isinstance(child, Q):
            out.children.append(prefix_q(child, prefix))
        else:
            key, value = child
            out.children.append((prefix + key, value))
    return out


def widen(base: Q, hr: Q | None, prefix: str) -> Q:
    """base OR the HR scope. An empty HR scope means "everyone" — and Django drops an empty Q
    inside an OR, so it must return an empty Q (no filter) rather than be OR-ed in."""
    if hr is None:
        return base
    if not hr.children:
        return Q()
    return base | prefix_q(hr, prefix)


def scoped_employees(user, *perms):
    from apps.accounts.models import User
    q = hr_scope_q(user, *perms)
    if q is None:
        return User.objects.none()
    return User.objects.filter(q, is_active=True)


def direct_reports(user):
    from apps.accounts.models import User
    return User.objects.filter(reporting_manager=user, is_active=True)


def _notify(user, title, message, ntype, module, reference_id='', created_by=None):
    if user is None:
        return
    from apps.notifications.signals import _notify as notify
    notify(user, title, message, ntype, module, reference_id, created_by)


# ── Goals ─────────────────────────────────────────────────────────────────────

def can_manage_goal_for(user, employee) -> bool:
    if employee.pk == user.pk:
        return False
    if employee.reporting_manager_id == user.pk:
        return True
    return in_hr_scope(user, employee, 'performance.manage_goals')


def can_view_goal(user, goal: Goal) -> bool:
    return (goal.employee_id == user.pk or can_manage_goal_for(user, goal.employee)
            or in_hr_scope(user, goal.employee, 'performance.view'))


def goal_scope_q(user) -> Q:
    """Goals `user` may see: own, direct reports', and HR scope."""
    return widen(Q(employee=user) | Q(employee__reporting_manager=user),
                 hr_scope_q(user, 'performance.view', 'performance.manage_goals'), 'employee__')


def clean_goal(data: dict, goal: Goal | None = None) -> dict:
    """Validated goal fields (management side). Partial updates keep existing values."""
    out = {}
    get = (lambda k, d=None: data.get(k, getattr(goal, k, d)) if goal else data.get(k, d))
    if 'title' in data or goal is None:
        title = (data.get('title') or '').strip()
        if not title:
            raise PerformanceError('Title is required.', 'title')
        out['title'] = title[:200]
    for f in ('description', 'category'):
        if f in data:
            out[f] = (data.get(f) or '').strip()[:100 if f == 'category' else 10000]
    start, due = _date(get('start_date'), 'start_date', required=True), _date(get('due_date'), 'due_date', required=True)
    if due < start:
        raise PerformanceError('Due date cannot be before the start date.', 'due_date')
    out['start_date'], out['due_date'] = start, due
    measure = get('measurement_type', Goal.MEASURE_NUMERIC)
    if measure not in dict(Goal.MEASURE_CHOICES):
        raise PerformanceError('Choose a valid measurement type.', 'measurement_type')
    out['measurement_type'] = measure
    target = to_decimal(get('target_value'), 'target_value', minimum=0)
    if measure in (Goal.MEASURE_NUMERIC, Goal.MEASURE_PERCENTAGE):
        if target is None or target <= 0:
            raise PerformanceError('Target must be greater than 0.', 'target_value')
        if measure == Goal.MEASURE_PERCENTAGE and target > HUNDRED:
            raise PerformanceError('A percentage target cannot exceed 100.', 'target_value')
    out['target_value'] = target
    out['weightage'] = to_decimal(get('weightage', 0), 'weightage', minimum=0, maximum=100) or Decimal('0')
    if 'cycle' in data:
        cycle_id = data.get('cycle') or None
        try:
            cycle_id = str(uuid.UUID(str(cycle_id))) if cycle_id else None
        except ValueError:
            raise PerformanceError('Appraisal cycle not found.', 'cycle') from None
        out['cycle'] = AppraisalCycle.objects.filter(pk=cycle_id).first() if cycle_id else None
        if cycle_id and out['cycle'] is None:
            raise PerformanceError('Appraisal cycle not found.', 'cycle')
    return out


def _date(value, field, *, required=False):
    if value in (None, ''):
        if required:
            raise PerformanceError('This date is required.', field)
        return None
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError:
        raise PerformanceError('Use a date like 2026-12-31.', field) from None


def check_goal_weightage(employee, cycle, extra: Decimal, exclude_id=None):
    """Weightage of an employee's goals in one cycle may not exceed 100%."""
    if cycle is None:
        return
    qs = Goal.objects.filter(employee=employee, cycle=cycle).exclude(status=Goal.STATUS_CANCELLED)
    if exclude_id:
        qs = qs.exclude(pk=exclude_id)
    total = sum((g.weightage for g in qs), Decimal('0')) + extra
    if total > HUNDRED:
        raise PerformanceError(f'Goal weightage for {employee.full_name or employee.email} in this cycle would be '
                               f'{q2(total)}% (maximum 100%).', 'weightage')


def assign_goals(fields: dict, employees, *, assigned_by) -> list[Goal]:
    employees = list(employees)
    if not employees:
        raise PerformanceError('Select at least one employee.', 'employees')
    with transaction.atomic():
        goals = []
        for emp in employees:
            check_goal_weightage(emp, fields.get('cycle'), fields['weightage'])
            goals.append(Goal.objects.create(employee=emp, assigned_by=assigned_by, **fields))
    for g in goals:
        _notify(g.employee, 'New Goal Assigned', f'A new goal "{g.title}" is due on {g.due_date:%d %b %Y}.',
                'performance_goal_assigned', MODULE_PERFORMANCE, str(g.pk), assigned_by)
    return goals


def goal_status_after_progress(goal: Goal, today=None) -> str:
    if goal.status == Goal.STATUS_CANCELLED:
        return goal.status
    if goal.progress >= HUNDRED:
        return Goal.STATUS_COMPLETED
    today = today or timezone.localdate()
    if goal.due_date < today:
        return Goal.STATUS_OVERDUE
    return Goal.STATUS_IN_PROGRESS if goal.progress > 0 else Goal.STATUS_NOT_STARTED


# ── Achievement thresholds ───────────────────────────────────────────────────

def company_settings() -> PerformanceSettings:
    """The company's defaults (an unsaved default row until HR first saves them)."""
    return PerformanceSettings.objects.first() or PerformanceSettings()


def check_thresholds(review, upper, cap, field=''):
    """Consistency of one effective set of thresholds (all % of target)."""
    if review < HUNDRED or cap < HUNDRED:
        raise PerformanceError('The review threshold and the scoring limit must be at least 100%.', field)
    if review > upper:
        raise PerformanceError('The review threshold cannot be above the upper achievement limit.', field)
    if cap > upper:
        raise PerformanceError('The scoring limit cannot be above the upper achievement limit.', field)


def clean_settings(data: dict, current: PerformanceSettings) -> dict:
    out = {f: to_decimal(data.get(f, getattr(current, f)), f, required=True, minimum=0, maximum=10000)
           for f in THRESHOLD_FIELDS}
    check_thresholds(out['review_threshold'], out['upper_limit'], out['scoring_cap'])
    return out


CYCLE_THRESHOLD_FIELDS = {'review_threshold': 'review_threshold', 'upper_limit': 'upper_limit',
                          'scoring_cap': 'goal_achievement_cap'}


def thresholds_for(cycle: AppraisalCycle | None) -> dict:
    """Effective thresholds: the cycle's overrides, else the company defaults."""
    d = company_settings()
    out = {f: getattr(d, f) for f in THRESHOLD_FIELDS}
    if cycle is not None:
        for f, cf in CYCLE_THRESHOLD_FIELDS.items():
            if getattr(cycle, cf) is not None:
                out[f] = getattr(cycle, cf)
    return out


# ── Progress, achievement, verification ──────────────────────────────────────

AMOUNT_TYPES = (Goal.MEASURE_NUMERIC, Goal.MEASURE_PERCENTAGE)


def achievement_of(goal: Goal, value) -> Decimal | None:
    """Achievement % for a value in the goal's unit (may exceed 100%)."""
    if value is None:
        return None
    if goal.measurement_type in AMOUNT_TYPES:
        if not goal.target_value:
            return None
        return q2(Decimal(value) / goal.target_value * HUNDRED)
    return q2(value)                     # milestone / yes-no: the value is the progress %


def progress_of(goal: Goal, value) -> Decimal:
    ach = achievement_of(goal, value)
    return Decimal('0.00') if ach is None else q2(min(max(ach, Decimal('0')), HUNDRED))


def reported_value(goal: Goal):
    return goal.actual_value if goal.measurement_type in AMOUNT_TYPES else goal.progress


def goal_achievement(goal: Goal) -> Decimal:
    """Reported achievement % (may exceed 100)."""
    return achievement_of(goal, reported_value(goal)) or Decimal('0.00')


def clean_goal_value(goal: Goal, data: dict, *, key: str) -> Decimal:
    """A reported or verified value in the goal's unit, validated for its measurement type and
    the goal's upper achievement limit."""
    if goal.measurement_type in AMOUNT_TYPES:
        if not goal.target_value or goal.target_value <= 0:
            raise PerformanceError('This goal has no valid target; ask your manager to set one.', key)
        value = to_decimal(data.get(key), key, required=True, minimum=0)
        if goal.measurement_type == Goal.MEASURE_PERCENTAGE and value > HUNDRED:
            raise PerformanceError('A percentage cannot be more than 100.', key)
    elif goal.measurement_type == Goal.MEASURE_YES_NO:
        value = to_decimal(data.get(key), key, required=True)
        if value not in (Decimal('0'), HUNDRED):
            raise PerformanceError('For a Yes / No goal use 100 (achieved) or 0 (not achieved).', key)
    else:
        value = to_decimal(data.get(key), key, required=True, minimum=0, maximum=100)
    upper = thresholds_for(goal.cycle)['upper_limit']
    ach = achievement_of(goal, value)
    if ach is not None and ach > upper:
        raise PerformanceError(f'This is {ach}% of the target, above the {q2(upper)}% limit. Please check the value.',
                               key)
    return value


def needs_evidence(goal: Goal, value) -> bool:
    ach = achievement_of(goal, value)
    return ach is not None and ach > thresholds_for(goal.cycle)['review_threshold']


def goal_appraisal(goal: Goal) -> Appraisal | None:
    if not goal.cycle_id:
        return None
    return Appraisal.objects.filter(cycle_id=goal.cycle_id, employee_id=goal.employee_id).first()


def is_locked_for_employee(goal: Goal) -> bool:
    """Locked once the employee has submitted the self-appraisal of the goal's cycle (or the
    cycle has no self-review stage)."""
    a = goal_appraisal(goal)
    return a is not None and a.stage != Appraisal.STAGE_SELF


def is_frozen(goal: Goal) -> bool:
    """The goal's appraisal is finalized — its values are frozen into the appraisal."""
    a = goal_appraisal(goal)
    return a is not None and a.stage in (Appraisal.STAGE_FINALIZED, Appraisal.STAGE_ACKNOWLEDGED)


def check_goal_open(goal: Goal):
    if goal.status == Goal.STATUS_CANCELLED:
        raise PerformanceError('This goal was cancelled.')
    if goal.cycle_id and goal.cycle.status in (AppraisalCycle.STATUS_COMPLETED, AppraisalCycle.STATUS_CANCELLED):
        raise PerformanceError('The appraisal cycle for this goal is closed.')
    if is_frozen(goal):
        raise PerformanceError('The appraisal for this goal is finalized; its values can no longer change.')


def clear_verification(goal: Goal):
    goal.verification_status = Goal.VERIFY_PENDING
    goal.verified_value, goal.verified_by, goal.verified_at, goal.verification_note = None, None, None, ''


def record_progress(goal: Goal, data: dict, *, user) -> GoalUpdate:
    """Reported progress. Numeric / percentage goals take the actual value and their progress is
    calculated (0–100); milestone / yes-no goals take the progress itself. Employees cannot change
    a goal once its self-appraisal is submitted; manager / HR corrections after that need a
    reason. A changed value invalidates an earlier verification."""
    check_goal_open(goal)
    by_employee = goal.employee_id == user.pk
    comment = (data.get('comment') or '').strip()[:5000]
    locked = is_locked_for_employee(goal)
    if by_employee and locked:
        raise PerformanceError('This goal is locked because your self-appraisal has been submitted. '
                               'Ask your manager if a correction is needed.', status=403)
    if not by_employee and locked and not comment:
        raise PerformanceError('Give a reason for correcting a locked goal.', 'comment')
    key = 'actual_value' if goal.measurement_type in AMOUNT_TYPES else 'progress'
    value = clean_goal_value(goal, data, key=key)
    if needs_evidence(goal, value) and not comment:
        raise PerformanceError('This is above the review threshold. Add supporting comments or evidence.', 'comment')
    with transaction.atomic():
        changed = value != reported_value(goal)
        if goal.measurement_type in AMOUNT_TYPES:
            goal.actual_value = value
        goal.progress = progress_of(goal, value)
        if comment and by_employee:
            goal.evidence = comment
        if changed and goal.verification_status == Goal.VERIFY_VERIFIED:
            clear_verification(goal)
        goal.status = goal_status_after_progress(goal)
        goal.save()
        upd = GoalUpdate.objects.create(goal=goal, progress=goal.progress,
                                        actual_value=value if goal.measurement_type in AMOUNT_TYPES else None,
                                        comment=comment, created_by=user)
    return upd


def verify_goal(goal: Goal, data: dict, *, user) -> Goal:
    """Manager / HR confirm the reported value, or correct it with a reason."""
    if not can_manage_goal_for(user, goal.employee):
        raise PerformanceError('Only the manager or HR can verify this goal.', status=403)
    check_goal_open(goal)
    key = 'verified_value'
    reported = reported_value(goal)
    if data.get(key) in (None, ''):
        if reported is None:
            raise PerformanceError('Enter the verified value; nothing has been reported yet.', key)
        data = {**data, key: reported}
    value = clean_goal_value(goal, data, key=key)
    note = (data.get('note') or '').strip()[:5000]
    if (reported is None or value != reported) and not note:
        raise PerformanceError('Give a reason for the corrected value.', 'note')
    if needs_evidence(goal, value) and not (note or goal.evidence.strip()):
        raise PerformanceError('This is above the review threshold; supporting comments or evidence are required.',
                               'note')
    goal.verification_status, goal.verified_value = Goal.VERIFY_VERIFIED, value
    goal.verified_by, goal.verified_at, goal.verification_note = user, timezone.now(), note
    goal.save()
    _notify(goal.employee, 'Goal Verified', f'Your goal "{goal.title}" has been verified.',
            'performance_goal_verified', MODULE_PERFORMANCE, str(goal.pk), user)
    return goal


def goal_result(goal: Goal) -> dict:
    """Verified achievement and the part of it that counts towards appraisal ratings."""
    limits = thresholds_for(goal.cycle)
    verified = achievement_of(goal, goal.verified_value) \
        if goal.verification_status == Goal.VERIFY_VERIFIED else None
    return {'verified_achievement': verified,
            'counted_achievement': None if verified is None else q2(min(verified, limits['scoring_cap'])),
            'thresholds': {k: q2(v) for k, v in limits.items()}}


# ── Rating scales and templates ──────────────────────────────────────────────

def clean_scale(data: dict, scale: RatingScale | None = None) -> dict:
    name = (data.get('name', scale.name if scale else '') or '').strip()
    if not name:
        raise PerformanceError('Name is required.', 'name')
    lo = to_decimal(data.get('min_value', scale.min_value if scale else 1), 'min_value', required=True, minimum=0)
    hi = to_decimal(data.get('max_value', scale.max_value if scale else 5), 'max_value', required=True, maximum=100)
    if hi <= lo:
        raise PerformanceError('Maximum must be greater than minimum.', 'max_value')
    bands_in = data.get('bands', scale.bands if scale else [])
    if not isinstance(bands_in, list) or not bands_in:
        raise PerformanceError('Add at least one rating label.', 'bands')
    bands = []
    for i, b in enumerate(bands_in):
        if not isinstance(b, dict) or not str(b.get('label') or '').strip():
            raise PerformanceError(f'Rating label {i + 1} needs a name.', 'bands')
        bmin = to_decimal(b.get('min'), 'bands', required=True)
        bmax = to_decimal(b.get('max'), 'bands', required=True)
        if bmin > bmax or bmin < lo or bmax > hi:
            raise PerformanceError(f'"{b["label"]}" must be a range within {lo}–{hi}.', 'bands')
        band = {'label': str(b['label']).strip()[:100], 'min': str(bmin), 'max': str(bmax)}
        if b.get('achievement_from') not in (None, ''):
            band['achievement_from'] = str(to_decimal(b['achievement_from'], 'bands', minimum=0, maximum=10000))
        bands.append(band)
    ordered = sorted(bands, key=lambda b: Decimal(b['min']))
    with_ach = [b for b in ordered if 'achievement_from' in b]
    if with_ach:
        if len(with_ach) != len(ordered):
            raise PerformanceError('Give every rating label a goal achievement "from" %, or none.', 'bands')
        if Decimal(ordered[0]['achievement_from']) != 0:
            raise PerformanceError('The lowest rating label must start at 0% goal achievement.', 'bands')
        froms = [Decimal(b['achievement_from']) for b in ordered]
        if any(b <= a for a, b in zip(froms, froms[1:])):
            raise PerformanceError('Goal achievement % must increase with each higher rating label.', 'bands')
    for a, b in zip(ordered, ordered[1:]):
        if Decimal(b['min']) <= Decimal(a['max']) and Decimal(b['min']) != Decimal(a['max']):
            raise PerformanceError(f'"{a["label"]}" and "{b["label"]}" overlap.', 'bands')
    return {'name': name[:100], 'min_value': lo, 'max_value': hi, 'bands': ordered,
            'is_active': bool(data.get('is_active', scale.is_active if scale else True))}


def scale_snapshot(scale: RatingScale) -> dict:
    return {'id': str(scale.pk), 'name': scale.name, 'min': str(scale.min_value), 'max': str(scale.max_value),
            'bands': scale.bands}


def label_for(score: Decimal | None, scale: dict) -> str:
    if score is None:
        return ''
    match = ''
    for b in scale.get('bands', []):
        if Decimal(b['min']) <= score <= Decimal(b['max']):
            match = b['label']      # a boundary belongs to the higher band (bands are sorted)
    return match


def validate_sections(sections) -> list:
    """Sections total 100%; rated questions inside each section total 100%; keys are unique."""
    if not isinstance(sections, list) or not sections:
        raise PerformanceError('Add at least one section.', 'sections')
    out, keys, total = [], set(), Decimal('0')
    for si, s in enumerate(sections, 1):
        if not isinstance(s, dict) or not str(s.get('title') or '').strip():
            raise PerformanceError(f'Section {si} needs a title.', 'sections')
        questions = s.get('questions') or []
        if not isinstance(questions, list) or not questions:
            raise PerformanceError(f'Section "{s["title"]}" needs at least one question.', 'sections')
        qs_out, q_total, rated = [], Decimal('0'), 0
        for qi, q in enumerate(questions, 1):
            if not isinstance(q, dict) or not str(q.get('text') or '').strip():
                raise PerformanceError(f'Question {qi} in "{s["title"]}" needs text.', 'sections')
            qtype = q.get('type') or 'rating'
            if qtype not in QUESTION_TYPES:
                raise PerformanceError(f'Unknown question type "{qtype}".', 'sections')
            weight = Decimal('0') if qtype == 'text' else to_decimal(q.get('weightage'), 'sections',
                                                                      required=True, minimum=0, maximum=100)
            if qtype != 'text':
                rated += 1
                q_total += weight
            key = str(q.get('key') or f's{si}q{qi}')[:64]
            if key in keys:
                key = f's{si}q{qi}'
            keys.add(key)
            qs_out.append({'key': key, 'text': str(q['text']).strip()[:1000], 'type': qtype,
                           'weightage': str(weight), 'mandatory': bool(q.get('mandatory', True))})
        s_weight = to_decimal(s.get('weightage'), 'sections', required=True, minimum=0, maximum=100)
        if rated and q_total != HUNDRED:
            raise PerformanceError(f'Rated questions in "{s["title"]}" total {q_total}% — they must total 100%.',
                                   'sections')
        if not rated and s_weight != 0:
            raise PerformanceError(f'"{s["title"]}" has only text questions, so its weightage must be 0.', 'sections')
        total += s_weight
        out.append({'key': str(s.get('key') or f's{si}')[:64], 'title': str(s['title']).strip()[:200],
                    'weightage': str(s_weight), 'questions': qs_out})
    if total != HUNDRED:
        raise PerformanceError(f'Section weightage totals {total}% — it must total 100%.', 'sections')
    return out


def has_achievement_ranges(scale: dict) -> bool:
    bands = scale.get('bands') or []
    return bool(bands) and all('achievement_from' in b for b in bands)


def goal_score_for(ach: Decimal, scale: dict) -> Decimal:
    """Rating for a goal achievement %, from the rating labels' achievement ranges: inside a label
    the score rises linearly from the label's minimum to its maximum; reaching the top label gives
    the top score. A scale without ranges keeps the plain proportional mapping."""
    lo, hi = Decimal(scale.get('min', '0')), Decimal(scale.get('max', '5'))
    if not has_achievement_ranges(scale):
        return q2(min(max(hi * ach / HUNDRED, lo), hi))
    bands = sorted(scale['bands'], key=lambda b: Decimal(b['achievement_from']))
    for i, b in enumerate(bands):
        start = Decimal(b['achievement_from'])
        if i + 1 == len(bands):
            return q2(Decimal(b['max'])) if ach >= start else q2(lo)
        nxt = Decimal(bands[i + 1]['achievement_from'])
        if start <= ach < nxt:
            bmin, bmax = Decimal(b['min']), Decimal(b['max'])
            return q2(bmin + (bmax - bmin) * (ach - start) / (nxt - start))
    return q2(lo)


def questions_of(snapshot: dict):
    for s in snapshot.get('sections', []):
        for q in s.get('questions', []):
            yield s, q


# ── Cycles ────────────────────────────────────────────────────────────────────

def clean_weights(data, *, goals_allowed: bool) -> dict:
    data = data or {}
    if not isinstance(data, dict):
        raise PerformanceError('Invalid score weights.', 'score_weights')
    out = {k: str(to_decimal(data.get(k, 0), 'score_weights', minimum=0, maximum=100) or Decimal('0'))
           for k in SCORE_COMPONENTS}
    if sum(Decimal(v) for v in out.values()) != HUNDRED:
        raise PerformanceError('Final rating weights must total 100%.', 'score_weights')
    if Decimal(out['goals']) > 0 and not goals_allowed:
        raise PerformanceError('Goals can be part of the rating only when Performance Management is enabled.',
                               'score_weights')
    return out


def check_weights_match_template(weights: dict, sections: list):
    types = {q['type'] for _, q in questions_of({'sections': sections})}
    if Decimal(weights['evaluation']) > 0 and not types & {'kpi', 'rating'}:
        raise PerformanceError('The template has no KPI or rating questions for the evaluation weight.',
                               'score_weights')
    if Decimal(weights['competencies']) > 0 and 'competency' not in types:
        raise PerformanceError('The template has no competency questions for the competencies weight.',
                               'score_weights')


def eligible_employees(cycle: AppraisalCycle, user):
    qs = scoped_employees(user, 'performance.manage_cycles')
    if cycle.branches:
        q = Q()
        for b in cycle.branches:
            q |= Q(branch__iexact=b)
        qs = qs.filter(q)
    if cycle.departments:
        q = Q()
        for d in cycle.departments:
            q |= Q(department__iexact=d)
        qs = qs.filter(q)
    return qs.exclude(is_superuser=True).order_by('full_name')


def _eligible_approver(employee, approver):
    return approver if approver and approver.is_active and approver.pk != employee.pk else None


def launch_cycle(cycle: AppraisalCycle, *, user) -> int:
    if cycle.status != AppraisalCycle.STATUS_DRAFT:
        raise PerformanceError('Only a draft cycle can be launched.')
    tpl = cycle.template
    if tpl is None or not tpl.is_active:
        raise PerformanceError('Choose an active review template.', 'template')
    sections = validate_sections(tpl.sections)
    weights = clean_weights(cycle.score_weights, goals_allowed=module_on(MODULE_PERFORMANCE))
    check_weights_match_template(weights, sections)
    if Decimal(weights['goals']) > 0 and not has_achievement_ranges(scale_snapshot(tpl.rating_scale)):
        raise PerformanceError('Goals count in this cycle: first give each rating label of the scale a goal '
                               'achievement "from" %.', 'score_weights')
    limits = thresholds_for(cycle)
    check_thresholds(limits['review_threshold'], limits['upper_limit'], limits['scoring_cap'], 'review_threshold')
    if cycle.self_review_enabled and not cycle.self_review_deadline:
        raise PerformanceError('Set the self-review deadline.', 'self_review_deadline')
    employees = list(eligible_employees(cycle, user))
    if not employees:
        raise PerformanceError('No eligible employees match this cycle.')
    first = Appraisal.STAGE_SELF if cycle.self_review_enabled else Appraisal.STAGE_MANAGER
    with transaction.atomic():
        cycle = AppraisalCycle.objects.select_for_update().get(pk=cycle.pk)
        if cycle.status != AppraisalCycle.STATUS_DRAFT:
            raise PerformanceError('Only a draft cycle can be launched.')
        cycle.template_snapshot = {'id': str(tpl.pk), 'name': tpl.name, 'sections': sections,
                                   'scale': scale_snapshot(tpl.rating_scale)}
        cycle.score_weights = weights
        cycle.status = AppraisalCycle.STATUS_ACTIVE
        cycle.launched_by, cycle.launched_at = user, timezone.now()
        cycle.save()
        existing = set(Appraisal.objects.filter(cycle=cycle).values_list('employee_id', flat=True))
        created = []
        for emp in employees:
            if emp.pk in existing:
                continue
            manager = _eligible_approver(emp, emp.reporting_manager)
            final = None
            if cycle.final_reviewer == AppraisalCycle.FINAL_APPROVER:
                final = _eligible_approver(emp, emp.reporting_approver)
            created.append(Appraisal(cycle=cycle, employee=emp, manager=manager, final_reviewer=final, stage=first))
        Appraisal.objects.bulk_create(created)
    for a in Appraisal.objects.filter(cycle=cycle).select_related('employee', 'manager'):
        AppraisalEvent.objects.create(appraisal=a, action='launched', to_stage=a.stage, actor=user)
        if a.stage == Appraisal.STAGE_SELF:
            when = f' by {cycle.self_review_deadline:%d %b %Y}' if cycle.self_review_deadline else ''
            _notify(a.employee, 'Appraisal Started', f'Your appraisal "{cycle.name}" has started. '
                    f'Please complete your self-review{when}.', 'appraisal_launched', MODULE_APPRAISAL, str(a.pk), user)
        else:
            _notify(a.manager, 'Appraisal Review Pending', f'Please review {a.employee.full_name} for '
                    f'"{cycle.name}".', 'appraisal_review_pending', MODULE_APPRAISAL, str(a.pk), user)
    return len(created)


def close_cycle(cycle: AppraisalCycle, *, user):
    if cycle.status != AppraisalCycle.STATUS_ACTIVE:
        raise PerformanceError('Only an active cycle can be closed.')
    cycle.status, cycle.closed_by, cycle.closed_at = AppraisalCycle.STATUS_COMPLETED, user, timezone.now()
    cycle.save()


def cancel_cycle(cycle: AppraisalCycle, *, user, reason: str):
    if cycle.status not in (AppraisalCycle.STATUS_DRAFT, AppraisalCycle.STATUS_ACTIVE):
        raise PerformanceError('This cycle can no longer be cancelled.')
    if not (reason or '').strip():
        raise PerformanceError('A reason is required.', 'reason')
    with transaction.atomic():
        cycle.status, cycle.cancel_reason = AppraisalCycle.STATUS_CANCELLED, reason.strip()[:2000]
        cycle.closed_by, cycle.closed_at = user, timezone.now()
        cycle.save()
        for a in cycle.appraisals.exclude(stage__in=(Appraisal.STAGE_FINALIZED, Appraisal.STAGE_ACKNOWLEDGED)):
            AppraisalEvent.objects.create(appraisal=a, action='cycle_cancelled', from_stage=a.stage,
                                          to_stage=Appraisal.STAGE_CANCELLED, comment=cycle.cancel_reason, actor=user)
            a.stage = Appraisal.STAGE_CANCELLED
            a.save(update_fields=['stage', 'updated_at'])


# ── Appraisal access ─────────────────────────────────────────────────────────

HR_VIEW_PERMS = ('performance.view', 'performance.manage_cycles', 'performance.finalize', 'performance.view_reports')


def appraisal_scope_q(user) -> Q:
    return widen(Q(employee=user) | Q(manager=user) | Q(final_reviewer=user),
                 hr_scope_q(user, *HR_VIEW_PERMS), 'employee__')


def is_hr_for(user, a: Appraisal, *perms) -> bool:
    return a.employee_id != user.pk and in_hr_scope(user, a.employee, *perms)


def can_view_appraisal(user, a: Appraisal) -> bool:
    return (a.employee_id == user.pk or a.manager_id == user.pk or a.final_reviewer_id == user.pk
            or is_hr_for(user, a, *HR_VIEW_PERMS))


def actor_role(user, a: Appraisal) -> str | None:
    """The answer role `user` acts as at the appraisal's current stage (None = may not act)."""
    if a.cycle.status != AppraisalCycle.STATUS_ACTIVE:
        return None
    if a.stage == Appraisal.STAGE_SELF:
        return AppraisalAnswer.ROLE_SELF if a.employee_id == user.pk else None
    if a.employee_id == user.pk:
        return None                                    # never review yourself
    if a.stage == Appraisal.STAGE_MANAGER:
        if a.manager_id == user.pk:
            return AppraisalAnswer.ROLE_MANAGER
        if a.manager_id is None and is_hr_for(user, a, 'performance.manage_cycles', 'performance.finalize'):
            return AppraisalAnswer.ROLE_MANAGER         # HR covers a missing reporting manager
        return None
    if a.stage == Appraisal.STAGE_FINAL:
        if a.final_reviewer_id == user.pk or is_hr_for(user, a, 'performance.finalize'):
            return AppraisalAnswer.ROLE_FINAL
    return None


# ── Answers and scores ───────────────────────────────────────────────────────

def save_answers(a: Appraisal, role: str, answers, *, user):
    if not isinstance(answers, list):
        raise PerformanceError('Invalid answers.', 'answers')
    snap = a.cycle.template_snapshot
    scale = snap.get('scale', {})
    lo, hi = Decimal(scale.get('min', '0')), Decimal(scale.get('max', '5'))
    qmap = {q['key']: q for _, q in questions_of(snap)}
    for item in answers:
        if not isinstance(item, dict):
            raise PerformanceError('Invalid answers.', 'answers')
        q = qmap.get(str(item.get('question_key')))
        if q is None:
            raise PerformanceError('Unknown question.', 'answers')
        rating = None
        if q['type'] != 'text':
            rating = to_decimal(item.get('rating'), 'answers', minimum=lo, maximum=hi)
        AppraisalAnswer.objects.update_or_create(
            appraisal=a, question_key=q['key'], role=role,
            defaults={'rating': rating, 'comment': (item.get('comment') or '').strip()[:5000], 'updated_by': user})


def check_mandatory(a: Appraisal, role: str):
    given = {x.question_key: x for x in a.answers.filter(role=role)}
    for s, q in questions_of(a.cycle.template_snapshot):
        if not q.get('mandatory'):
            continue
        ans = given.get(q['key'])
        missing = ans is None or (ans.rating is None if q['type'] != 'text' else not ans.comment.strip())
        if missing and role == AppraisalAnswer.ROLE_FINAL:
            continue        # the final reviewer may accept the manager's ratings as they are
        if missing:
            raise PerformanceError(f'Answer the mandatory question "{q["text"][:80]}" in "{s["title"]}".', 'answers')


def _weighted(a: Appraisal, types) -> Decimal | None:
    """Weighted average rating over questions of `types` — the final reviewer's rating wins
    over the manager's for the same question."""
    ratings = {}
    for ans in a.answers.filter(role__in=(AppraisalAnswer.ROLE_MANAGER, AppraisalAnswer.ROLE_FINAL)):
        if ans.rating is None:
            continue
        if ans.role == AppraisalAnswer.ROLE_FINAL or ans.question_key not in ratings:
            ratings[ans.question_key] = ans.rating
    num = den = Decimal('0')
    for s, q in questions_of(a.cycle.template_snapshot):
        if q['type'] not in types or q['key'] not in ratings:
            continue
        w = Decimal(s['weightage']) * Decimal(q['weightage']) / HUNDRED
        num += ratings[q['key']] * w
        den += w
    return q2(num / den) if den else None


def cycle_goals(a: Appraisal):
    return Goal.objects.filter(employee=a.employee, cycle=a.cycle).exclude(status=Goal.STATUS_CANCELLED)


def goals_used(a: Appraisal) -> bool:
    weight = Decimal(str((a.cycle.score_weights or {}).get('goals', 0) or 0))
    return weight > 0 and module_on(MODULE_PERFORMANCE)


def goals_result(a: Appraisal) -> tuple[Decimal | None, Decimal | None]:
    """(achievement counted %, score on the rating scale) from VERIFIED goal values only. Each
    goal counts up to the scoring cap; the score comes from the rating labels' achievement
    ranges (by default 100% = Meets Expectations)."""
    goals = [g for g in cycle_goals(a) if g.verification_status == Goal.VERIFY_VERIFIED]
    total_w = sum((g.weightage for g in goals), Decimal('0'))
    if not goals or total_w <= 0:
        return None, None
    cap = thresholds_for(a.cycle)['scoring_cap']
    ach = q2(sum((min(achievement_of(g, g.verified_value), cap) * g.weightage for g in goals), Decimal('0'))
             / total_w)
    return ach, goal_score_for(ach, a.cycle.template_snapshot.get('scale', {}))


def unverified_goals(a: Appraisal) -> int:
    return cycle_goals(a).exclude(verification_status=Goal.VERIFY_VERIFIED).count() if goals_used(a) else 0


def goal_snapshot(a: Appraisal) -> list:
    """Goal values as rated — stored on the appraisal at finalization."""
    if not goals_used(a):
        return []
    s_ = lambda v: str(v) if v is not None else None  # noqa: E731
    out = []
    for g in cycle_goals(a).select_related('verified_by'):
        r = goal_result(g)
        out.append({'id': str(g.pk), 'title': g.title, 'measurement_type': g.measurement_type,
                    'target_value': s_(g.target_value), 'reported_value': s_(reported_value(g)),
                    'verified_value': s_(g.verified_value), 'weightage': s_(g.weightage),
                    'reported_achievement': s_(goal_achievement(g)),
                    'verified_achievement': s_(r['verified_achievement']),
                    'counted_achievement': s_(r['counted_achievement']),
                    'verified_by': g.verified_by.full_name if g.verified_by_id else '',
                    'verified_at': g.verified_at.isoformat() if g.verified_at else '',
                    'verification_note': g.verification_note})
    return out


def compute_scores(a: Appraisal) -> dict:
    weights = {k: Decimal(v) for k, v in (a.cycle.score_weights or {}).items()}
    evaluation = _weighted(a, ('kpi', 'rating'))
    competency = _weighted(a, ('competency',))
    ach, goal_score = goals_result(a) if goals_used(a) else (None, None)
    parts = {'evaluation': evaluation, 'competencies': competency, 'goals': goal_score}
    num = den = Decimal('0')
    for k, w in weights.items():
        if w > 0 and parts.get(k) is not None:
            num += parts[k] * w
            den += w
    final = q2(num / den) if den else None      # re-normalised when a component has no data yet
    return {'evaluation_score': evaluation, 'competency_score': competency, 'goal_achievement': ach,
            'goal_score': goal_score, 'final_score': final,
            'final_label': label_for(final, a.cycle.template_snapshot.get('scale', {}))}


def _scores_data(a: Appraisal) -> dict:
    return {k: (str(getattr(a, k)) if getattr(a, k) is not None else None)
            for k in ('evaluation_score', 'competency_score', 'goal_achievement', 'goal_score', 'final_score')} | {
        'final_label': a.final_label}


def _apply_scores(a: Appraisal):
    for k, v in compute_scores(a).items():
        setattr(a, k, v if v is not None or k != 'final_label' else '')


# ── Workflow ─────────────────────────────────────────────────────────────────

def _locked(a: Appraisal) -> Appraisal:
    # Lock only the appraisal row: reviewers are optional (outer joins), which PostgreSQL won't lock.
    return Appraisal.objects.select_for_update(of=('self',)).select_related(
        'cycle', 'employee', 'manager', 'final_reviewer').get(pk=a.pk)


def _event(a, action, frm, to, user, comment='', data=None):
    AppraisalEvent.objects.create(appraisal=a, action=action, from_stage=frm, to_stage=to, actor=user,
                                  comment=comment, data=data or {})


def _hr_users(a: Appraisal):
    from apps.accounts.models import RolePermission, User
    role_ids = RolePermission.objects.filter(
        permission__codename__in=('performance.finalize', 'settings.edit')).values_list('role_id', flat=True)
    users = User.objects.filter(is_active=True, role_id__in=role_ids).exclude(pk=a.employee_id)
    return [u for u in users if in_hr_scope(u, a.employee, 'performance.finalize')][:20]


def submit(a: Appraisal, *, user, answers=None) -> Appraisal:
    with transaction.atomic():
        a = _locked(a)
        role = actor_role(user, a)
        if role is None:
            raise PerformanceError('You cannot submit this appraisal at its current stage.', status=403)
        if answers:
            save_answers(a, role, answers, user=user)
        check_mandatory(a, role)
        if role != AppraisalAnswer.ROLE_SELF:
            pending = unverified_goals(a)
            if pending:
                raise PerformanceError(f'{pending} goal(s) in this cycle still need manager or HR verification.')
        frm, now, name = a.stage, timezone.now(), a.cycle.name
        if role == AppraisalAnswer.ROLE_SELF:
            a.stage, a.self_submitted_at, a.return_comment = Appraisal.STAGE_MANAGER, now, ''
            _event(a, 'self_submitted', frm, a.stage, user)
        elif role == AppraisalAnswer.ROLE_MANAGER:
            a.manager_submitted_at, a.return_comment = now, ''
            _apply_scores(a)
            if a.cycle.final_reviewer == AppraisalCycle.FINAL_NONE:
                _finalize(a, user)
            else:
                a.stage = Appraisal.STAGE_FINAL
            _event(a, 'manager_submitted', frm, a.stage, user,
                   data=_scores_data(a) | ({'goals': a.goal_snapshot} if a.goal_snapshot else {}))
        else:
            _apply_scores(a)
            _finalize(a, user)
            _event(a, 'finalized', frm, a.stage, user, data=_scores_data(a) | {'goals': a.goal_snapshot})
        a.save()
    emp = a.employee.full_name or a.employee.email
    if a.stage == Appraisal.STAGE_MANAGER:
        targets = [a.manager] if a.manager else _hr_users(a)
        for t in targets:
            _notify(t, 'Self-Appraisal Submitted', f'{emp} submitted the self-review for "{name}".',
                    'appraisal_self_submitted', MODULE_APPRAISAL, str(a.pk), user)
    elif a.stage == Appraisal.STAGE_FINAL:
        targets = [a.final_reviewer] if a.final_reviewer else _hr_users(a)
        for t in targets:
            _notify(t, 'Final Appraisal Review Pending', f'The manager review of {emp} for "{name}" is ready for '
                    'your final review.', 'appraisal_final_pending', MODULE_APPRAISAL, str(a.pk), user)
    elif a.stage in (Appraisal.STAGE_FINALIZED, Appraisal.STAGE_ACKNOWLEDGED):
        ack = ' Please review and acknowledge it.' if a.cycle.requires_acknowledgement else ''
        _notify(a.employee, 'Appraisal Finalized', f'Your appraisal "{name}" has been finalized.{ack}',
                'appraisal_finalized', MODULE_APPRAISAL, str(a.pk), user)
    return a


def _finalize(a: Appraisal, user):
    a.goal_snapshot = goal_snapshot(a)          # verified goal values frozen with the rating
    a.stage = Appraisal.STAGE_FINALIZED if a.cycle.requires_acknowledgement else Appraisal.STAGE_ACKNOWLEDGED
    a.finalized_by, a.finalized_at = user, timezone.now()


def return_for_correction(a: Appraisal, *, user, comment: str) -> Appraisal:
    if not (comment or '').strip():
        raise PerformanceError('A comment is required when returning an appraisal.', 'comment')
    with transaction.atomic():
        a = _locked(a)
        role = actor_role(user, a)
        if role == AppraisalAnswer.ROLE_MANAGER and a.cycle.self_review_enabled:
            to, target = Appraisal.STAGE_SELF, a.employee
        elif role == AppraisalAnswer.ROLE_FINAL:
            to, target = Appraisal.STAGE_MANAGER, a.manager
        else:
            raise PerformanceError('You cannot return this appraisal at its current stage.', status=403)
        frm = a.stage
        a.stage, a.return_comment = to, comment.strip()[:5000]
        a.save()
        _event(a, 'returned', frm, to, user, comment=a.return_comment)
    recipients = [target] if target else _hr_users(a)
    for t in recipients:
        _notify(t, 'Appraisal Returned for Correction', f'"{a.cycle.name}" for {a.employee.full_name} was returned: '
                f'{a.return_comment[:200]}', 'appraisal_returned', MODULE_APPRAISAL, str(a.pk), user)
    return a


def acknowledge(a: Appraisal, *, user, comment: str = '') -> Appraisal:
    with transaction.atomic():
        a = _locked(a)
        if a.employee_id != user.pk:
            raise PerformanceError('Only the employee can acknowledge their appraisal.', status=403)
        if a.stage != Appraisal.STAGE_FINALIZED:
            raise PerformanceError('This appraisal is not waiting for your acknowledgement.')
        a.stage, a.acknowledged_at = Appraisal.STAGE_ACKNOWLEDGED, timezone.now()
        a.acknowledgement_comment = (comment or '').strip()[:5000]
        a.save()
        _event(a, 'acknowledged', Appraisal.STAGE_FINALIZED, a.stage, user, comment=a.acknowledgement_comment)
    if a.finalized_by:
        _notify(a.finalized_by, 'Appraisal Acknowledged', f'{a.employee.full_name} acknowledged "{a.cycle.name}".',
                'appraisal_acknowledged', MODULE_APPRAISAL, str(a.pk), user)
    return a


def reopen(a: Appraisal, *, user, reason: str) -> Appraisal:
    if not (reason or '').strip():
        raise PerformanceError('A reason is required to reopen an appraisal.', 'reason')
    with transaction.atomic():
        a = _locked(a)
        if not is_hr_for(user, a, 'performance.finalize'):
            raise PerformanceError('You do not have permission to reopen this appraisal.', status=403)
        if a.stage not in (Appraisal.STAGE_FINALIZED, Appraisal.STAGE_ACKNOWLEDGED):
            raise PerformanceError('Only a finalized appraisal can be reopened.')
        if a.cycle.status != AppraisalCycle.STATUS_ACTIVE:
            raise PerformanceError('The appraisal cycle is closed.')
        frm = a.stage
        previous = _scores_data(a) | {
            'finalized_by': str(a.finalized_by_id or ''), 'finalized_at': a.finalized_at.isoformat() if a.finalized_at else '',
            'acknowledged_at': a.acknowledged_at.isoformat() if a.acknowledged_at else '',
            'goals': a.goal_snapshot,
            'answers': [{'question_key': x.question_key, 'role': x.role,
                         'rating': str(x.rating) if x.rating is not None else None, 'comment': x.comment}
                        for x in a.answers.all()]}
        a.stage = Appraisal.STAGE_FINAL
        a.acknowledged_at, a.acknowledgement_comment = None, ''
        a.reopen_count += 1
        a.save()
        _event(a, 'reopened', frm, a.stage, user, comment=reason.strip()[:5000], data={'previous': previous})
    return a


def reassign(a: Appraisal, *, user, manager=None, final_reviewer=None, set_manager=False, set_final=False):
    if not in_hr_scope(user, a.employee, 'performance.manage_cycles') or a.employee_id == user.pk:
        raise PerformanceError('You do not have permission to reassign reviewers.', status=403)
    if a.stage in (Appraisal.STAGE_FINALIZED, Appraisal.STAGE_ACKNOWLEDGED, Appraisal.STAGE_CANCELLED):
        raise PerformanceError('Reviewers cannot be changed on a completed appraisal.')
    for who in (manager, final_reviewer):
        if who is not None and who.pk == a.employee_id:
            raise PerformanceError('An employee cannot review their own appraisal.')
    old = {'manager': str(a.manager_id or ''), 'final_reviewer': str(a.final_reviewer_id or '')}
    if set_manager:
        a.manager = manager
    if set_final:
        a.final_reviewer = final_reviewer
    a.save()
    _event(a, 'reassigned', a.stage, a.stage, user,
           data={'previous': old, 'manager': str(a.manager_id or ''), 'final_reviewer': str(a.final_reviewer_id or '')})
    return a

