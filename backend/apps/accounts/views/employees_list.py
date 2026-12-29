
from __future__ import annotations

from core.employee_order import employee_id_order
from apps.accounts.services_access_guards import assignment_refusal

from core.access import can_manage_team
import csv
import io
import logging
from core.names import clean_full_name
import os
import re
import secrets
import string
from collections import defaultdict
from datetime import date, datetime, timedelta

import requests as http_req

PHONE_RE = re.compile(r'^(?:\+?91)?\d{10}$')
_PHONE_FORMAT_CHARS_RE = re.compile(r'[\s\-()./]')
NAME_RE = re.compile(r"^[A-Za-z0-9]+(?:[ '\-][A-Za-z0-9]+)*$")
EMAIL_RE = re.compile(
    r'^[A-Za-z0-9][A-Za-z0-9._%+-]*@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?'
    r'(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+$'
)


def _is_valid_phone(raw: str) -> bool:
    """True if raw is a 10-digit number, with formatting (spaces/-/()/. /) and
    an optional +91/91 prefix stripped out first."""
    return bool(PHONE_RE.match(_PHONE_FORMAT_CHARS_RE.sub('', raw)))

from django.conf import settings
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.http import HttpResponse, StreamingHttpResponse
from django.db.models.deletion import ProtectedError
from django.db.models import Count, Exists, F, Max, OuterRef, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from core.file_validation import validate_file_content as _validate_file_content
from core.pagination import paginate, paginated_data
from core.permissions import HasSettingsPermission, has_perm as _has_perm
from core.responses import error, first_error, get_client_ip, success
from core.template_context import (
    candidate_context as _candidate_template_context,
    expense_context as _expense_template_context,
    leave_request_context as _leave_request_template_context,
    universal_context as _universal_template_context,
)
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.authentication import JWTAuthentication   


from apps.accounts.models import (
    ApprovalWorkflowRule,
    AuditLog,
    Company,
    CompanyDirector,
    CompanyGSTRegistration,
    Document,
    EmailTemplate,
    EmailTemplateAttachment,
    EmailTemplateCategory,
    EmployeeApprovalOverride,
    EmployeeCodeSeries,
    EmployeeIdSeriesExhausted,
    EmployeeCodeSettings,
    HireAction,
    JobTemplate,
    OnboardingFieldConfig,
    OnboardingSection,
    OrgUnit,
    OTPVerification,
    PasswordResetToken,
    Permission,
    Placement,
    Position,
    PromotionRecord,
    SMTPSettings,
    User,
)
from apps.accounts.serializers import (
    ApprovalWorkflowRuleUpdateSerializer,
    AuditLogSerializer,
    ChangePasswordSerializer,
    CompanyDirectorSerializer,
    CompanyGSTRegistrationSerializer,
    CompanySerializer,
    DocumentSerializer,
    EmailTemplateAttachmentSerializer,
    EmailTemplateCategorySerializer,
    EmailTemplatePreviewSerializer,
    EmailTemplateSerializer,
    EmployeeBulkImportRowSerializer,
    EmployeeCodeSettingsSerializer,
    ForgotPasswordSerializer,
    JobTemplateSerializer,
    LoginSerializer,
    OrgUnitSerializer,
    PermissionSerializer,
    PlacementSerializer,
    PositionSerializer,
    ResetPasswordSerializer,
    SMTPSettingsSerializer,
    SMTPTestSerializer,
    VerifyOTPSerializer,
)
from apps.accounts.employment_types import (
    employment_type_filter_q, invalid_employment_type_filter_message, invalid_employment_type_message, normalize_employment_type,
)
from apps.accounts.services_directory_privacy import without_restricted_data
from apps.accounts.services_headcount import get_headcount
from apps.accounts.services_onboarding import fully_onboarded_q, onboarding_q
from apps.accounts.services_placement import assign_position, sync_from_position
from apps.accounts.throttles import ForgotPasswordRateThrottle, LoginRateThrottle, OTPVerifyRateThrottle, ResetPasswordRateThrottle
from apps.accounts.tokens import FreshClaimsTokenRefreshSerializer, RoleBasedRefreshToken
from apps.accounts.utils import send_activation_invite, send_otp_email, send_template_email, send_test_email

logger = logging.getLogger(__name__)

from apps.accounts.views.shared import *  # noqa: F401,F403

# ─── Employee List / Create ───────────────────────────────────────────────────

LIST_MAX_PAGE_SIZE = 50
EXPORT_MAX_PAGE_SIZE = 1000


