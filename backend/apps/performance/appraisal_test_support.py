"""Synthetic people, templates and cycles for the appraisal tests (example.com addresses only, no real data).

Everyone sits in one branch (by its legacy name), so the branch-scoped HR, approver and payroll users may act on the
employee. Appraised employees are in their own department, and cycles are limited to it, so staff accounts made for a
test never end up in its appraisals.
"""
import datetime
from types import SimpleNamespace

from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.performance.models import ReviewCycle, ReviewTemplate
from apps.performance.services_performance_v2 import seed_standard_rating_scale

BRANCH = 'Appraisal Test Branch'
OTHER_BRANCH = 'Other Appraisal Branch'
DEPARTMENT = 'Appraisal QA'
PERIOD_START, PERIOD_END = datetime.date(2026, 4, 1), datetime.date(2027, 3, 31)


def _staff(prefix: str, name: str, codenames=(), *, branch: str = BRANCH, **extra):
    role = make_role(f'{prefix}_{name}', permission_codenames=list(codenames),
                     can_manage_team=extra.pop('can_manage_team', False))
    return make_user(f'{prefix}-{name}@example.com', role=role, branch=branch, employee_id=f'{prefix}{name}'.upper()[:20],
                     full_name=f'{name.title()} Person', **extra)


def make_people(prefix: str = 'ap') -> SimpleNamespace:
    manager = _staff(prefix, 'manager', can_manage_team=True)
    employee = _staff(prefix, 'employee', reporting_manager=manager, department=DEPARTMENT)
    return SimpleNamespace(
        manager=manager, employee=employee,
        hr=_staff(prefix, 'hr', ['performance.manage_cycles']),
        approver=_staff(prefix, 'approver', ['employees.approve']),
        pay_approver=_staff(prefix, 'payapprover', ['payroll.committee_approve']),
        payroll=_staff(prefix, 'payroll', ['payroll.edit', 'payroll.view']),
        outsider_hr=_staff(prefix, 'outsiderhr', ['performance.manage_cycles'], branch=OTHER_BRANCH),
        admin=make_user(f'{prefix}-admin@example.com', is_superuser=True, branch=BRANCH, full_name='Admin Person'),
    )


def make_goal_template(code: str = 'QA_GOALS', goals: int = 70, overall: int = 30) -> ReviewTemplate:
    return ReviewTemplate.objects.create(
        code=code, name='Goals and overall rating', rating_scale=seed_standard_rating_scale(), requires_goals=True,
        sections=[{'key': 'goals', 'label': 'Goals', 'weight': goals},
                  {'key': 'overall_rating', 'label': 'Overall rating', 'weight': overall}],
    )


def cycle_payload(**overrides) -> dict:
    payload = {
        'name': 'Annual 2026-27', 'cycle_type': 'annual',
        'period_start': PERIOD_START.isoformat(), 'period_end': PERIOD_END.isoformat(),
        'self_review_due': '2027-03-15', 'manager_review_due': '2027-03-25', 'hr_calibration_due': '2027-04-05',
        'publication_date': '2027-04-15', 'departments': [DEPARTMENT], 'requires_final_approval': True,
    }
    payload.update(overrides)
    return payload


def make_cycle(created_by, **overrides) -> ReviewCycle:
    fields = {
        'name': 'Direct cycle', 'period_start': PERIOD_START, 'period_end': PERIOD_END,
        'self_review_due': datetime.date(2027, 3, 15), 'manager_review_due': datetime.date(2027, 3, 25),
        'status': 'draft', 'departments': [DEPARTMENT], 'created_by': created_by,
    }
    fields.update(overrides)
    return ReviewCycle.objects.create(**fields)


class ApiActor:
    """An API client signed in as one person, returning (status code, envelope data)."""

    def __init__(self, user):
        self.client = APIClient()
        self.client.force_authenticate(user=user)

    def call(self, method: str, url: str, payload=None):
        response = getattr(self.client, method)(url, payload or {}, format='json')
        return response.status_code, response.data
