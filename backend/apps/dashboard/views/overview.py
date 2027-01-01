import logging

from django.conf import settings as django_settings
from django.core.cache import cache
from django.db import connection as db_connection
from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.services_headcount import current_workforce
from apps.accounts.services_time_exclusion import is_time_excluded, time_tracked_q
from core.permissions import HasCompletedOnboarding, has_perm as _has_perm, HasCompletedOnboardingStatus
from core.responses import error, success

logger = logging.getLogger(__name__)
_DENIED = 'You do not have permission to perform this action.'

_TTL_HEADCOUNT     = 12 * 3600   # 12 h
_TTL_FUNNEL        = 10 * 60     # 10 min
_TTL_ACTION_QUEUE  = 45          # seconds — action-queue counts, short TTL to stay near-real-time
_TTL_ATTENDANCE    = 3  * 60     # today's attendance breakdown


def _is_system_admin(user):
    return _has_perm(user, 'settings.edit')


def _is_hr_or_admin(user):
    return _has_perm(user, 'employees.view')


def _hr_dashboard_branch(user):
    """
    Branch to scope the HR dashboard's KPI/action-queue counts to, or None for
    company-wide totals. Checks the dedicated 'dashboard.view_company_wide'
    permission rather than 'settings.edit' — that permission has historically
    also been granted to the HR role itself (see seed migration
    0002_seed_roles_permissions), which would make company-wide totals leak
    to branch HR users if used here. Seeded to system_admin only (migration
    0173) — same effective behavior as before, but revocable/grantable per
    role like every other permission in this codebase, not a hardcoded role
    name.
    """
    if not user:
        return None
    if _has_perm(user, 'dashboard.view_company_wide'):
        return None
    return user.branch or None


def _todays_attendance(employee, today):
    """
    Shared 'today's attendance' lookup — used by HRKPIView, EmployeeKPIView,
    and EmployeeAttendanceStatusView. Returns (today_attendance, is_clocked_in);
    today_attendance is None when there's no record for today yet.
    """
    from apps.attendance.models import AttendanceRecord

    record = AttendanceRecord.objects.filter(employee=employee, date=today).first()
    if not record:
        return None, False
    today_attendance = {
        'status':                record.status,
        'first_punch_in':        str(record.first_punch_in) if record.first_punch_in else None,
        'last_punch_out':        str(record.last_punch_out) if record.last_punch_out else None,
        'total_working_minutes': record.total_working_minutes,
    }
    is_clocked_in = bool(record.first_punch_in and not record.last_punch_out)
    return today_attendance, is_clocked_in


def _headcount_data():
    """Shared department headcount — cached 12 h, used by both dashboards.

    Groups each active user by their *resolved* department name — walking
    up from their current Position's Org Unit (via Placement) to the
    nearest ancestor-or-self unit marked `is_department_level` (same rule
    as apps.accounts.services_approval.resolve_employee_department_name()),
    falling back to the legacy User.department string otherwise. A plain
    `.values('department')` group-by on the raw string alone would
    undercount anyone placed on a Position whose User.department was never
    separately kept in sync. Computed as one batched pass (3 queries
    total, not per-user), since this can run cold against the whole
    active headcount — the unit tree itself is small enough to load whole
    and walk in Python rather than round-tripping per employee."""
    rows = cache.get('dashboard:hr:headcount')
    if rows is None:
        from collections import Counter
        from django.db.models import Q
        from apps.accounts.models import OrgUnit, Placement, User

        today = timezone.localdate()
        position_unit_by_employee = dict(
            Placement.objects.filter(effective_from__lte=today)
            .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=today))
            .values_list('employee_id', 'position__org_unit_id')
        )
        units = {u.id: u for u in OrgUnit.objects.only('id', 'parent_id', 'name', 'is_department_level')}

        def _resolve_unit_department(unit_id):
            seen = set()
            while unit_id is not None and unit_id not in seen:
                unit = units.get(unit_id)
                if unit is None:
                    return None
                if unit.is_department_level:
                    return unit.name
                seen.add(unit_id)
                unit_id = unit.parent_id
            return None

        counts = Counter()
        for user_id, legacy_dept in User.objects.filter(is_active=True, login_disabled=False).values_list('id', 'department'):
            unit_id = position_unit_by_employee.get(user_id)
            name = (_resolve_unit_department(unit_id) if unit_id else None) or legacy_dept
            if name:
                counts[name] += 1
        rows = [{'department': name, 'count': count} for name, count in counts.most_common()]
        cache.set('dashboard:hr:headcount', rows, _TTL_HEADCOUNT)
    return rows


# ─── System Admin KPIs ────────────────────────────────────────────────────────

class SystemAdminKPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _is_system_admin(request.user):
            return error(_DENIED, http_status=403)

        from apps.accounts.models import User, SMTPSettings
        from apps.branch.models import Branch
        from apps.hrms.models import LeaveRequest, Expense, REQ_PENDING, REQ_L2_PENDING

        # Slow-changing aggregate — cached like HRKPIView.total_workforce below.
        # Excludes employee_id='' the same way EmployeeListCreateView.get()
        # does — those are portal candidates / accounts (e.g. the initial
        # system_admin login) that were never onboarded as an employee, so
        # counting them here disagreed with the Employees list, which always
        # excludes them.
        total_employees = cache.get('dashboard:sysadmin:total_employees')
        if total_employees is None:
            total_employees = current_workforce().count()
            cache.set('dashboard:sysadmin:total_employees', total_employees, 5 * 60)

        # Pending-action counts — deliberately NOT cached (matches HRKPIView's
        # "Real-time counts — not cached per spec": an admin acting on one of
        # these expects the number to move immediately, not after a TTL).
        leave_pending        = LeaveRequest.objects.filter(status__in=[REQ_PENDING, REQ_L2_PENDING]).count()
        expense_pending      = Expense.objects.filter(status='pending').count()
        onboarding_submitted = User.objects.filter(
            onboarding_status=User.ONBOARDING_SUBMITTED, is_active=True, login_disabled=False
        ).count()
        pending_approvals = leave_pending + expense_pending + onboarding_submitted

        # Onboarding funnel — same category as the (already-cached) recruitment
        # funnel, not an action queue, so it's fine to cache.
        employees_onboarding = cache.get('dashboard:sysadmin:employees_onboarding')
        if employees_onboarding is None:
            employees_onboarding = User.objects.filter(
                onboarding_status__in=[
                    User.ONBOARDING_PENDING,
                    User.ONBOARDING_DRAFT,
                    User.ONBOARDING_SUBMITTED,
                ],
                is_active=True, login_disabled=False,
            ).count()
            cache.set('dashboard:sysadmin:employees_onboarding', employees_onboarding, _TTL_FUNNEL)

        active_branches = cache.get('dashboard:sysadmin:active_branches')
        if active_branches is None:
            active_branches = Branch.objects.filter(status=Branch.STATUS_ACTIVE).count()
            cache.set('dashboard:sysadmin:active_branches', active_branches, _TTL_HEADCOUNT)

        try:
            db_connection.ensure_connection()
            database_status = True
        except Exception:
            database_status = False

        mail_status    = SMTPSettings.get_active() is not None
        storage_status = bool(getattr(django_settings, 'IMAGEKIT_PRIVATE_KEY', ''))

        return success('KPIs retrieved.', data={
            'total_employees':      total_employees,
            'pending_approvals':    pending_approvals,
            'employees_onboarding': employees_onboarding,
            'active_branches':      active_branches,
            'api_status':           True,
            'database_status':      database_status,
            'mail_status':          mail_status,
            'storage_status':       storage_status,
        })


# ─── System Admin Announcement ────────────────────────────────────────────────

class SystemAdminAnnouncementView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _is_system_admin(request.user):
            return error(_DENIED, http_status=403)

        from apps.announcements.services_announcements_visibility import visible_announcements

        # Only a live announcement (published, not expired, not archived) this admin may see: never a draft or a scheduled one.
        ann = visible_announcements(request.user).select_related('posted_by').order_by(
            '-is_pinned', '-published_at', '-created_at', '-id',
        ).first()
        if ann is None:
            return success('No announcements found.', data=None)

        return success('Latest announcement retrieved.', data={
            'id':         ann.id,
            'title':      ann.title,
            'body':       ann.body,
            'category':   ann.category,
            'visibility': ann.visibility,
            'is_pinned':  ann.is_pinned,
            'posted_by':  ann.posted_by.full_name if ann.posted_by else None,
            'created_at': ann.created_at.isoformat(),
        })


# ─── System Admin Pending Approvals ──────────────────────────────────────────

class SystemAdminPendingApprovalsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _is_system_admin(request.user):
            return error(_DENIED, http_status=403)

        from apps.accounts.models import User
        from apps.hrms.models import LeaveRequest, Expense, REQ_PENDING, REQ_L2_PENDING

        leave_requests     = LeaveRequest.objects.filter(status__in=[REQ_PENDING, REQ_L2_PENDING]).count()
        expense_claims     = Expense.objects.filter(status='pending').count()
        onboarding_reviews = User.objects.filter(
            onboarding_status=User.ONBOARDING_SUBMITTED, is_active=True, login_disabled=False
        ).count()
        separation_requests = 0  # model not yet implemented

        return success('Pending approvals retrieved.', data={
            'leave_requests':      leave_requests,
            'expense_claims':      expense_claims,
            'onboarding_reviews':  onboarding_reviews,
            'separation_requests': separation_requests,
            'total_pending':       leave_requests + expense_claims + onboarding_reviews,
        })


# ─── Department Headcount (shared) ───────────────────────────────────────────

class SystemAdminDepartmentHeadcountView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _is_system_admin(request.user):
            return error(_DENIED, http_status=403)
        return success('Department headcount retrieved.', data=_headcount_data())