def _with_edit_draft_flag(viewer, rows: list[dict]) -> list[dict]:
    """Mark rows the viewer has a pending Edit Record draft for. Drafts are private, so this never reflects anyone else's."""
    from apps.accounts.models import EmployeeEditDraft
    draft_codes = set(EmployeeEditDraft.objects.filter(
        created_by=viewer, employee__employee_id__in=[row['id'] for row in rows if row.get('id')],
    ).values_list('employee__employee_id', flat=True))
    for row in rows:
        row['has_edit_draft'] = row.get('id') in draft_codes
    return rows



def _apply_lifecycle_filters(request, qs):
    """Narrow `qs` by ?employment_stage=, ?account_status=, ?account_access= and ?onboarding_stage=. Returns the queryset, or an
    error string. Applied before paging, alongside search, department, location, employee type and status."""
    from apps.accounts import services_account_access as access
    from apps.accounts import services_lifecycle_status as lifecycle

    stage = request.query_params.get('employment_stage', '').strip()
    account = request.query_params.get('account_status', '').strip()
    onboarding = request.query_params.get('onboarding_stage', '').strip()
    sign_in = request.query_params.get('account_access', '').strip()
    if sign_in:
        if sign_in not in access.ACCESS_VALUES:
            return 'account_access must be one of: ' + ', '.join(access.ACCESS_VALUES) + '.'
        qs = qs.filter(access.account_access_q(sign_in))
    if stage:
        if stage not in lifecycle.STAGES:
            return 'employment_stage must be one of: ' + ', '.join(lifecycle.STAGES) + '.'
        qs = qs.filter(lifecycle.stage_q(stage))
    if account:
        if account not in lifecycle.ACCOUNT_STATUSES:
            return 'account_status must be one of: ' + ', '.join(lifecycle.ACCOUNT_STATUSES) + '.'
        qs = qs.filter(lifecycle.account_status_q(account))
    if onboarding:
        # One stage, or several separated by commas (submitted or completed = awaiting_review,completed).
        stages = [name.strip() for name in onboarding.split(',')]
        if any(name not in lifecycle.ONBOARDING_STAGES for name in stages):
            return 'onboarding_stage must be one of: ' + ', '.join(lifecycle.ONBOARDING_STAGES) + '.'
        any_stage = Q(pk__in=[])
        for name in stages:
            any_stage |= lifecycle.onboarding_stage_q(name)
        qs = qs.filter(any_stage)
    return qs


def _apply_employee_type_filter(request, qs):
    """Narrow `qs` by ?employee_type= (employment_types.employment_type_filter_q), for the directory table and its KPI cards
    alike. Returns the queryset, or an error string for a value that is not an employment type."""
    value = request.query_params.get('employee_type', '').strip()
    if not value:
        return qs
    type_q = employment_type_filter_q(value)
    return invalid_employment_type_filter_message() if type_q is None else qs.filter(type_q)


def _directory_prefetches() -> list:
    """Every placement still in force or starting later (with seat and org unit) and the active notice-period separation of
    every listed employee. An empty list therefore means 'no seat', so no per-employee fallback query is ever needed."""
    from django.db.models import Prefetch, Q

    from apps.hrms.models import SEP_APPROVED, SeparationRequest

    today = timezone.localdate()
    return [
        Prefetch(
            'placements',
            queryset=Placement.objects.filter(
                Q(effective_to__isnull=True) | Q(effective_to__gte=timezone.localdate()),
            ).order_by('pk').select_related('position', 'position__org_unit', 'position__org_unit__parent'),
            to_attr='directory_placements',
        ),
        Prefetch(
            'separation_requests',
            queryset=SeparationRequest.objects.filter(
                status=SEP_APPROVED, proposed_last_working_day__gte=timezone.localdate(),
            ).order_by('proposed_last_working_day'),
            to_attr='directory_active_separations',
        ),
        # Every approved separation: whether one ends the employment depends on the person's current joining date (an older
        # separation from before a rehire does not), so the Employment Stage rule is applied per person in Python.
        Prefetch(
            'separation_requests',
            queryset=SeparationRequest.objects.filter(status=SEP_APPROVED),
            to_attr='directory_approved_separations',
        ),
    ]


def _in_directory_scope(user, qs, *, ignore_team: bool = False):
    """The employees `user` may see: everyone with settings.edit, a manager's own reports, otherwise their own branch.
    Somebody with none of the three sees nobody (they used to see every employee of the company)."""
    if _has_perm(user, 'settings.edit'):
        return qs
    if can_manage_team(user) and not ignore_team:
        return qs.filter(reporting_manager=user)
    return qs.filter(branch=user.branch) if user.branch else qs.none()


