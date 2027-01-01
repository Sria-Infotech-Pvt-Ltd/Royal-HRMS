"""Database expressions for the directory values that are computed rather than stored, so that a filter or a sort uses exactly
what the table shows. Each function takes the employees being listed (most ignore it) and returns an expression on User."""
from __future__ import annotations

from collections import defaultdict

from django.db.models import Case, CharField, DateField, Exists, F, OuterRef, Q, QuerySet, Subquery, Value, When
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Coalesce, NullIf
from django.utils import timezone

from apps.accounts.models import EmployeeDocument, Placement, User
from apps.accounts.services_onboarding import onboarding_q

STATUS_ACTIVE, STATUS_ONBOARDING, STATUS_AWAITING = 'active', 'onboarding', 'awaiting_activation'
STATUS_NOTICE, STATUS_EXITED, STATUS_DISABLED = 'notice_period', 'exited', 'disabled'
STATUS_LABELS = {
    STATUS_ACTIVE: 'Active', STATUS_ONBOARDING: 'Onboarding', STATUS_AWAITING: 'Awaiting activation',
    STATUS_NOTICE: 'Notice Period', STATUS_EXITED: 'Exited', STATUS_DISABLED: 'Disabled',
}


def _open_seat(path: str) -> Subquery:
    """A value of the seat held now; the same placement _employee_dict() picks."""
    return Subquery(
        Placement.objects.filter(employee=OuterRef('pk'), effective_to__isnull=True).order_by('pk').values(path)[:1],
        output_field=CharField(),
    )


def department(_employees: QuerySet):
    return Coalesce(NullIf(_open_seat('position__org_unit__name'), Value('')), F('department'), output_field=CharField())


def parent_department(_employees: QuerySet):
    return Coalesce(_open_seat('position__org_unit__parent__name'), Value(''), output_field=CharField())


def grade(_employees: QuerySet):
    return Coalesce(_open_seat('position__grade'), Value(''), output_field=CharField())


def _on_notice() -> Exists:
    from apps.hrms.models import SEP_APPROVED, SeparationRequest

    return Exists(SeparationRequest.objects.filter(
        employee=OuterRef('pk'), status=SEP_APPROVED, proposed_last_working_day__gte=timezone.localdate(),
    ))


def on_notice(_employees: QuerySet):
    return Case(When(_on_notice(), then=Value('yes')), default=Value('no'), output_field=CharField())


def last_working_day(_employees: QuerySet):
    from apps.accounts.services_lifecycle_status import _applicable_separations

    return Subquery(
        _applicable_separations().order_by('-proposed_last_working_day').values('proposed_last_working_day')[:1], output_field=DateField(),
    )


def status(_employees: QuerySet):
    """The word on the Status badge (frontend statusBadgeLabel): leaving hides a disabled sign-in, which hides the rest."""
    onboarding = onboarding_q() | ~User.onboarded_q()
    return Case(
        When(is_active=False, then=Value(STATUS_EXITED)),
        When(login_disabled=True, then=Value(STATUS_DISABLED)),
        When(onboarding & Q(onboarding_status=User.ONBOARDING_COMPLETE), then=Value(STATUS_AWAITING)),
        When(onboarding, then=Value(STATUS_ONBOARDING)),
        When(_on_notice(), then=Value(STATUS_NOTICE)),
        default=Value(STATUS_ACTIVE), output_field=CharField(),
    )


def status_of(data: dict) -> str:
    """status() for one employee payload."""
    if data.get('status') == 'inactive':
        return STATUS_EXITED
    if data.get('login_disabled'):
        return STATUS_DISABLED
    if data.get('status') == 'onboarding':
        return STATUS_AWAITING if data.get('awaiting_activation') else STATUS_ONBOARDING
    return STATUS_NOTICE if data.get('last_working_day') else STATUS_ACTIVE


def employment_stage(_employees: QuerySet):
    from apps.accounts.services_lifecycle_status import STAGE_UNKNOWN, STAGES, stage_q

    known = [stage for stage in STAGES if stage != STAGE_UNKNOWN]
    return Case(*[When(stage_q(stage), then=Value(stage)) for stage in known], default=Value(STAGE_UNKNOWN), output_field=CharField())