class HRDepartmentHeadcountView(APIView):
    """Shared headcount endpoint — HR and System Admin."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _is_hr_or_admin(request.user):
            return error(_DENIED, http_status=403)
        return success('Department headcount retrieved.', data=_headcount_data())


# ─── HR KPIs ──────────────────────────────────────────────────────────────────

class HRKPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _is_hr_or_admin(request.user):
            return error(_DENIED, http_status=403)

        from apps.accounts.models import User
        from apps.attendance.models import AttendanceCorrection
        from apps.hrms.models import LeaveRequest, Expense, REQ_PENDING, REQ_L2_PENDING
        from apps.recruitment.models import Candidate

        today = timezone.localdate()
        branch = _hr_dashboard_branch(request.user)
        cache_scope = branch or 'all'

        total_workforce = cache.get(f'dashboard:hr:kpis:workforce:{cache_scope}')
        if total_workforce is None:
            # Excludes employee_id='' — see SystemAdminKPIView.total_employees
            # above for why (matches EmployeeListCreateView.get()'s own filter).
            workforce_qs = current_workforce()
            if branch:
                workforce_qs = workforce_qs.filter(branch=branch)
            total_workforce = workforce_qs.count()
            cache.set(f'dashboard:hr:kpis:workforce:{cache_scope}', total_workforce, 5 * 60)

        active_interviews = cache.get(f'dashboard:hr:kpis:interviews:{cache_scope}')
        if active_interviews is None:
            interviews_qs = Candidate.objects.filter(
                status__in=[Candidate.STATUS_INTERVIEW_SCHEDULED, Candidate.STATUS_INTERVIEW_DONE]
            )
            if branch:
                interviews_qs = interviews_qs.filter(branch__branch_name=branch)
            active_interviews = interviews_qs.count()
            cache.set(f'dashboard:hr:kpis:interviews:{cache_scope}', active_interviews, _TTL_FUNNEL)

        # Real-time counts — not cached per spec
        leave_qs      = LeaveRequest.objects.filter(status__in=[REQ_PENDING, REQ_L2_PENDING])
        expense_qs    = Expense.objects.filter(status='pending')
        onboarding_qs = User.objects.filter(onboarding_status=User.ONBOARDING_SUBMITTED, is_active=True, login_disabled=False)
        correction_qs = AttendanceCorrection.objects.filter(status=AttendanceCorrection.STATUS_PENDING)
        if branch:
            leave_qs      = leave_qs.filter(employee__branch=branch)
            expense_qs    = expense_qs.filter(employee__branch=branch)
            onboarding_qs = onboarding_qs.filter(branch=branch)
            correction_qs = correction_qs.filter(employee__branch=branch)
        leave_pending      = leave_qs.count()
        expense_pending    = expense_qs.count()
        onboarding_pending = onboarding_qs.count()
        correction_pending = correction_qs.count()
        pending_actions = leave_pending + expense_pending + onboarding_pending

        # Requesting user's own attendance today
        today_attendance, clocked_in = _todays_attendance(request.user, today)

        return success('HR dashboard KPIs fetched successfully.', data={
            'total_workforce':               total_workforce,
            'pending_actions':               pending_actions,
            'active_interviews':             active_interviews,
            'employees_on_probation':        0,
            'clocked_in':                    clocked_in,
            'today_attendance':              today_attendance,
            'attendance_correction_pending': correction_pending,
        })


# ─── HR Action Queue ──────────────────────────────────────────────────────────

class HRActionQueueView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _is_hr_or_admin(request.user):
            return error(_DENIED, http_status=403)

        branch = _hr_dashboard_branch(request.user)

        # Short TTL rather than a full skip: this endpoint is hit on every
        # dashboard load, and a 45s-stale badge count is an acceptable
        # trade-off for the load reduction — long enough to matter under
        # concurrent traffic, short enough that no admin will notice.
        cache_key = f'dashboard:hr:action_queue:{branch or "all"}'
        cached = cache.get(cache_key)
        if cached is not None:
            return success('Action queue retrieved.', data={**cached, **_approval_extras(request.user, branch)})

        from apps.accounts.models import User
        from apps.attendance.models import AttendanceCorrection
        from apps.hrms.models import LeaveRequest, Expense, REQ_PENDING, REQ_L2_PENDING
        from apps.recruitment.models import Candidate

        candidate_qs  = Candidate.objects.filter(
            status=Candidate.STATUS_SELECTED, details_filled=True, hr_approved=False,
        )
        leave_qs      = LeaveRequest.objects.filter(status__in=[REQ_PENDING, REQ_L2_PENDING])
        correction_qs = AttendanceCorrection.objects.filter(status=AttendanceCorrection.STATUS_PENDING)
        expense_qs    = Expense.objects.filter(status='pending')
        onboarding_qs = User.objects.filter(onboarding_status=User.ONBOARDING_SUBMITTED, is_active=True, login_disabled=False)
        if branch:
            # Same branch matching as the headcount (any case, or the linked branch), so a differently typed branch never reads 0.
            from apps.accounts.services_headcount import in_branch
            people        = in_branch(User.objects.all(), branch)
            candidate_qs  = candidate_qs.filter(branch__branch_name__iexact=str(branch).strip())
            leave_qs      = leave_qs.filter(employee__in=people)
            correction_qs = correction_qs.filter(employee__in=people)
            expense_qs    = expense_qs.filter(employee__in=people)
            onboarding_qs = onboarding_qs.filter(pk__in=people)

        candidate_reviews      = candidate_qs.count()
        leave_approvals        = leave_qs.count()
        attendance_corrections = correction_qs.count()
        expense_claims         = expense_qs.count()
        onboarding_reviews     = onboarding_qs.count()

        total = candidate_reviews + leave_approvals + attendance_corrections + expense_claims + onboarding_reviews

        data = {
            'total_pending':           total,
            'candidate_reviews':       candidate_reviews,
            'leave_approvals':         leave_approvals,
            'attendance_corrections':  attendance_corrections,
            'expense_claims':          expense_claims,
            'onboarding_reviews':      onboarding_reviews,
            'separation_requests':     0,
        }
        cache.set(cache_key, data, _TTL_ACTION_QUEUE)
        # Not cached with the counts above: each depends on what this viewer may approve, not just on the branch.
        return success('Action queue retrieved.', data={**data, **_approval_extras(request.user, branch)})


# Days ahead that a probation end counts as "due for confirmation" on the dashboard.
_PROBATION_DUE_WINDOW_DAYS = 30


def _approval_extras(user, branch):
    """Work beyond the cached action queue, for the Workforce dashboard's priority inbox: pending separations (and how many end
    within a week), settlements still open after the last working day, work-from-home requests, Face ID registrations and
    submitted timesheets, plus probations ending within 30 days. Each is the count for the viewer's branch, without the viewer's
    own requests (nobody decides their own), or None when the viewer may not act on that kind (so the inbox leaves it out).
    These are additive keys; total_pending above keeps its meaning (other widgets add some of these kinds to it themselves)."""
    from apps.accounts.models import User
    from apps.accounts.services_headcount import in_branch
    from apps.attendance.models import FaceRegistrationRequest
    from apps.attendance.models_timesheet import STATUS_SUBMITTED, Timesheet
    from apps.hrms.models import (
        REQ_L2_PENDING, REQ_PENDING, SEP_APPROVED, SEP_PENDING, SEP_SETTLEMENT_FINALIZED, SEP_STAGE2_PENDING,
        SeparationRequest, WorkFromHomeRequest,
    )

    people = in_branch(User.objects.all(), branch) if branch else None
    today = timezone.localdate()

    def scoped(queryset):
        queryset = queryset.exclude(employee=user)
        return queryset if people is None else queryset.filter(employee__in=people)

    def count_if(permission, queryset):
        return scoped(queryset).count() if _has_perm(user, permission) else None

    pending_exits = SeparationRequest.objects.filter(status__in=[SEP_PENDING, SEP_STAGE2_PENDING])
    unsettled = (
        SeparationRequest.objects.filter(status=SEP_APPROVED, proposed_last_working_day__lt=today)
        .exclude(settlement__status=SEP_SETTLEMENT_FINALIZED)
    )
    return {
        'separation_pending': count_if('separation.approve', pending_exits),
        # Pending exits whose last working day is within a week: urgent, or the settlement misses the pay run.
        'separation_due_soon': count_if('separation.approve', pending_exits.filter(proposed_last_working_day__lte=today + timezone.timedelta(days=7))),
        # Past the last working day with no finalized full-and-final settlement.
        'settlement_pending': count_if('separation.approve', unsettled),
        'wfh_pending': count_if('wfh.approve', WorkFromHomeRequest.objects.filter(status__in=[REQ_PENDING, REQ_L2_PENDING])),
        'face_id_pending': count_if('facial_recognition.approve', FaceRegistrationRequest.objects.filter(status=FaceRegistrationRequest.STATUS_PENDING)),
        'timesheet_pending': count_if('timesheet.approve', Timesheet.objects.filter(status=STATUS_SUBMITTED)),
        **_probation_counts(user, people),
    }


def _probation_counts(user, people):
    """For people who can confirm employees (employees.confirm, the Confirmation action's own check): employees on probation
    whose period (from the joining date) ends within 30 days or already ended, and those on probation with no period recorded
    (they can never come due, so they are counted separately). Both None for anyone else. Confirmation is never automatic."""
    from apps.accounts.models import User
    from apps.accounts.services_employment_defaults import probation_end

    if not _has_perm(user, 'employees.confirm'):
        return {'probation_due': None, 'probation_no_period': None}
    horizon = timezone.localdate() + timezone.timedelta(days=_PROBATION_DUE_WINDOW_DAYS)
    on_probation = (people if people is not None else User.objects.all()).filter(
        is_active=True, login_disabled=False, employment_status=User.EMPLOYMENT_STATUS_PROBATION,
    ).values_list('date_of_joining', 'probation_period_months')
    due = no_period = 0
    for joined, months in on_probation:
        if joined is None or months is None:
            no_period += 1
        elif probation_end(joined, months) <= horizon:
            due += 1
    return {'probation_due': due, 'probation_no_period': no_period}

def push_leave_update(approving_user_id) -> None:
    """
    Recompute action-queue counts, refresh the cache, then push the full
    data payload through the WebSocket so dashboard components update their
    state directly — no HTTP refetch needed on the client.

    Called from LeaveApprovalView.post() and execute_confirm_leave_approval()
    immediately after a leave is approved or rejected.
    """
    from apps.accounts.models import User
    from apps.attendance.models import AttendanceCorrection
    from apps.hrms.models import LeaveRequest, Expense, REQ_PENDING, REQ_L2_PENDING
    from apps.recruitment.models import Candidate

    approving_user = User.objects.filter(pk=approving_user_id).first()
    branch = _hr_dashboard_branch(approving_user)

    leave_qs      = LeaveRequest.objects.filter(status__in=[REQ_PENDING, REQ_L2_PENDING])
    expense_qs    = Expense.objects.filter(status='pending')
    onboarding_qs = User.objects.filter(onboarding_status=User.ONBOARDING_SUBMITTED, is_active=True, login_disabled=False)
    candidate_qs  = Candidate.objects.filter(
        status=Candidate.STATUS_SELECTED, details_filled=True, hr_approved=False,
    )
    correction_qs = AttendanceCorrection.objects.filter(status=AttendanceCorrection.STATUS_PENDING)
    if branch:
        # Matched like HRActionQueueView (and the headcount), so the pushed counts equal the fetched ones.
        from apps.accounts.services_headcount import in_branch
        people        = in_branch(User.objects.all(), branch)
        leave_qs      = leave_qs.filter(employee__in=people)
        expense_qs    = expense_qs.filter(employee__in=people)
        onboarding_qs = onboarding_qs.filter(pk__in=people)
        candidate_qs  = candidate_qs.filter(branch__branch_name__iexact=str(branch).strip())
        correction_qs = correction_qs.filter(employee__in=people)

    leave_approvals        = leave_qs.count()
    expense_claims         = expense_qs.count()
    onboarding_reviews     = onboarding_qs.count()
    candidate_reviews      = candidate_qs.count()
    attendance_corrections = correction_qs.count()

    action_queue = {
        'total_pending':           candidate_reviews + leave_approvals + attendance_corrections + expense_claims + onboarding_reviews,
        'candidate_reviews':       candidate_reviews,
        'leave_approvals':         leave_approvals,
        'attendance_corrections':  attendance_corrections,
        'expense_claims':          expense_claims,
        'onboarding_reviews':      onboarding_reviews,
        'separation_requests':     0,
    }
    pending_actions = leave_approvals + expense_claims + onboarding_reviews

    # Refresh the cache with the freshly computed data so the next HTTP GET
    # also returns accurate counts (for users whose WS connection is down).
    cache.set(f'dashboard:hr:action_queue:{branch or "all"}', action_queue, _TTL_ACTION_QUEUE)

    try:
        from asgiref.sync import async_to_sync
        from channels.layers import get_channel_layer

        from core.notification_groups import notification_group_name
        layer = get_channel_layer()
        if layer:
            async_to_sync(layer.group_send)(
                notification_group_name(approving_user_id),
                {
                    'type':            'leave.update',
                    'action_queue':    action_queue,
                    'pending_actions': pending_actions,
                },
            )
    except Exception:
        logger.exception('WebSocket push failed for leave_update (user %s)', approving_user_id)


# ─── HR Recruitment Funnel ────────────────────────────────────────────────────

class HRRecruitmentFunnelView(APIView):
    """Candidate pipeline counts. Needs recruitment.view as well as dashboard access (every recruitment API checks it), and is
    scoped to the viewer's branch like the rest of the HR dashboard (_hr_dashboard_branch)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _is_hr_or_admin(request.user) or not _has_perm(request.user, 'recruitment.view'):
            return error(_DENIED, http_status=403)

        branch = _hr_dashboard_branch(request.user)
        # v3: scoped by branch; the key carries it so one branch's counts are never served to another.
        cache_key = f'dashboard:hr:recruitment:funnel:v3:{branch or "all"}'
        cached = cache.get(cache_key)
        if cached is not None:
            return success('Recruitment funnel retrieved.', data=cached)

        data = _recruitment_funnel_counts(branch)
        cache.set(cache_key, data, _TTL_FUNNEL)
        return success('Recruitment funnel retrieved.', data=data)


def _recruitment_funnel_counts(branch):
    """Candidate counts per status, folded into the five pipeline stages the dashboard shows, plus the published openings.
    `branch` is a branch name, or None for company-wide."""
    from django.db.models import Count

    from apps.recruitment.models import Candidate, JobOpening

    candidates = Candidate.objects.order_by()
    if branch:
        candidates = candidates.filter(branch__branch_name__iexact=str(branch).strip())
    by_status = dict(candidates.values('status').annotate(total=Count('id')).values_list('status', 'total'))

    def total(*statuses):
        return sum(by_status.get(status, 0) for status in statuses)

    return {
        # The original fields, unchanged (other screens read them).
        'interviews_scheduled': total(Candidate.STATUS_INTERVIEW_SCHEDULED),
        'interviewed':          total(Candidate.STATUS_INTERVIEW_DONE),
        'selected':             total(Candidate.STATUS_SELECTED),
        'details_submitted':    candidates.filter(details_filled=True).count(),
        'onboarded':            total(Candidate.STATUS_CONVERTED),
        # Pipeline stages: every candidate is in exactly one; rejected candidates are counted only in applications.
        'applications':         sum(by_status.values()),
        'screening':            total(Candidate.STATUS_PENDING, Candidate.STATUS_SCREENING),
        'interview':            total(Candidate.STATUS_INTERVIEW_SCHEDULED, Candidate.STATUS_INTERVIEW_DONE),
        'offer':                total(Candidate.STATUS_SELECTED, Candidate.STATUS_OFFER_SENT),
        'hired':                total(Candidate.STATUS_CONVERTED),
        # Job openings are not linked to a branch, so a branch-scoped viewer gets None rather than the company's count.
        'open_positions':       None if branch else JobOpening.objects.filter(status=JobOpening.STATUS_PUBLISHED).count(),
    }


# ─── HR Attendance Summary ────────────────────────────────────────────────────

class HRAttendanceSummaryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _is_hr_or_admin(request.user):
            return error(_DENIED, http_status=403)

        today = timezone.localdate()
        branch = _hr_dashboard_branch(request.user)
        cache_key = f'dashboard:hr:attendance_summary:{today.isoformat()}:{branch or "all"}'
        cached = cache.get(cache_key)
        if cached is not None:
            return success('Attendance summary retrieved.', data=cached)

        from apps.attendance.models import AttendanceRecord
        from apps.attendance.services_hr import CAME_IN

        records = AttendanceRecord.objects.filter(date=today)
        if branch:
            # Matched like the headcount (services_headcount._in_branch): branch name in any case, or the linked branch.
            from apps.accounts.models import User
            from apps.accounts.services_headcount import _in_branch

            records = records.filter(employee__in=_in_branch(User.objects.all(), branch))
        counts = dict(
            records
            .values('status')
            .annotate(n=Count('id'))
            .values_list('status', 'n')
        )

        data = {
            # Present = everyone who came in, late people included; Late = arrived after the grace time (a late login that still worked
            # the full day is stored as Present, so it is counted from is_late). Late people therefore show in both numbers.
            'present':    counts.get(AttendanceRecord.STATUS_PRESENT, 0) +
                          counts.get(AttendanceRecord.STATUS_LATE, 0) +
                          counts.get(AttendanceRecord.STATUS_HALF_DAY, 0) +
                          counts.get(AttendanceRecord.STATUS_INCOMPLETE, 0),
            'absent':     counts.get(AttendanceRecord.STATUS_ABSENT, 0),
            'late':       records.filter(status__in=CAME_IN).filter(
                              Q(status=AttendanceRecord.STATUS_LATE) | Q(is_late=True)).count(),
            'leave':      counts.get(AttendanceRecord.STATUS_ON_LEAVE, 0),
            'weekly_off': counts.get(AttendanceRecord.STATUS_WEEKLY_OFF, 0),
            'holiday':    counts.get(AttendanceRecord.STATUS_HOLIDAY, 0),
        }
        cache.set(cache_key, data, _TTL_ATTENDANCE)
        return success('Attendance summary retrieved.', data=data)


class HRDashboardOverviewView(APIView):
    """Backs the redesigned HR/admin dashboard's KPI row + 'Dashboard
    overview' status panel — one call, every number computed from real
    data (no fabricated demo figures):
    - total_headcount / new_this_month: active employees, and how many of
      them joined this calendar month.
    - present_today / attendance_pct: today's AttendanceRecord rows (same
      counting convention as HRAttendanceSummaryView above).
    - payroll_ready / payroll_total / payroll_blocked: the single shared
      definition in apps.payroll.services_payroll_readiness (an active,
      effective salary record, a resolvable salary structure, and complete
      bank details) — the same one Salary Setup and the Payroll dashboard use.
    - onboarding_in_progress / joining_this_week: onboarding_status not yet
      'complete', and active employees whose date_of_joining falls in the
      next 7 days.
    - attendance_exceptions_today: late arrivals + still-incomplete punches
      today (the same two "needs a human to look at this" statuses
      HRAttendanceSummaryView already surfaces separately).
    - open_requests: pending leave + expense + attendance-correction
      approvals — the same figure HRKPIView.pending_actions already
      computes for the console banner, recomputed here to avoid a second
      round trip.
    - compliance_pct: % of active employees who have uploaded every
      currently-required document type (DocumentTypeConfig.required=True) —
      a real completeness measure, not a placeholder number.
    - weekly_attendance: present-count per day for the last 7 calendar days
      (real AttendanceRecord counts) — backs the small trend chart on the
      Quick Actions panel; never randomly generated.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _is_hr_or_admin(request.user):
            return error(_DENIED, http_status=403)

        from apps.accounts.models import DocumentTypeConfig, EmployeeDocument, User
        from apps.attendance.models import AttendanceRecord
        from apps.hrms.models import Expense, LeaveRequest, REQ_L2_PENDING, REQ_PENDING

        today = timezone.localdate()
        branch = _hr_dashboard_branch(request.user)

        employees = current_workforce()
        if branch:
            employees = employees.filter(branch=branch)
        total_headcount = employees.count()
        new_this_month = employees.filter(
            date_of_joining__year=today.year, date_of_joining__month=today.month,
        ).count()

        attendance_qs = AttendanceRecord.objects.filter(date=today)
        if branch:
            attendance_qs = attendance_qs.filter(employee__branch=branch)
        att_counts = dict(attendance_qs.values('status').annotate(n=Count('id')).values_list('status', 'n'))
        present_today = att_counts.get(AttendanceRecord.STATUS_PRESENT, 0) + att_counts.get(AttendanceRecord.STATUS_INCOMPLETE, 0)
        expected_today = employees.filter(time_tracked_q(today)).count()   # people excluded from Time Management are never "missing"
        attendance_pct = round((present_today / expected_today) * 100) if expected_today else 0
        attendance_exceptions_today = att_counts.get(AttendanceRecord.STATUS_LATE, 0) + att_counts.get(AttendanceRecord.STATUS_INCOMPLETE, 0)

        # The one shared "payroll ready" definition, also used by Salary Setup and the Payroll dashboard.
        from apps.payroll.services_payroll_readiness import payroll_readiness

        payroll_ready = len(payroll_readiness(employees).ready_ids)
        payroll_blocked = total_headcount - payroll_ready

        onboarding_in_progress = employees.exclude(onboarding_status=User.ONBOARDING_COMPLETE).count()
        joining_this_week = employees.filter(
            date_of_joining__gte=today, date_of_joining__lte=today + timezone.timedelta(days=7),
        ).count()

        leave_qs   = LeaveRequest.objects.filter(status__in=[REQ_PENDING, REQ_L2_PENDING])
        expense_qs = Expense.objects.filter(status='pending')
        onboarding_submitted_qs = employees.filter(onboarding_status=User.ONBOARDING_SUBMITTED)
        if branch:
            leave_qs   = leave_qs.filter(employee__branch=branch)
            expense_qs = expense_qs.filter(employee__branch=branch)
        open_requests = leave_qs.count() + expense_qs.count() + onboarding_submitted_qs.count()

        required_doc_types = list(
            DocumentTypeConfig.objects.filter(required=True, visible=True).values_list('type_key', flat=True)
        )
        if required_doc_types and total_headcount:
            uploaded_by_employee: dict = {}
            doc_rows = (
                EmployeeDocument.objects
                .filter(user__in=employees, document_type__in=required_doc_types)
                .values_list('user_id', 'document_type')
            )
            for emp_id, doc_type in doc_rows:
                uploaded_by_employee.setdefault(emp_id, set()).add(doc_type)
            required_set = set(required_doc_types)
            compliant = sum(1 for types in uploaded_by_employee.values() if required_set.issubset(types))
            compliance_pct = round((compliant / total_headcount) * 100)
        else:
            compliance_pct = 100

        weekly_attendance = []
        for offset in range(6, -1, -1):
            day = today - timezone.timedelta(days=offset)
            day_qs = AttendanceRecord.objects.filter(date=day, status__in=[
                AttendanceRecord.STATUS_PRESENT, AttendanceRecord.STATUS_INCOMPLETE,
            ])
            if branch:
                day_qs = day_qs.filter(employee__branch=branch)
            weekly_attendance.append({'label': day.strftime('%a')[0], 'count': day_qs.count()})

        return success('HR dashboard overview retrieved.', data={
            'total_headcount':   total_headcount,
            'new_this_month':    new_this_month,
            'present_today':     present_today,
            'attendance_pct':    attendance_pct,
            'payroll_ready':     payroll_ready,
            'payroll_total':     total_headcount,
            'payroll_blocked':   payroll_blocked,
            'onboarding_in_progress':      onboarding_in_progress,
            'joining_this_week':          joining_this_week,
            'attendance_exceptions_today': attendance_exceptions_today,
            'open_requests':     open_requests,
            'compliance_pct':    compliance_pct,
            'weekly_attendance': weekly_attendance,
        })


class HRLifecycleActionRegisterView(APIView):
    """Real, row-level 'pending lifecycle actions' register for the
    dashboard — pulls from the two genuinely approval-gated employee
    lifecycle workflows that already exist (Separation requests and
    onboarding submissions awaiting HR approval). Deliberately does NOT
    invent pending rows for Promotion or Confirmation — neither of those
    is an approval-gated workflow in this app (both apply immediately when
    an authorized user acts, per PromotionRecord's own immutable-log
    design and EmployeeConfirmView), so there is no real "pending" state
    for them to show here.

    Each row links back to the real page that actually handles it
    (Separation detail / Onboarding approval) rather than offering an
    inline decision here — the full approval UI (comments, stage history,
    clearances) already lives there and isn't worth duplicating."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _is_hr_or_admin(request.user):
            return error(_DENIED, http_status=403)

        from apps.accounts.models import User
        from apps.hrms.models import SEP_PENDING, SEP_STAGE2_PENDING, SeparationRequest

        branch = _hr_dashboard_branch(request.user)

        # Filter BEFORE slicing: Django refuses .filter() on a sliced queryset,
        # which used to 500 this endpoint for every branch-scoped HR/Payroll user.
        sep_qs = (
            SeparationRequest.objects
            .filter(status__in=[SEP_PENDING, SEP_STAGE2_PENDING])
            .select_related('employee')
        )
        if branch:
            sep_qs = sep_qs.filter(employee__branch=branch)
        sep_qs = sep_qs.order_by('-created_at')[:10]

        onboarding_qs = User.objects.filter(onboarding_status=User.ONBOARDING_SUBMITTED, is_active=True, login_disabled=False)
        if branch:
            onboarding_qs = onboarding_qs.filter(branch=branch)
        onboarding_qs = onboarding_qs.order_by('-updated_at')[:10]

        # Promotion / Org assignment / Pay change / Confirmation raised by a
        # Reporting Manager and still waiting on an approver.
        from apps.accounts.models_personnel_action import PersonnelActionRequest
        action_qs = PersonnelActionRequest.objects.filter(status=PersonnelActionRequest.STATUS_PENDING).select_related('employee')
        if branch:
            action_qs = action_qs.filter(employee__branch=branch)
        action_qs = action_qs.order_by('-created_at')[:10]

        rows = []
        for sep in sep_qs:
            rows.append({
                'case_ref':     f'SEP-{sep.request_number:05d}' if sep.request_number else f'SEP-{str(sep.id)[:8]}',
                'employee_name': sep.employee.full_name,
                'action':       f'Separation ({sep.get_separation_type_display()})',
                'effective':    str(sep.proposed_last_working_day),
                'owner':        'HR Operations',
                'state':        'In Progress' if sep.status == SEP_STAGE2_PENDING else 'Pending',
                'link':         f'/dashboard/separation',
            })
        for user in onboarding_qs:
            rows.append({
                'case_ref':      f'ONB-{user.employee_id}',
                'employee_name': user.full_name,
                'action':        'Onboarding completion',
                'effective':     str(user.date_of_joining) if user.date_of_joining else '',
                'owner':         'Reporting Manager' if user.reporting_manager_id or user.dotted_line_manager_id else 'HR Operations',
                'state':         'Pending',
                'link':          f'/dashboard/employees/{user.employee_id}/onboarding',
            })

        for action in action_qs:
            step = action.steps[action.current_step] if action.current_step < len(action.steps) else None
            rows.append({
                'case_ref':      f'ACT-{str(action.id)[:5].upper()}',
                'employee_name': action.employee.full_name,
                'action':        action.get_action_type_display(),
                'effective':     action.effective_from.isoformat(),
                'owner':         step['label'] if step else 'HR Operations',
                'state':         'Pending',
                'link':          '/dashboard/approvals',
            })

        rows.sort(key=lambda r: r['effective'] or '9999-99-99')
        return success('Lifecycle action register retrieved.', data=rows[:10])


# ─── Shared Announcement (all authenticated users) ───────────────────────────

class SharedAnnouncementView(APIView):
    """The dashboard announcement card: the first announcement THIS person may see (pinned first, then newest), plus how many
    other visible ones there are. It applies the same audience rule as the Announcements page. It used to return the newest row
    of the whole table, whoever it was for: another branch's post could be shown, and the post made for the viewer hidden behind it."""
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def get(self, request):
        from apps.announcements.services_announcements_visibility import visible_announcements

        from apps.announcements.models import AnnouncementAttachment
        from apps.announcements.serializers import AnnouncementAttachmentSerializer

        visible = visible_announcements(request.user).order_by('-is_pinned', '-published_at', '-created_at', '-id')
        ann = visible.select_related('posted_by').first()
        if ann is None:
            return success('No announcements found.', data=None)
        attachments = list(ann.attachments.all())
        first_image = next((a for a in attachments if a.attachment_type == AnnouncementAttachment.TYPE_IMAGE), None)

        return success('Latest announcement retrieved.', data={
            'id':         ann.id,
            'title':      ann.title,
            'body':       ann.body,
            'category':   ann.category,
            'visibility': ann.visibility,
            'is_pinned':  ann.is_pinned,
            'posted_by':  ann.posted_by.full_name if ann.posted_by else None,
            'created_at': ann.created_at.isoformat(),
            # Lets the card say "N more" so a pinned post cannot silently hide newer ones.
            'more_count': visible.exclude(pk=ann.pk).count(),
            # A picture for the card (a short-lived signed address) and how many attachments/links the announcement has.
            'image_url':        AnnouncementAttachmentSerializer(first_image).data['url'] if first_image else '',
            'attachment_count': len(attachments) + len(ann.links or []),
        })


# ─── Employee KPIs ────────────────────────────────────────────────────────────

class EmployeeKPIView(APIView):
    permission_classes = [IsAuthenticated, HasCompletedOnboarding]

    def get(self, request):
        from apps.accounts.models import EmployeeProfile, EmployeeDocument
        from apps.attendance.models import AttendanceCorrection
        from apps.attendance.services_attendance import AttendanceDashboardService
        from apps.hrms.models import Expense

        employee = request.user
        today    = timezone.localdate()

        # Monthly summary — cached per employee (5 min)
        cache_key = f'dashboard:employee:kpis:{employee.id}'
        summary   = cache.get(cache_key)
        if summary is None:
            summary = AttendanceDashboardService.get_monthly_summary(employee, today.year, today.month)
            cache.set(cache_key, summary, 5 * 60)

        # Real-time counts — never cached
        pending_corrections    = AttendanceCorrection.objects.filter(
            employee=employee, status=AttendanceCorrection.STATUS_PENDING
        ).count()
        pending_expense_claims = Expense.objects.filter(employee=employee, status='pending').count()

        # Profile completeness
        profile = EmployeeProfile.objects.filter(user=employee).first()
        if profile is None or not all([
            profile.date_of_birth, profile.gender, profile.current_address,
            profile.account_number, profile.ifsc_code,
            profile.emergency_name, profile.emergency_phone,
        ]):
            profile_incomplete = 1
        else:
            profile_incomplete = 0

        # Missing required documents
        required_docs = {'pan_card', 'aadhaar_card'}
        uploaded_docs = set(
            EmployeeDocument.objects.filter(user=employee).values_list('document_type', flat=True)
        )
        pending_documents    = len(required_docs - uploaded_docs)
        pending_action_items = profile_incomplete + pending_corrections

        # Today's attendance
        today_attendance, is_clocked_in = _todays_attendance(employee, today)

        return success('Employee dashboard KPIs fetched successfully.', data={
            'days_present':           summary.get('days_present', 0),
            'working_days':           summary.get('working_days', 0),
            'absent_days':            summary.get('days_absent', 0),
            'pending_action_items':   pending_action_items,
            'pending_expense_claims': pending_expense_claims,
            'pending_documents':      pending_documents,
            'clocked_in':             is_clocked_in,
            'today_attendance':       today_attendance,
        })


# ─── Employee Leave Balances ──────────────────────────────────────────────────

class EmployeeLeaveBalanceView(APIView):
    permission_classes = [IsAuthenticated, HasCompletedOnboarding]

    def get(self, request):
        from apps.hrms.models import LeaveBalance, LeaveRequest, REQ_APPROVED

        employee = request.user
        try:
            year = int(request.query_params.get('year', timezone.localdate().year))
        except (ValueError, TypeError):
            year = timezone.localdate().year

        cache_key = f'dashboard:employee:leave_balance:{employee.id}:{year}'
        cached    = cache.get(cache_key)
        if cached is not None:
            return success('Leave balances retrieved.', data=cached)

        balances  = LeaveBalance.objects.none() if is_time_excluded(employee) else LeaveBalance.objects.filter(employee=employee, year=year).order_by('leave_type')
        lop_total = (
            LeaveRequest.objects
            .filter(employee=employee, status=REQ_APPROVED, start_date__year=year, lop_days__gt=0)
            .aggregate(total=Sum('lop_days'))['total'] or 0
        )

        result = {
            'year': year,
            'balances': [
                {
                    'leave_type':      b.leave_type,
                    'total_days':      float(b.total_days),
                    'used_days':       float(b.used_days),
                    'remaining':       float(b.available_days),
                    'carried_forward': float(b.carried_forward),
                }
                for b in balances
            ],
            'lop_days': float(lop_total),
        }
        cache.set(cache_key, result, 10 * 60)
        return success('Leave balances retrieved.', data=result)


# ─── Employee Attendance Summary ──────────────────────────────────────────────

class EmployeeAttendanceSummaryView(APIView):
    permission_classes = [IsAuthenticated, HasCompletedOnboarding]

    def get(self, request):
        from apps.attendance.services_attendance import AttendanceDashboardService

        today    = timezone.localdate()
        employee = request.user
        try:
            year  = int(request.query_params.get('year',  today.year))
            month = int(request.query_params.get('month', today.month))
        except (ValueError, TypeError):
            year, month = today.year, today.month

        stats   = AttendanceDashboardService.get_stats(employee, year, month)
        summary = AttendanceDashboardService.get_monthly_summary(employee, year, month)

        return success('Attendance summary retrieved.', data={
            'year':                  year,
            'month':                 month,
            'present_days':          stats.get('days_present', 0),
            'absent_days':           summary.get('days_absent', 0),
            'late_marks':            stats.get('late_arrivals', 0),
            'lop_pending':           stats.get('lop_pending', 0),
            'half_days':             summary.get('half_days', 0),
            'leave_days':            summary.get('leave_days', 0),
            'working_days':          summary.get('working_days', 0),
            'avg_hours_per_day':     stats.get('avg_hours_per_day', 0),
            'attendance_percentage': stats.get('attendance_percentage', 0),
            'ot_hours':              summary.get('ot_hours', '0h'),
        })


# ─── Employee Attendance Status (today) ──────────────────────────────────────

class EmployeeAttendanceStatusView(APIView):
    permission_classes = [IsAuthenticated, HasCompletedOnboarding]

    def get(self, request):
        today    = timezone.localdate()
        employee = request.user
        today_attendance, is_clocked_in = _todays_attendance(employee, today)

        if today_attendance:
            clock_in_time   = today_attendance['first_punch_in'][:5] if today_attendance['first_punch_in'] else None
            clock_out_time  = today_attendance['last_punch_out'][:5] if today_attendance['last_punch_out'] else None
            working_minutes = today_attendance['total_working_minutes'] or 0
        else:
            clock_in_time, clock_out_time, working_minutes = None, None, 0

        hours, minutes = divmod(working_minutes, 60)

        return success('Attendance status retrieved.', data={
            'clocked_in':     is_clocked_in,
            'clock_in_time':  clock_in_time,
            'clock_out_time': clock_out_time,
            'working_hours':  f'{hours:02d}:{minutes:02d}',
            'can_clock_in':   not is_clocked_in,
            'can_clock_out':  is_clocked_in,
        })