def directory_queryset(request):
    """The employees `request.user` sees in the Employee Directory, narrowed by the request's query parameters, with everything
    _employee_dict() reads per row already prefetched. Returns the queryset, or an error string for a bad filter. Shared by the
    directory list and its Excel export (views_employee_export), so both always describe the same people."""
    qs = (
        User.objects
        # One batched query per relation for the whole page: _employee_dict() reads these per row, and each lookup
        # used to be its own query (~6 per employee), which made the page take tens of seconds on a remote database.
        .select_related('profile', 'reporting_manager', 'hr', 'reporting_approver', 'dotted_line_manager')
        .prefetch_related('employee_documents')
        .prefetch_related('custom_field_files')
        .prefetch_related(*_directory_prefetches())
        .filter(is_active__in=[True, False])
        .exclude(employee_id='')   # portal candidates have no employee_id until onboarding is approved
        .order_by(*employee_id_order())
    )

    # Managers (role.can_manage_team) only see their own direct reports — not
    # every employee in the branch — matching the scoping already applied to
    # Attendance, Expenses, and the Leave approval queues for the same role.
    # Everyone else without settings.edit is scoped to their own branch, and
    # cannot be overridden by query params.
    #
    # settings.edit (full admin) is checked FIRST and unconditionally
    # bypasses both narrowings below — a full admin who ALSO happens to
    # hold a can_manage_team position (e.g. an org-unit Chief) must still
    # see every employee, not just their own direct reports. Without this,
    # such an admin's own directory showed 0 employees whenever they had
    # no direct reports of their own (confirmed live).
    #
    # Exception: picking a KT handover assignee for the viewer's OWN
    # separation request. A manager/HR can't assign their own handover to
    # their own report (see SeparationHandoverTaskListCreateView.post), so
    # locking this search to "your own team" would leave them with zero
    # valid candidates. own_separation_request must name a request where
    # they ARE the separating employee — can't be used to see someone
    # else's team.
    from apps.hrms.models import SEP_REJECTED, SeparationRequest

    own_sep_request_id = request.query_params.get('own_separation_request', '').strip()
    widen_for_own_separation = bool(own_sep_request_id) and SeparationRequest.objects.filter(
        id=own_sep_request_id, employee=request.user,
    ).exclude(status=SEP_REJECTED).exists()

    qs = _in_directory_scope(request.user, qs, ignore_team=widen_for_own_separation)
    if widen_for_own_separation:
        qs = qs.exclude(reporting_manager=request.user)

    search       = request.query_params.get('search', '').strip()
    dept         = request.query_params.get('department', '').strip()
    branch_param = request.query_params.get('branch', '').strip()
    status_param = request.query_params.get('status', '').strip()
    if search:
        qs = qs.filter(
            Q(full_name__icontains=search) |
            Q(email__icontains=search)     |
            Q(employee_id__icontains=search) |
            Q(legacy_employee_code__icontains=search)
        )
    if dept:
        # Matches by the real OrgUnit an employee currently holds via
        # Placement (what the dropdown is actually built from — see
        # EmployeeStatsView.department_names), OR the legacy `department`
        # string for anyone with no Position/Placement at all.
        qs = qs.filter(
            Q(department=dept) |
            Q(placements__effective_to__isnull=True, placements__position__org_unit__name=dept)
        ).distinct()
    if branch_param:
        qs = qs.filter(_branch_filter_q(branch_param))
    if status_param:
        # Mirrors the same "Notice Period" definition used everywhere
        # else (EmployeeStatsView, _employee_dict) — an approved,
        # not-yet-completed separation. Filtering active/probation
        # excludes anyone on notice period, matching the table row's own
        # display precedence (a notice-period row shows that pill
        # instead of Active/Probation, so the filters stay mutually
        # exclusive with what's actually shown).
        from apps.hrms.models import SEP_APPROVED
        today = timezone.localdate()
        notice_period_q = Q(
            separation_requests__status=SEP_APPROVED,
            separation_requests__proposed_last_working_day__gte=today,
        )
        if status_param == 'inactive':
            qs = qs.filter(is_active=False)
        elif status_param == 'active':
            # Hired and onboarded means Active; probation is a separate
            # employment label (the 'probation' filter below is a
            # subset). Two independent activation signals exist
            # (activation_pending vs. account_activated_at — see
            # models.User) that are kept in sync going forward by the
            # auth flows, so Active requires both to agree.
            qs = qs.filter(
                is_active=True,
            ).filter(fully_onboarded_q()).filter(User.onboarded_q()).exclude(notice_period_q)
        elif status_param == 'onboarding':
            # Same bucket as the Onboarding KPI: not complete by either signal and not already on notice.
            qs = qs.filter(is_active=True).filter(onboarding_q() | ~User.onboarded_q()).exclude(notice_period_q)
        elif status_param == 'probation':
            qs = qs.filter(
                is_active=True, employment_status=User.EMPLOYMENT_STATUS_PROBATION,
            ).filter(fully_onboarded_q()).filter(User.onboarded_q()).exclude(notice_period_q)
        elif status_param == 'notice_period':
            qs = qs.filter(is_active=True).filter(notice_period_q).distinct()
        else:
            return 'status must be one of: active, onboarding, probation, notice_period, inactive.'

    # Employment type (Permanent, Contract...): separate from the status above and from probation (employment_status).
    type_filtered = _apply_employee_type_filter(request, qs)
    if isinstance(type_filtered, str):
        return type_filtered
    qs = type_filtered

    # Lifecycle filters (additive; the `status` filter above keeps its meaning). See services_lifecycle_status.
    lifecycle_error = _apply_lifecycle_filters(request, qs)
    if isinstance(lifecycle_error, str):
        return lifecycle_error
    qs = lifecycle_error

    # Used to check "does anyone currently report to this person, or have
    # them as HR" before a caller re-roles/re-branches them elsewhere —
    # only the count matters, so callers pass page_size=1.
    if reporting_manager_id := request.query_params.get('reporting_manager_id', '').strip():
        qs = qs.filter(reporting_manager_id=reporting_manager_id, is_active=True)
    if hr_id := request.query_params.get('hr_id', '').strip():
        qs = qs.filter(hr_id=hr_id, is_active=True)
    return qs


class EmployeeListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    _DENIED = 'You do not have permission to perform this action.'

    def get(self, request):
        if not _has_perm(request.user, 'employees.view'):
            return error(self._DENIED, http_status=status.HTTP_403_FORBIDDEN)

        qs = directory_queryset(request)
        if isinstance(qs, str):
            return error(qs)

        # The directory's Export button pulls the whole (already scoped and
        # filtered) list in one request, so a viewer holding employees.export
        # may ask for a large page; everyone else stays capped at 50. Export is
        # client-side CSV from this endpoint, so this cap is the server-side
        # enforcement of the export permission.
        max_page_size = EXPORT_MAX_PAGE_SIZE if _has_perm(request.user, 'employees.export') else LIST_MAX_PAGE_SIZE
        try:
            page_num  = max(1, int(request.query_params.get('page', 1)))
            page_size = min(max_page_size, max(1, int(request.query_params.get('page_size', 20))))
        except (ValueError, TypeError):
            page_num, page_size = 1, 20

        paginator = Paginator(qs, page_size)
        page_obj  = paginator.get_page(page_num)
        page_cache: dict = {}  # shared by every row of this page: org-unit parents and each unit's chief are looked up once
        if page_size > LIST_MAX_PAGE_SIZE:
            _audit_export(request, page_obj, paginator.count)

        rows = without_restricted_data(request.user, [_employee_dict(u, page_cache=page_cache) for u in page_obj.object_list])
        return success('Employees retrieved.', data={
            'count':       paginator.count,
            'page':        page_obj.number,
            'page_size':   page_size,
            'total_pages': paginator.num_pages,
            'results':     _with_edit_draft_flag(request.user, rows),
        })

    def post(self, request):
        if not _has_perm(request.user, 'employees.create'):
            return error(self._DENIED, http_status=status.HTTP_403_FORBIDDEN)

        first_name      = (request.data.get('first_name')      or '').strip()
        last_name       = (request.data.get('last_name')       or '').strip()
        email           = (request.data.get('email')           or '').strip().lower()
        branch          = (request.data.get('branch')          or '').strip()
        date_of_joining = (request.data.get('date_of_joining') or '').strip()
        phone           = (request.data.get('phone')           or '').strip()
        employee_type_raw = (request.data.get('employee_type') or '').strip()
        employee_type   = normalize_employment_type(employee_type_raw) if employee_type_raw else 'Permanent'
        hr_id                 = (request.data.get('hr_id')                 or '').strip()
        reporting_manager_id  = (request.data.get('reporting_manager_id')  or '').strip()
        # Everyone is hired onto a Position: department and designation are always derived from it (via
        # assign_position()'s sync), and so is their access. A branch administrator is simply someone placed
        # in a position that carries branch-wide access.
        position_id     = (request.data.get('position')        or '').strip()
        designation     = ''

        errs = {}
        if not first_name:      errs['first_name']      = 'First name is required.'
        if not last_name:       errs['last_name']       = 'Last name is required.'
        if not email:           errs['email']           = 'Email is required.'
        if employee_type is None: errs['employee_type'] = invalid_employment_type_message()
        if not position_id:
            errs['position'] = 'Position is required.'
        if not branch:          errs['branch']          = 'Company Code is required.'
        if not date_of_joining: errs['date_of_joining'] = 'Date of joining is required.'

        # Length guards
        if first_name  and len(first_name)  > 150: errs['first_name']  = 'First name must be 150 characters or fewer.'
        if last_name   and len(last_name)   > 150: errs['last_name']   = 'Last name must be 150 characters or fewer.'
        if email       and len(email)       > 254: errs['email']       = 'Email must be 254 characters or fewer.'
        if phone       and len(phone)       > 20:  errs['phone']       = 'Phone must be 20 characters or fewer.'
        if branch      and len(branch)      > 100: errs['branch']      = 'Branch must be 100 characters or fewer.'
        if designation and len(designation) > 100: errs['designation'] = 'Designation must be 100 characters or fewer.'

        # Branch must match an active branch in the master Branch list. A free-text
        # value that doesn't match exactly (e.g. "Hyderabad HQ" vs the real
        # "Hyderabad") silently breaks HR/manager auto-assignment below, which
        # matches on this exact string — so it's rejected here instead of saved.
        branch_obj = None
        if branch and 'branch' not in errs:
            from apps.branch.models import Branch
            branch_obj = Branch.objects.filter(
                branch_name__iexact=branch, status=Branch.STATUS_ACTIVE,
            ).first()
            if branch_obj is None:
                errs['branch'] = 'Select a valid, active branch from the list.'

        position_obj = None
        if position_id:
            try:
                position_obj = Position.objects.select_related(
                    'org_unit', 'job_template',
                ).get(pk=position_id, is_active=True)
            except (Position.DoesNotExist, ValueError, ValidationError):
                errs['position'] = 'Select a valid, active position.'

        # Name format check — letters with single space/hyphen/apostrophe separators only
        if first_name and 'first_name' not in errs and not NAME_RE.match(first_name):
            errs['first_name'] = 'First name may only contain letters, numbers, spaces, hyphens and apostrophes.'
        if last_name  and 'last_name'  not in errs and not NAME_RE.match(last_name):
            errs['last_name']  = 'Last name may only contain letters, numbers, spaces, hyphens and apostrophes.'

        # Phone format check — exactly 10 digits, optional +91/91 prefix
        if phone and 'phone' not in errs and not _is_valid_phone(phone):
            errs['phone'] = 'Enter a valid 10-digit phone number (optionally prefixed with +91).'

        # Date format check
        if date_of_joining and 'date_of_joining' not in errs:
            try:
                datetime.strptime(date_of_joining, '%Y-%m-%d')
            except ValueError:
                errs['date_of_joining'] = 'Date of joining must be in YYYY-MM-DD format.'

        # Email format check
        if email and 'email' not in errs and not EMAIL_RE.match(email):
            errs['email'] = 'Enter a valid email address.'

        if errs:
            return error('Please fix the errors below.', data=errs)

        # Store the canonical Branch.branch_name casing, not whatever the
        # client sent — keeps this byte-for-byte consistent with lookups
        # elsewhere (HR/manager auto-assignment, geofencing, reports).
        branch     = branch_obj.branch_name
        # Department stays blank at creation for every non-Branch-Admin role —
        # assign_position() below fills it in from the Position.
        department = ''

        existing_user = User.objects.filter(email__iexact=email).first()
        if existing_user:
            field_msg = (
                f'This email is already registered in the {existing_user.branch} branch.'
                if existing_user.branch and existing_user.branch != branch
                else 'Email already registered.'
            )
            return error(
                'An account with this email already exists.',
                data={'email': field_msg},
            )

        # Full org-wide access is never handed out by creating an employee into a seat that carries it.
        if position_obj.position_permissions.filter(permission__codename='settings.edit').exists():
            return error(f'"{position_obj.title}" carries full access and cannot be filled via employee creation.')
        refusal = assignment_refusal(request.user, None, position_obj)  # sensitive seats need the creator to hold those permissions
        if refusal:
            return error(refusal.message, http_status=refusal.status)

        selected_hr = None
        if hr_id:
            try:
                selected_hr = User.objects.get(pk=hr_id, is_active=True)
            except (User.DoesNotExist, ValueError, ValidationError):
                return error('HR user not found or is inactive.', data={'hr_id': 'Invalid HR selected.'})

        selected_manager = None
        if reporting_manager_id:
            if position_obj.can_manage_team:
                return error(
                    'Managers do not have a reporting manager.',
                    data={'reporting_manager_id': 'Not applicable for this position.'},
                )
            try:
                selected_manager = User.objects.get(pk=reporting_manager_id, is_active=True)
            except (User.DoesNotExist, ValueError, ValidationError):
                return error(
                    'Reporting manager not found or is inactive.',
                    data={'reporting_manager_id': 'Invalid manager selected.'},
                )

        temp_password = ''.join(secrets.choice(string.ascii_letters + string.digits) for _ in range(12))

        # One 8-digit numeric ID range per employment type — the
        # employee_type resolved above decides which series this ID comes
        # from, same as the Hire wizard already does.
        try:
            employee_id = EmployeeCodeSeries.generate_employee_id_for_type(employee_type)
        except EmployeeIdSeriesExhausted as exc:
            return error(str(exc))
        full_name = clean_full_name(first_name, last_name)

        with transaction.atomic():
            user = User.objects.create_user(
                email           = email,
                password        = temp_password,
                full_name       = full_name,
                employee_id     = employee_id,
                department      = department,
                designation     = designation,
                branch          = branch,
                phone           = phone,
                employee_type   = employee_type,
                date_of_joining  = date_of_joining or None,
                must_change_password = True,
                onboarding_status    = User.ONBOARDING_PENDING,
            )
            if position_obj is not None:
                assign_position(
                    user, position_obj,
                    effective_from=(
                        datetime.strptime(date_of_joining, '%Y-%m-%d').date()
                        if date_of_joining else timezone.localdate()
                    ),
                    created_by=request.user,
                )
                user.refresh_from_db()
                # Reflect the position-derived values in the audit log below
                # and in the welcome-email/response payload, instead of the
                # blank/manual strings that were submitted alongside it.
                department, designation = user.department, user.designation

            manual_fields = []
            if selected_hr is not None:
                user.hr = selected_hr
                manual_fields.append('hr')
            if selected_manager is not None:
                user.reporting_manager = selected_manager
                user.reporting_manager_from_org_chart = False
                manual_fields.append('reporting_manager')
                manual_fields.append('reporting_manager_from_org_chart')

            # _auto_assign_managers() only fills in fields left unset above, so an
            # explicit hr_id/reporting_manager_id from the form always wins.
            auto_fields = _auto_assign_managers(user)
            # Auto-assign creating HR admin as the employee's branch HR
            if (_has_perm(request.user, 'employees.edit')
                    and user.hr_id is None and user.pk != request.user.pk):
                user.hr = request.user
                auto_fields.append('hr')
            auto_fields = list(dict.fromkeys(manual_fields + auto_fields))
            if auto_fields:
                user.save(update_fields=[*auto_fields, 'updated_at'])

            # Auto-allocate leave balances based on active leave policies
            from apps.hrms.views.leave_shared import _allocate_leaves_for_employee
            _allocate_leaves_for_employee(user, user.date_of_joining)

            # Assessments are opt-in per employee (assigned manually from the
            # Assessments admin page), not auto-assigned here — this used to
            # assign every is_default=True Assessment to every new employee
            # regardless of role/need.

            # Auto-assign the company's default weekly-off pattern — without
            # this, a new employee has no pattern at all and every actual day
            # off shows as an unexplained absence until HR manually assigns
            # one (see Attendance -> Weekly Off Assignment to change it later
            # for this employee specifically, e.g. a different rest day).
            # date_of_joining is still the raw 'YYYY-MM-DD' string validated
            # above — create_user() never converts it, and assign_weekly_off
            # does date arithmetic on effective_from, so it must be parsed
            # here rather than read back off user.date_of_joining.
            from apps.attendance.models import WeeklyDayPolicy
            from apps.attendance.services_hr import assign_weekly_off
            _default_policy = WeeklyDayPolicy.objects.filter(is_default=True, is_active=True).first()
            if _default_policy is not None:
                assign_weekly_off(
                    employee_id, _default_policy,
                    datetime.strptime(date_of_joining, '%Y-%m-%d').date(),
                    actor=request.user,
                )

            AuditLog.objects.create(
                user=request.user, action='employee_created', module='accounts',
                object_id=str(user.id),
                changes={
                    'name': full_name, 'email': email,
                    'department': department, 'designation': designation,
                    'position': position_obj.title, 'employee_id': employee_id,
                },
                branch=user.branch,
                ip_address=get_client_ip(request),
            )

        # Token-based activation link (send_activation_invite), not the
        # temp password itself — gives this creation path the same
        # EmailLog tracking, resend, and expiry as the other two (Hire
        # wizard, portal conversion), instead of an untracked plaintext-
        # password email only this path used to send.
        try:
            _token, email_sent = send_activation_invite(user, created_by=request.user)
        except Exception as exc:
            logger.error('Onboarding invite failed for %s: %s', email, exc)
            email_sent = False

        logger.info('Employee %s (%s) created by %s', employee_id, email, request.user.email)
        # The account itself was created successfully either way — only the
        # message differs, so whoever's reading the response knows whether
        # they still need to share the credentials with the new hire
        # themselves (email failures are silent otherwise: this request
        # still returns 201, and the account is fully usable).
        message = (
            f'{full_name} added successfully. An activation invite was sent to {email}.'
            if email_sent else
            f'{full_name} added successfully, but the activation invite could not be sent. '
            f'Resend it from the Onboarding panel once Settings → SMTP is fixed.'
        )
        return success(
            message,
            data=_employee_dict(user),
            http_status=status.HTTP_201_CREATED,
        )


