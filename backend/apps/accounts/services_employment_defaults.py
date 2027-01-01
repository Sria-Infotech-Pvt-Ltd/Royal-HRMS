"""
Employment terms every new employee starts with, in one place: probation 30 days, notice period after confirmation 60 days.

They are only starting values. They are written into a new hire's draft (so HR sees and can change them) and used when an
employee is created without them; nobody's existing record is changed. The probation length lives in settings.py, the notice in the
company's notice rule (services_notice_period, which also has the shorter notice during probation).

Probation is kept in whole months (User.probation_period_months), the unit the confirmation dates are worked out in, so 30 days
is stored as 1 and shown as "30 days" (probation_text).
"""
from __future__ import annotations

import datetime

from dateutil.relativedelta import relativedelta
from django.conf import settings

MAX_PROBATION_MONTHS = 36
MAX_NOTICE_DAYS = 365
_OFFERED = 'terms_defaulted'


def default_terms() -> dict[str, int]:
    """The two User columns of a new employee nobody chose terms for."""
    from apps.accounts.services_notice_period import company_rule

    return {
        'probation_period_months': settings.DEFAULT_PROBATION_PERIOD_MONTHS,
        'notice_period_days': company_rule().confirmed_days,
    }


def new_draft_data() -> dict:
    """What a new hire draft starts with, in the form the wizard's fields use. The marker says the defaults were offered, so a term
    HR clears afterwards stays cleared."""
    return {**{field: str(value) for field, value in default_terms().items()}, _OFFERED: True}


def with_default_terms(draft: dict | None) -> dict:
    """The draft as the wizard should see it: one started before the defaults existed gets them where the terms are blank."""
    draft = draft or {}
    if draft.get(_OFFERED):
        return draft
    return {**draft, **{field: draft.get(field) or value for field, value in new_draft_data().items() if field != _OFFERED}}


def employment_terms(draft: dict) -> dict[str, int | None]:
    """The two User columns for the employee created from this draft. Expects valid numbers: call period_problems() first."""
    shown = with_default_terms(draft)
    return {field: int(shown[field]) if shown.get(field) not in (None, '') else None for field in default_terms()}


def _period(raw, label: str, unit: str, maximum: int) -> tuple[int | None, str | None]:
    if raw in (None, ''):
        return None, None
    try:
        value = int(str(raw).strip())
    except ValueError:
        return None, f'{label} must be a whole number of {unit}.'
    if not 0 <= value <= maximum:
        return None, f'{label} must be between 0 and {maximum} {unit}.'
    return value, None


def clean_probation(raw) -> tuple[int | None, str | None]:
    """(months or None, None) or (None, why it cannot be saved)."""
    return _period(raw, 'Probation period', 'months', MAX_PROBATION_MONTHS)


def clean_notice(raw) -> tuple[int | None, str | None]:
    """(days or None, None) or (None, why it cannot be saved)."""
    return _period(raw, 'Notice period', 'days', MAX_NOTICE_DAYS)


def period_problems(data: dict) -> dict[str, str]:
    """{field: message} for the terms in `data` that cannot be saved."""
    checks = {'probation_period_months': clean_probation, 'notice_period_days': clean_notice}
    found = {field: check(data[field])[1] for field, check in checks.items() if field in data}
    return {field: message for field, message in found.items() if message}


def probation_end(joined: datetime.date, months: int) -> datetime.date:
    """The day the probation period ends: 30 days after joining for a one-month ("30 days") probation, whole months otherwise."""
    return joined + (datetime.timedelta(days=30) if months == 1 else relativedelta(months=months))


def probation_text(months: int | None) -> str:
    """'30 days' for one month, '6 months' otherwise, '' when none is set."""
    if months is None:
        return ''
    return '30 days' if months == 1 else f'{months} months'
