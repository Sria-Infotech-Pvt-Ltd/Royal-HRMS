"""A salary structure whose components start on different dates: payroll must not pay only the part that has started, and
a salary saved for an earlier period says where it went. Synthetic data only (testing_ctc_fixtures)."""
import datetime

from django.urls import reverse

from apps.payroll.engine.legacy import process_payroll_cycle
from apps.payroll.models import EmployeePayslip, SalaryComponent, SalaryComponentRevision
from apps.payroll.services_salary_structure import component_fields
from apps.payroll.tests_salary_history import SalaryHistoryCase

day = datetime.date


class IncompleteStructureTests(SalaryHistoryCase):
    def start(self, name, first_day, **changes):
        component = self.structure.components.get(name=name)
        component.revisions.all().delete()
        SalaryComponentRevision.objects.create(
            component=component, effective_from=first_day, configuration={**component_fields(component), **changes})

    def setUp(self):
        super().setUp()
        self.start('HRA', day(2026, 4, 1))
        self.start('Basic', day(2026, 4, 2))
        self.start('Special Allowance', day(2026, 4, 25))

    def test_nobody_is_paid_hra_alone(self):
        cycle = self.month(2026, 4)
        result = process_payroll_cycle(cycle)
        self.assertFalse(EmployeePayslip.objects.filter(cycle=cycle).exists())
        self.assertEqual(result['created_count'], 0)
        for text in ('not complete on 01 Apr 2026', 'Basic starts on 02 Apr 2026', 'Special Allowance starts on 25 Apr 2026'):
            self.assertIn(text, result['skipped'][0])
        self.assertNotIn('HRA starts', result['skipped'][0])

    def test_the_next_month_is_paid_in_full(self):
        slip = self.slip(self.run_month(2026, 5))
        self.assertEqual((slip.basic, slip.hra, slip.special_allowance, slip.gross_earnings), (20000, 8000, 22000, 50000))

    def test_moving_the_start_dates_back_and_recomputing_pays_every_part(self):
        cycle = self.month(2026, 4)
        process_payroll_cycle(cycle)
        for name in ('Basic', 'HRA', 'Special Allowance'):
            self.start(name, day(2026, 4, 1))
        cycle.refresh_from_db()
        self.assertEqual(process_payroll_cycle(cycle)['skipped'], [])
        self.assertEqual(self.slip(cycle).gross_earnings, 50000)

    def test_a_component_added_later_does_not_stop_months_that_pay_the_whole_ctc(self):
        for name in ('Basic', 'HRA', 'Special Allowance'):
            self.start(name, day(2026, 4, 1))
        SalaryComponent.objects.create(
            structure=self.structure, name='Travel', component_type=SalaryComponent.TYPE_EARNING,
            calculation_type=SalaryComponent.CALC_PCT_CTC, value=5, order=9)
        self.start('Travel', day(2026, 7, 1))
        self.assertEqual(self.slip(self.run_month(2026, 4)).gross_earnings, 50000)

    def test_the_ctc_preview_names_the_parts_that_start_later(self):
        # The preview never looks at a day before today, so the dates here are next year's.
        year = datetime.date.today().year + 1
        self.start('HRA', day(year, 4, 1))
        self.start('Basic', day(year, 4, 2))
        self.start('Special Allowance', day(year, 4, 25))
        response = self.client.post(reverse('salary-preview'), {
            'employee': str(self.employee.pk), 'annual_ctc': '600000', 'effective_from': f'{year}-04-01'}, format='json')
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn(f'Basic starts on 02 Apr {year}', response.data['message'])


class PastSalaryMessageTests(SalaryHistoryCase):
    def setUp(self):
        super().setUp()
        self.employee.date_of_joining = day(2024, 1, 1)   # a past salary cannot start before the joining date
        self.employee.save(update_fields=['date_of_joining'])

    def test_saving_a_past_salary_says_the_current_one_stays(self):
        first = self.first.effective_from
        response = self.historical('480000', first - datetime.timedelta(days=60))
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIn('Past salary saved for', response.data['message'])
        self.assertIn('current salary has not changed', response.data['message'])

    def test_the_list_counts_the_salaries_of_each_employee(self):
        self.historical('480000', self.first.effective_from - datetime.timedelta(days=60))
        response = self.client.get(reverse('salary-setup-list'))
        row = next(row for row in response.data['data']['results'] if row['uuid'] == str(self.employee.pk))
        self.assertEqual(row['salary_record_count'], 2)
        self.assertEqual(row['salary']['id'], str(self.first.pk))