def account_status(_employees: QuerySet):
    from apps.accounts.services_lifecycle_status import ACCOUNT_ACTIVE, ACCOUNT_DISABLED, ACCOUNT_INVITATION_PENDING, account_status_q

    return Case(
        *[When(account_status_q(name), then=Value(name)) for name in (ACCOUNT_DISABLED, ACCOUNT_INVITATION_PENDING)],
        default=Value(ACCOUNT_ACTIVE), output_field=CharField(),
    )


def leave_plan(_employees: QuerySet):
    from apps.hrms.models import LEAVE_TYPE_CHOICES

    built_in = [When(leave_plan__leave_type=code, then=Value(label)) for code, label in LEAVE_TYPE_CHOICES]
    return Coalesce(
        NullIf(F('leave_plan__leave_type_label'), Value('')), Case(*built_in, default=F('leave_plan__leave_type'), output_field=CharField()),
        Value(''), output_field=CharField(),
    )


def leave_plan_of(user: User) -> str:
    """leave_plan() for one employee: a leave policy is named by its own label, else by its leave type."""
    from apps.hrms.models import LEAVE_TYPE_CHOICES

    plan = user.leave_plan
    return (plan.leave_type_label or dict(LEAVE_TYPE_CHOICES).get(plan.leave_type, plan.leave_type)) if plan else ''


def _managers(employees: QuerySet) -> dict:
    """{manager: [employee pk]} as the table shows them. The rule (the chief of the nearest org unit) lives in Python, so it is asked
    per employee, with the seats loaded in one query."""
    from apps.accounts.services_reporting_line import resolve_manager_with_source
    from apps.accounts.views.shared import _covering_placements

    today = timezone.localdate()
    seats = Placement.objects.filter(Q(effective_to__isnull=True) | Q(effective_to__gte=today)).order_by('pk').select_related('position')
    seats_of = defaultdict(list)
    for seat in seats.filter(employee__in=employees.order_by().values('pk')):
        seats_of[seat.employee_id].append(seat)
    page_cache: dict = {}
    reports: dict = defaultdict(list)
    for person in employees.order_by().prefetch_related(None).select_related(None).select_related('reporting_manager', 'dotted_line_manager'):
        covering = _covering_placements(seats_of.get(person.pk, []))
        manager = resolve_manager_with_source(person, placements=covering, page_cache=page_cache).reporting_manager
        if manager is not None:
            reports[manager].append(person.pk)
    return reports


def _manager_value(employees: QuerySet, attribute: str):
    cases = [When(pk__in=reports, then=Value(getattr(manager, attribute))) for manager, reports in _managers(employees).items()]
    return Case(*cases, default=Value(''), output_field=CharField()) if cases else Value('', output_field=CharField())


def reporting_manager(employees: QuerySet):
    return _manager_value(employees, 'full_name')


def reporting_manager_id(employees: QuerySet):
    return _manager_value(employees, 'employee_id')


def dotted_line_manager(_employees: QuerySet):
    """Same rule as services_manager_line.dotted_line_manager: the one set, else a manager chosen by hand before the org chart decided."""
    return Case(
        When(dotted_line_manager__is_active=True, dotted_line_manager__login_disabled=False, then=F('dotted_line_manager__full_name')),
        When(
            reporting_manager_from_org_chart=False, reporting_manager__is_active=True, reporting_manager__login_disabled=False,
            then=F('reporting_manager__full_name'),
        ),
        default=Value(''), output_field=CharField(),
    )


def current_salary(column: str, output_field, divide_by: int = 1):
    """A value of the current salary record: payroll's rule, the newest active one."""
    def build(_employees: QuerySet):
        from apps.payroll.models import EmployeeSalaryConfig

        value = Subquery(
            EmployeeSalaryConfig.objects.filter(employee=OuterRef('pk'), is_active=True)
            .order_by('-effective_from', '-created_at').values(column)[:1], output_field=output_field,
        )
        return value / divide_by if divide_by != 1 else value
    return build


def company_field(field_key: str):
    """A field the company added to onboarding (stored in one JSON column, by its key)."""
    return lambda _employees: Coalesce(KeyTextTransform(field_key, 'profile__custom_field_values'), Value(''), output_field=CharField())


def has_document(type_key: str, verification_status: str = '') -> Q:
    documents = EmployeeDocument.objects.filter(user=OuterRef('pk'), document_type=type_key)
    return Q(Exists(documents.filter(verification_status=verification_status) if verification_status else documents))