def _branch_filter_q(branch_name: str) -> Q:
    """Employees of a Company Code: linked to it (branch_fk) OR carrying its name as text.

    User.branch is a deprecated text copy of the name and can be stale (a renamed branch whose employees were never
    updated), so matching on the text alone makes the real name return nobody. The link is the source of truth.
    """
    return Q(branch_fk__branch_name__iexact=branch_name) | Q(branch=branch_name)


def _directory_branch_names(base_qs, include_all_active: bool) -> list[str]:
    """Names for the Employee directory's Locations filter: real Company Code names, never a stale copy.

    An employee linked to a branch contributes the branch's CURRENT name (not the text on the employee); one with no
    link contributes their text. An org-wide user also gets every active branch, including ones with no employees yet.
    """
    pairs = base_qs.exclude(branch='', branch_fk__isnull=True).values_list('branch_fk__branch_name', 'branch').distinct()
    names = {linked_name or text for linked_name, text in pairs}
    if include_all_active:
        from apps.branch.models import Branch
        names |= set(Branch.objects.filter(status=Branch.STATUS_ACTIVE).values_list('branch_name', flat=True))
    return sorted(name for name in names if name)


class EmployeeStatsView(APIView):
    """
    Dashboard counts for the Employees page header cards.

    Computed directly from the full queryset (not a single page) — the
    frontend used to derive these from the currently loaded page of results,
    which under-counted everything once there was more than one page.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'employees.view'):
            return error('You do not have permission to perform this action.', http_status=status.HTTP_403_FORBIDDEN)

        base_qs = User.objects.filter(is_active__in=[True, False]).exclude(employee_id='')

        base_qs = _in_directory_scope(request.user, base_qs)

        # branch_names/department_names always come from base_qs (ignores the
        # branch filter below) so the branch dropdown never shrinks to just
        # the currently-selected branch once one is picked.
        # An org-wide user (settings.edit) filters by ANY Company Code; scoped users keep seeing only their own.
        branch_names = _directory_branch_names(base_qs, include_all_active=_has_perm(request.user, 'settings.edit'))
        # The legacy `department` string is blank for anyone hired onto a
        # real Position (assign_position() only back-fills it when the
        # Position's OrgUnit chain has an is_department_level ancestor,
        # which this tenant's org structure doesn't use) — so the dropdown
        # must be built from the real OrgUnit each employee currently holds
        # via Placement, not that mostly-empty field. Legacy `department`
        # values are still unioned in, for any employee placed the old way
        # (no Position/Placement at all) who'd otherwise disappear from the
        # filter entirely.
        org_unit_names = set(
            Placement.objects.filter(employee__in=base_qs, effective_to__isnull=True)
            .exclude(position__org_unit__isnull=True)
            .values_list('position__org_unit__name', flat=True)
        )
        legacy_department_names = set(base_qs.exclude(department='').values_list('department', flat=True))
        department_names = sorted(org_unit_names | legacy_department_names)

        qs = base_qs
        branch_filter = request.query_params.get('branch', '').strip()
        if branch_filter and branch_filter != 'all':
            qs = qs.filter(_branch_filter_q(branch_filter))

        # Org Unit / department filter — same matching EmployeeListCreateView.get()
        # uses (real OrgUnit via Placement, OR the legacy `department` string)
        # so narrowing the table by org unit narrows these cards the same way
        # instead of them staying stuck at the branch-only count.
        dept_filter = request.query_params.get('department', '').strip()
        if dept_filter:
            qs = qs.filter(
                Q(department=dept_filter) |
                Q(placements__effective_to__isnull=True, placements__position__org_unit__name=dept_filter)
            ).distinct()
        # Employee Type narrows the cards exactly as it narrows the table, like the branch and org unit filters above.
        type_filtered = _apply_employee_type_filter(request, qs)
        if isinstance(type_filtered, str):
            return error(type_filtered)
        qs = type_filtered

        from datetime import date

        today = date.today()
        active_qs = qs.filter(is_active=True)
        # Used only for the "need a reporting manager" hint: people still completing onboarding or on probation. A forced
        # first-password change is a separate login-security step and must not be mistaken for incomplete onboarding.
        onboarding_or_probation_qs = active_qs.filter(
            Q(onboarding_status__in=[
                User.ONBOARDING_PENDING,
                User.ONBOARDING_DRAFT,
                User.ONBOARDING_SUBMITTED,
                User.ONBOARDING_REJECTED,
            ]) | Q(employment_status=User.EMPLOYMENT_STATUS_PROBATION)
        )
        new_this_month = active_qs.filter(
            date_of_joining__year=today.year, date_of_joining__month=today.month,
        ).count()

        # Same real-OrgUnit source as department_names above, scoped to the
        # branch-filtered qs instead of base_qs for the "TOTAL HEADCOUNT —
        # across N org units" caption.
        departments_count = len(set(
            Placement.objects.filter(employee__in=qs, effective_to__isnull=True)
            .exclude(position__org_unit__isnull=True)
            .values_list('position__org_unit_id', flat=True)
        ) | set(qs.exclude(department='').values_list('department', flat=True)))

        # The buckets come from the one shared definition (services_headcount), so total == active + onboarding +
        # notice_period, probation is a subset of active, and the Admin account (no employee id) is never counted.
        counts = get_headcount(base_queryset=qs)

        return success('Employee statistics retrieved.', data={
            'total':             counts['total'],
            'active':            counts['active'],
            'probation':         counts['probation'],
            'onboarding':        counts['onboarding'],
            'notice_period':     counts['notice_period'],
            'exited':            counts['exited'],
            'departments':       departments_count,
            'branch_names':      branch_names,
            'department_names':  department_names,
            'new_this_month':          new_this_month,
            'needs_reporting_manager': onboarding_or_probation_qs.filter(reporting_manager__isnull=True).count(),
            # Employment Stage counts (active accounts). Separate from the buckets above, which keep their definitions.
            'stages':            counts['stages'],
        })


# Filters worth recording on an export; anything else the client sends is ignored, so the log stays small and holds no free text.
_EXPORT_FILTER_KEYS = frozenset({
    'search', 'branch', 'department', 'status', 'employee_type', 'employment_stage', 'account_status', 'account_access',
    'onboarding_stage', 'reporting_manager_id', 'hr_id',
})
# A search can be a name or an email (personal data): the log says one was used, not what it was.
_EXPORT_FREE_TEXT_FILTERS = frozenset({'search'})
_EXPORT_FILTER_VALUE_MAX = 100


def audited_filters(request) -> dict:
    """The directory filters of an export, as the audit log may keep them."""
    return {
        key: ('<given>' if key in _EXPORT_FREE_TEXT_FILTERS else value[:_EXPORT_FILTER_VALUE_MAX])
        for key, value in request.query_params.items()
        if key in _EXPORT_FILTER_KEYS and value
    }


def _audit_export(request, page_obj, total) -> None:
    """A page larger than the normal list cap is only allowed with employees.export and is what the Employee Directory and
    Workforce dashboard exports download, so each one is recorded: who, how many rows, which page and filters, and from where.
    Personal data leaving the system must be traceable (DPDP); the CSV itself is built in the browser from this response."""
    filters = audited_filters(request)
    AuditLog.objects.create(
        user=request.user, action='employees_exported', module='employees', object_id='',
        changes={'rows': len(page_obj.object_list), 'total': total, 'page': page_obj.number, 'filters': filters},
        ip_address=get_client_ip(request),
    )
    logger.info('Employee list exported by %s: %s rows (page %s)', request.user.pk, len(page_obj.object_list), page_obj.number)
