"""
Inputs to the income tax projection that people supply: the regime lock, exemption proofs and their review, previous employer income.

  regime_lock_message   after the year's lock date (Tax declaration window) an employee can no longer change the regime
  submit_proof          the employee puts a proof forward for one exemption section (pending review)
  review_proof          HR approves (the whole declared amount or a lower one) or rejects with a remark; the projection then counts only
                        approved proofs once the proof cut-off has passed
  save_previous_income  income and tax from a previous employer for a financial year (payroll.edit)
Every change is audited with ids and statuses only, never amounts.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.utils import timezone

from apps.payroll.models import EmployeeTaxDeclaration, TaxProofSubmission, TaxSection
from apps.payroll.models_tax_declaration import TaxDeclarationWindow
from apps.payroll.models_tax_previous import PreviousEmployerIncome
from apps.payroll.services_salary_masters import MastersError, audit


def _window(fy_start: int):
    return TaxDeclarationWindow.objects.filter(financial_year_start=fy_start, legal_entity__isnull=True, is_active=True).first()


def regime_lock_message(fy_start: int, today: date | None = None) -> str:
    """'' while the regime can still be changed, otherwise the reason it cannot."""
    window = _window(fy_start)
    today = today or timezone.localdate()
    if window and window.regime_lock_date and today > window.regime_lock_date:
        return f'The tax regime for FY {fy_start}-{str(fy_start + 1)[2:]} was locked on {window.regime_lock_date}. Ask HR if it must change.'
    return ''


def submit_proof(declaration: EmployeeTaxDeclaration, section_code: str, declared_amount: Decimal, user, today: date | None = None) -> TaxProofSubmission:
    if not TaxSection.objects.filter(code=section_code, is_active=True).exists():
        raise MastersError(f'"{section_code}" is not an exemption section.')
    if declared_amount < 0:
        raise MastersError('The amount cannot be negative.')
    window, today = _window(declaration.financial_year_start), today or timezone.localdate()
    if window and not window.proof_is_open(today):
        raise MastersError(f'Proofs for FY {declaration.financial_year_start} are not open ({window.proof_open_from} to {window.proof_open_to}).')
    proof, _ = TaxProofSubmission.objects.get_or_create(declaration=declaration, section_code=section_code, defaults={'declared_amount': declared_amount})
    if proof.status == TaxProofSubmission.STATUS_APPROVED:
        raise MastersError('This proof is already approved. Ask HR to reopen it.')
    proof.declared_amount, proof.status, proof.approved_amount, proof.remarks = declared_amount, TaxProofSubmission.STATUS_PENDING, None, ''
    proof.save(update_fields=['declared_amount', 'status', 'approved_amount', 'remarks', 'updated_at'])
    audit(user, 'tax_proof_submitted', proof, {'section': section_code})
    return proof


def review_proof(proof: TaxProofSubmission, user, approve: bool, approved_amount: Decimal | None = None, remarks: str = '') -> TaxProofSubmission:
    if proof.status != TaxProofSubmission.STATUS_PENDING:
        raise MastersError('Only a pending proof can be reviewed.')
    remarks = (remarks or '').strip()[:300]
    if approve:
        amount = proof.declared_amount if approved_amount is None else approved_amount
        if amount < 0 or amount > proof.declared_amount:
            raise MastersError('The approved amount must be between 0 and the declared amount.')
        proof.status, proof.approved_amount = TaxProofSubmission.STATUS_APPROVED, amount
    else:
        if not remarks:
            raise MastersError('Give a reason for rejecting the proof.')
        proof.status, proof.approved_amount = TaxProofSubmission.STATUS_REJECTED, None
    proof.remarks, proof.reviewed_by, proof.reviewed_at = remarks, user, timezone.now()
    proof.save(update_fields=['status', 'approved_amount', 'remarks', 'reviewed_by', 'reviewed_at', 'updated_at'])
    audit(user, 'tax_proof_approved' if approve else 'tax_proof_rejected', proof, {'section': proof.section_code})
    return proof


def save_previous_income(employee, fy_start: int, income: Decimal, tax_deducted: Decimal, note: str, user) -> PreviousEmployerIncome:
    if income < 0 or tax_deducted < 0:
        raise MastersError('Income and tax cannot be negative.')
    if tax_deducted > income:
        raise MastersError('The tax deducted cannot be more than the income.')
    record, _ = PreviousEmployerIncome.objects.update_or_create(
        employee=employee, financial_year_start=fy_start,
        defaults={'income': income, 'tax_deducted': tax_deducted, 'note': (note or '')[:200], 'recorded_by': user})
    audit(user, 'previous_employer_income_saved', record, {'employee_id': employee.employee_id, 'financial_year_start': fy_start})
    return record


def override_regime(employee, fy_start: int, regime: str, reason: str, user) -> EmployeeTaxDeclaration:
    """A payroll approver changes an employee's regime even after the lock date. A reason is mandatory and the change is audited."""
    reason = (reason or '').strip()
    if len(reason) < 5:
        raise MastersError('Give a reason (at least 5 characters) for overriding the regime lock.')
    if regime not in (EmployeeTaxDeclaration.REGIME_OLD, EmployeeTaxDeclaration.REGIME_NEW):
        raise MastersError('The regime must be "old" or "new".')
    declaration, _ = EmployeeTaxDeclaration.objects.get_or_create(employee=employee, financial_year_start=fy_start)
    before = declaration.tax_regime
    declaration.tax_regime = regime
    declaration.save(update_fields=['tax_regime', 'updated_at'])
    audit(user, 'tax_regime_override', declaration, {'employee_id': employee.employee_id, 'financial_year_start': fy_start,
                                                       'from': before, 'to': regime, 'reason': reason[:300], 'locked': bool(regime_lock_message(fy_start))})
    return declaration
