"""Increment and promotion outcomes of an appraisal: what is recommended, what still needs a decision, the CTC figures
shown once an increment is approved, and applying an approved increment through the existing Salary Setup save.

Nothing here is applied automatically: an increment needs a compensation approver's decision and then a person with
salary-management rights to apply it; a promotion is recorded as approved and then made through the existing employee
action. The payroll calculation is not touched: the new salary record is read by payroll exactly like one saved from
Salary Setup.
"""
from decimal import ROUND_HALF_UP, Decimal

from apps.payroll.services_salary_assignment import current_salary_config, save_salary_revision
from apps.performance.models import PerformanceOutcomeAction
from apps.performance.models_appraisal import DECISION_APPROVED
from apps.performance.services_appraisal_events import StageError

_PAISE = Decimal('0.01')


def _money(value) -> Decimal | None:
    return Decimal(value).quantize(_PAISE, rounding=ROUND_HALF_UP) if value is not None else None


def recommended_increment(review) -> tuple[Decimal | None, Decimal | None]:
    """(percent, amount) recommended for this review: HR's revision when HR entered one, else the manager's."""
    if review.hr_increment_percent is not None or review.hr_increment_amount is not None:
        return review.hr_increment_percent, review.hr_increment_amount
    if review.recommend_increment:
        return review.proposed_increment_percent, review.proposed_increment_amount
    return None, None


def recommended_designation(review) -> str:
    if review.hr_recommend_promotion and review.hr_proposed_designation:
        return review.hr_proposed_designation
    return review.proposed_designation if review.recommend_promotion else ''


def increment_recommended(review) -> bool:
    percent, amount = recommended_increment(review)
    return percent is not None or amount is not None


def promotion_recommended(review) -> bool:
    return bool(recommended_designation(review))


def pending_decisions(review) -> list[str]:
    """Recommendations that still need an approver's decision before the appraisal can be published."""
    pending = []
    if increment_recommended(review) and not review.increment_decision:
        pending.append('increment')
    if promotion_recommended(review) and not review.promotion_decision:
        pending.append('promotion')
    return pending


def applied_salary_config_id(review):
    outcome = PerformanceOutcomeAction.objects.filter(review=review).first()
    return outcome.salary_config_id if outcome else None


def compensation_figures(review) -> dict | None:
    """Current and revised CTC for an approved increment; None when no increment was approved."""
    if review.increment_decision != DECISION_APPROVED:
        return None
    current = current_salary_config(review.employee)
    applied_id = applied_salary_config_id(review)
    if applied_id and current and current.pk == applied_id:
        current = None  # once applied, "current" is the new record: show the figures as they were approved
    annual = review_base_ctc(review, current)
    percent = review.approved_increment_percent
    increase = (_money(annual * percent / 100) if percent is not None and annual is not None
                else _money(review.approved_increment_amount))
    revised = _money(annual + increase) if annual is not None and increase is not None else None
    return {
        'current_annual_ctc': _money(annual), 'current_monthly_ctc': _money(annual / 12) if annual is not None else None,
        'approved_increment_percent': percent, 'approved_increment_amount': increase,
        'revised_annual_ctc': revised, 'revised_monthly_ctc': _money(revised / 12) if revised is not None else None,
        'effective_date': review.increment_effective_date, 'applied': bool(applied_id),
    }


def review_base_ctc(review, current):
    """The CTC the increment is worked out from: the current salary, or, once applied, the one it replaced."""
    if current is not None:
        return current.annual_ctc
    applied_id = applied_salary_config_id(review)
    if not applied_id:
        return None
    from apps.payroll.models import EmployeeSalaryConfig

    applied = EmployeeSalaryConfig.objects.filter(pk=applied_id).first()
    previous = (EmployeeSalaryConfig.objects.filter(employee=review.employee, is_superseded=False,
                                                    effective_from__lt=applied.effective_from)
                .order_by('-effective_from', '-created_at').first()) if applied else None
    return previous.annual_ctc if previous else None


def apply_increment(review, actor) -> str | None:
    """Save the approved increment as the employee's new salary record. Returns an error message, or None."""
    if review.increment_decision != DECISION_APPROVED:
        return StageError('Only an approved increment can be applied.')
    if applied_salary_config_id(review):
        return StageError('This increment has already been applied.')
    current = current_salary_config(review.employee)
    if current is None:
        return 'This employee has no salary record yet. Set their salary in Salary Setup first.'
    figures = compensation_figures(review)
    if not figures or figures['revised_annual_ctc'] is None or not review.increment_effective_date:
        return 'The approved increment is incomplete: it needs an amount or percentage and an effective date.'
    data = {
        'annual_ctc': str(figures['revised_annual_ctc']), 'effective_from': review.increment_effective_date.isoformat(),
        'reason': 'promotion' if review.promotion_decision == DECISION_APPROVED else 'increment',
        'reason_note': f'Appraisal: {review.cycle.name}'[:200],
        'salary_structure': str(current.salary_structure_id) if current.salary_structure_id else '',
        'pay_scale_group': current.pay_scale_group, 'pay_scale_level': current.pay_scale_level,
        'basic_percent': current.basic_percent, 'annual_variable_pay': str(current.annual_variable_pay),
        'earnings_override': current.earnings_override,
    }
    result = save_salary_revision(review.employee, data, actor)
    if result.error:
        return result.error
    if result.unchanged:
        return 'The salary already matches the approved increment, so nothing was saved.'
    PerformanceOutcomeAction.objects.update_or_create(review=review, defaults={
        'salary_config': result.config, 'approved_by': review.increment_decided_by,
        'approved_at': review.increment_decided_at,
    })
    return None
