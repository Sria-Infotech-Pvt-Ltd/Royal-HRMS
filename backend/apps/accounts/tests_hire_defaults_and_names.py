"""New hires start with a 30-day probation and a 60-day notice period, and are named from first, middle and last name everywhere."""
from __future__ import annotations

import datetime

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from apps.accounts.letter_text import fill_rich
from apps.accounts.models import EmployeeProfile, HireAction, User
from apps.accounts.services_employment_defaults import employment_terms, probation_end, probation_text, with_default_terms
from apps.accounts.tests_hire_wizard import HireWizardTestCase
from core.names import clean_full_name, split_stored_name


class NameTests(SimpleTestCase):
    def test_full_name_is_first_middle_last(self):
        self.assertEqual(clean_full_name('asha', 'VERMA', 'devi'), 'Asha Devi Verma')
        self.assertEqual(clean_full_name('asha', 'verma'), 'Asha Verma')
        self.assertEqual(clean_full_name(None, None, None), '')

    def test_a_stored_name_splits_back_into_its_parts(self):
        self.assertEqual(split_stored_name('Asha Devi Verma', 'Devi'), ('Asha', 'Devi', 'Verma'))
        self.assertEqual(split_stored_name('Asha Rani Devi Verma Rao', 'rani devi'), ('Asha', 'rani devi', 'Verma Rao'))
        self.assertEqual(split_stored_name('Asha Verma', 'Devi'), ('Asha', 'Devi', 'Verma'))   # saved before the middle name was included
        self.assertEqual(split_stored_name('Asha Verma Rao'), ('Asha', '', 'Verma Rao'))
        self.assertEqual(split_stored_name(''), ('', '', ''))


class TermTests(TestCase):
    def test_a_draft_from_before_gets_the_defaults_and_a_cleared_new_one_does_not(self):
        self.assertEqual(employment_terms({'probation_period_months': '', 'notice_period_days': ''}), {'probation_period_months': 1, 'notice_period_days': 60})
        cleared = {'terms_defaulted': True, 'probation_period_months': '', 'notice_period_days': '30'}
        self.assertEqual(employment_terms(cleared), {'probation_period_months': None, 'notice_period_days': 30})
        self.assertEqual(with_default_terms({'probation_period_months': '6'})['probation_period_months'], '6')

    def test_one_month_means_30_days(self):
        self.assertEqual((probation_text(1), probation_text(6), probation_text(None)), ('30 days', '6 months', ''))
        self.assertEqual(probation_end(datetime.date(2026, 1, 31), 1), datetime.date(2026, 3, 2))
        self.assertEqual(probation_end(datetime.date(2026, 1, 31), 6), datetime.date(2026, 7, 31))

    def test_letters_say_30_days_not_1_months(self):
        text = 'on probation for <b>{probation_months} months</b> from joining'
        self.assertEqual(fill_rich(text, {'probation_months': '1', 'probation_period': '30 days'}), 'on probation for <b>30 days</b> from joining')
        self.assertEqual(fill_rich(text, {'probation_months': '6', 'probation_period': '6 months'}), 'on probation for <b>6 months</b> from joining')


class HireTests(HireWizardTestCase):
    def _hire(self, **draft) -> User:
        action = self._set_employment_type(self._create_draft())
        self.assertEqual(self._patch(action, {**self._valid_full_draft(), **draft}).status_code, 200)
        self._upload_all_required_docs(action)
        response = self._complete(action)
        self.assertEqual(response.status_code, 201, response.data)
        return User.objects.get(pk=response.data['data']['created_employee'])

    def test_a_new_draft_shows_the_defaults_and_they_are_saved_on_the_employee(self):
        draft = self.client.get(reverse('hire-action-detail', args=[self._create_draft().pk])).data['data']['draft_data']
        self.assertEqual((draft['probation_period_months'], draft['notice_period_days']), ('1', '60'))
        person = self._hire()
        self.assertEqual((person.probation_period_months, person.notice_period_days), (1, 60))

    def test_hr_can_choose_other_terms(self):
        person = self._hire(probation_period_months='6', notice_period_days='90')
        self.assertEqual((person.probation_period_months, person.notice_period_days), (6, 90))

    def test_a_term_that_is_not_a_number_is_reported_and_the_rest_is_kept(self):
        action = self._create_draft()
        response = self._patch(action, {'probation_period_months': 'soon', 'first_name': 'Arjun'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('probation_period_months', response.data['data'])
        self.assertEqual(HireAction.objects.get(pk=action.pk).draft_data['first_name'], 'Arjun')

    def test_the_middle_name_is_part_of_the_full_name_and_of_the_display_name(self):
        person = self._hire(middle_name='kumar', salutation='Mr.')
        profile = EmployeeProfile.objects.get(user=person)
        self.assertEqual((person.full_name, profile.middle_name, profile.display_name), ('Arjun Kumar Mehta', 'Kumar', 'Mr. Arjun Kumar Mehta'))

    def test_a_typed_display_name_is_kept_and_the_middle_name_stays_optional(self):
        person = self._hire(display_name='Arjun M')
        self.assertEqual((person.full_name, EmployeeProfile.objects.get(user=person).display_name), ('Arjun Mehta', 'Arjun M'))

    def test_statutory_yes_no_answers_reach_the_employee(self):
        profile = EmployeeProfile.objects.get(user=self._hire(specially_abled='yes', international_worker='no'))
        self.assertEqual((profile.is_disabled, profile.is_international_worker), (True, False))
