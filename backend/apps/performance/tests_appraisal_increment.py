"""An approved appraisal increment reaches the salary only when a salary manager (payroll.edit) applies it, and then
through Salary Setup's own save: a new effective-dated record, the old one kept as history, payroll untouched.
Uses the payroll CTC fixture (synthetic structure: Basic 40%, HRA 16%, Special Allowance balancing; CTC 6,00,000)."""
import datetime
from decimal import Decimal

from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from apps.accounts.factories import make_role, make_user
from apps.payroll.models import EmployeeSalaryConfig
from apps.payroll.testing_ctc_fixtures import CtcFixture
from apps.performance.appraisal_test_support import DEPARTMENT, ApiActor, make_cycle
from apps.performance.models import PerformanceOutcomeAction, PerformanceReview
from apps.performance.services_appraisal_cycle import launch

EFFECTIVE = datetime.date(2027, 4, 1)


class ApplyApprovedIncrementTests(CtcFixture):
    def setUp(self):
        super().setUp()
        cache.clear()
        branch = self.branch_a.branch_name
        self.manager = make_user('inc-manager@example.com', role=make_role('inc_manager', can_manage_team=True),
                                 branch=branch, employee_id='INCM1')
        self.hr = make_user('inc-hr@example.com', role=make_role('inc_hr', permission_codenames=[
            'performance.manage_cycles']), branch=branch, employee_id='INCH1')
        self.pay_approver = make_user('inc-pay@example.com', role=make_role('inc_pay', permission_codenames=[
            'payroll.committee_approve']), branch=branch, employee_id='INCP1')
        self.employee.department, self.employee.reporting_manager = DEPARTMENT, self.manager
        self.employee.save(update_fields=['department', 'reporting_manager'])
        cycle = make_cycle(self.hr, status='active')
        launch(cycle, self.hr)
        self.review = PerformanceReview.objects.get(cycle=cycle, employee=self.employee)
        self._approve_with_increment()

    def _approve_with_increment(self):
        now = timezone.now()
        review = self.review
        review.self_submitted_at = review.manager_submitted_at = review.hr_calibrated_at = review.approved_at = now
        review.recommend_increment, review.proposed_increment_percent = True, Decimal('10')
        review.calibrated_by, review.increment_decided_by, review.increment_decided_at = self.hr, self.pay_approver, now
        review.increment_decision, review.approved_increment_percent = 'approved', Decimal('10')
        review.increment_effective_date = EFFECTIVE
        review.recompute_status()
        review.save()

    def _apply(self, user):
        return ApiActor(user).call('post', reverse('review-apply-increment', args=[self.review.pk]))

    def test_salary_manager_applies_it_once_as_a_new_dated_record(self):
        code, body = self._apply(self.payroll_a)
        self.assertEqual(code, 200, body)
        records = EmployeeSalaryConfig.objects.filter(employee=self.employee).order_by('effective_from')
        self.assertEqual([(r.annual_ctc, r.effective_from, r.is_active) for r in records], [
            (Decimal('600000.00'), datetime.date(2025, 1, 1), False), (Decimal('660000.00'), EFFECTIVE, True),
        ])
        self.assertEqual(records.last().reason, 'increment')
        self.assertEqual(PerformanceOutcomeAction.objects.get(review=self.review).salary_config, records.last())
        self.assertEqual(self._apply(self.payroll_a)[0], 409)

    def test_the_salary_it_added_cannot_be_deleted_so_it_is_never_applied_twice(self):
        self.assertEqual(self._apply(self.payroll_a)[0], 200)
        added = PerformanceOutcomeAction.objects.get(review=self.review).salary_config
        EmployeeSalaryConfig.objects.filter(pk=added.pk).update(effective_from=datetime.date(2026, 4, 1), is_active=False)
        EmployeeSalaryConfig.objects.create(employee=self.employee, annual_ctc=700000, effective_from=datetime.date(2026, 10, 1))
        code, body = ApiActor(self.payroll_a).call('delete', reverse('employee-salary-detail', args=[added.pk]))
        self.assertEqual(code, 400, body)
        self.assertIn('added by an appraisal increment', body['message'])
        self.assertEqual(self._apply(self.payroll_a)[0], 409)

    def test_figures_show_current_and_revised_ctc_to_hr_but_not_to_the_reviewer(self):
        code, body = ApiActor(self.hr).call('get', reverse('manager-review-detail', args=[self.review.pk]))
        figures = body['data']['compensation']
        self.assertEqual((figures['current_annual_ctc'], figures['revised_annual_ctc'], figures['revised_monthly_ctc']),
                         ('600000.00', '660000.00', '55000.00'))
        reviewer_view = ApiActor(self.manager).call('get', reverse('manager-review-detail', args=[self.review.pk]))
        self.assertIsNone(reviewer_view[1]['data']['compensation'])

    def test_only_salary_managers_apply_and_only_after_approval(self):
        self.assertEqual(self._apply(self.hr)[0], 403)
        self.review.approved_at = None
        self.review.recompute_status()
        self.review.save()
        self.assertEqual(self._apply(self.payroll_a)[0], 409)
        self.assertEqual(EmployeeSalaryConfig.objects.filter(employee=self.employee).count(), 1)
