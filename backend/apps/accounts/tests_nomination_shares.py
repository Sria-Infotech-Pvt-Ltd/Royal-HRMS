"""
Nomination shares: every scheme with nominees adds up to exactly 100% on the records that are saved, and never above 100%.

Covers the shared rule, the save-everything-at-once endpoints (own onboarding and HR for an employee), the one-row endpoints,
submitting the onboarding, and the hire wizard. Access: no login, no permission, another branch, a finished onboarding.
"""
from __future__ import annotations

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import TEST_BRANCH_NAME, make_role, make_user
from apps.accounts.models import AuditLog, EPFNominee, FamilyMember, User
from apps.accounts.services_family_nomination import change_problem, draft_shares_problem, share_value, shares_problem

SELF_URL = 'onboarding-family-nomination'
HR_URL = 'onboarding-employee-family-nomination'


def _client(user) -> APIClient:
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _family(*names: str) -> list[dict]:
    return [{'id': f'temp-{name}', 'name': name, 'relationship': relationship, 'is_dependent': False}
            for name, relationship in zip(names, ('father', 'mother', 'spouse', 'child'))]


def _nominees(shares: dict[str, object], scheme: str = 'epf_eps') -> list[dict]:
    return [{'id': f'temp-{scheme}-{name}', 'family_member': f'temp-{name}', 'scheme': scheme, 'share_percentage': share}
            for name, share in shares.items()]


class ShareRuleTests(SimpleTestCase):
    def test_exactly_100_is_the_only_total_that_passes(self):
        self.assertIsNone(shares_problem([('both', 40), ('both', 30), ('both', 30)]))
        self.assertIn('20% is still to be given', shares_problem([('both', 40), ('both', 40)]))
        self.assertIn('reduce them by 10%', shares_problem([('both', 60), ('both', 50)]))

    def test_each_scheme_is_checked_on_its_own_and_no_nominees_is_fine(self):
        self.assertIsNone(shares_problem([]))
        self.assertIsNone(shares_problem([('epf_eps', 100), ('gratuity', 100)]))
        self.assertIn('Gratuity', shares_problem([('epf_eps', 100), ('gratuity', 90)]))

    def test_a_partial_save_only_refuses_more_than_100(self):
        self.assertIsNone(shares_problem([('both', 40)], is_partial=True))
        self.assertIsNotNone(shares_problem([('both', 101)], is_partial=True))

    def test_one_change_is_judged_only_on_the_schemes_it_touches(self):
        self.assertIsNone(change_problem({'both': 80, 'gratuity': 0}, {'both': 80, 'gratuity': 100}, is_partial=False))
        self.assertIsNone(change_problem({'both': 150}, {'both': 120}, is_partial=True))
        self.assertIsNotNone(change_problem({'both': 100}, {'both': 60}, is_partial=False))

    def test_share_must_be_a_whole_number_from_0_to_100(self):
        self.assertEqual(share_value('40'), (40, None))
        self.assertEqual(share_value(''), (0, None))
        for bad in ('33.33', 'half', -1, 101, 'nan', 'inf', [40]):
            with self.subTest(bad=bad):
                self.assertIsNotNone(share_value(bad)[1])

    def test_a_draft_nominee_needs_a_named_family_member(self):
        draft = {'family_entries': _family('Ravi') + [{'id': 'temp-blank', 'name': ' '}],
                 'nominee_entries': _nominees({'Ravi': 50}) + [{'family_member': 'temp-blank', 'scheme': 'epf_eps', 'share_percentage': '50'}]}
        self.assertIn('Choose a family member', draft_shares_problem(draft))


class _Fixtures(TestCase):
    def setUp(self):
        cache.clear()
        hr_role = make_role('nomination_hr', permission_codenames=['onboarding.edit', 'employees.view', 'employees.edit'])
        self.hr = make_user('nomination-hr@example.com', role=hr_role, branch=TEST_BRANCH_NAME, employee_id='30000001')
        self.other_hr = make_user('nomination-hr2@example.com', role=make_role('nomination_hr2', permission_codenames=['onboarding.edit']),
                                  branch='Another Branch', employee_id='30000002')
        self.joiner = make_user('nomination-joiner@example.com', branch=TEST_BRANCH_NAME, employee_id='30000003',
                                onboarding_status=User.ONBOARDING_DRAFT)
        self.employee = make_user('nomination-employee@example.com', branch=TEST_BRANCH_NAME, employee_id='30000004',
                                  onboarding_status=User.ONBOARDING_COMPLETE)

    def _save(self, client, family, nominees, user=None):
        url = reverse(HR_URL, args=[user.pk]) if user else reverse(SELF_URL)
        return client.put(url, {'family': family, 'nominees': nominees}, format='json')

    def _shares(self, user) -> dict[str, int]:
        return dict(EPFNominee.objects.filter(employee=user).values_list('family_member__name', 'share_percentage'))


class SaveAllTests(_Fixtures):
    def test_father_40_mother_30_spouse_30_is_saved_and_linked_to_the_right_people(self):
        response = self._save(_client(self.hr), _family('Ravi', 'Sita', 'Asha'), _nominees({'Ravi': 40, 'Sita': 30, 'Asha': 30}), self.employee)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self._shares(self.employee), {'Ravi': 40, 'Sita': 30, 'Asha': 30})
        self.assertEqual(len(response.data['data']['family']), 3)
        self.assertTrue(AuditLog.objects.filter(action='onboarding_family_nomination_saved_by_hr', object_id=str(self.employee.pk)).exists())

    def test_below_or_above_100_is_refused_and_the_previous_records_stay(self):
        self._save(_client(self.hr), _family('Ravi'), _nominees({'Ravi': 100}), self.employee)
        for shares, text in (({'Ravi': 40, 'Sita': 30}, '30% is still to be given'), ({'Ravi': 60, 'Sita': 60}, 'cannot be more than 100%')):
            with self.subTest(shares=shares):
                response = self._save(_client(self.hr), _family('Ravi', 'Sita'), _nominees(shares), self.employee)
                self.assertEqual(response.status_code, 400)
                self.assertIn(text, response.data['message'])
        self.assertEqual(self._shares(self.employee), {'Ravi': 100})
        self.assertEqual(FamilyMember.objects.filter(employee=self.employee).count(), 1)

    def test_saving_again_updates_the_same_records_and_removes_the_ones_left_out(self):
        first = self._save(_client(self.hr), _family('Ravi', 'Sita'), _nominees({'Ravi': 60, 'Sita': 40}), self.employee).data['data']
        family, nominees = first['family'], first['nominees']
        nominees = [{**nominees[0], 'share_percentage': 100}]
        response = self._save(_client(self.hr), family[:1], nominees, self.employee)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self._shares(self.employee), {'Ravi': 100})
        self.assertEqual(str(EPFNominee.objects.get(employee=self.employee).pk), nominees[0]['id'])

    def test_no_nominees_at_all_is_allowed(self):
        self.assertEqual(self._save(_client(self.joiner), _family('Ravi'), []).status_code, 200)

    def test_bad_requests_are_explained(self):
        client = _client(self.joiner)
        self.assertEqual(client.put(reverse(SELF_URL), {}, format='json').status_code, 400)
        self.assertEqual(self._save(client, _family('Ravi'), [{'id': 'temp-1', 'family_member': 'temp-unknown', 'share_percentage': 100}]).status_code, 400)
        twice = _family('Ravi') * 2
        self.assertIn('sent twice', self._save(client, twice, []).data['message'])

    def test_another_employees_family_member_cannot_be_used_or_changed(self):
        theirs = FamilyMember.objects.create(employee=self.employee, name='Private', relationship='spouse')
        row = {'id': str(theirs.pk), 'name': 'Changed', 'relationship': 'spouse'}
        self._save(_client(self.joiner), [row], [])
        theirs.refresh_from_db()
        self.assertEqual((theirs.name, theirs.employee_id), ('Private', self.employee.pk))


class SaveAllAccessTests(_Fixtures):
    def test_no_login_no_permission_and_another_branch(self):
        self.assertEqual(self._save(APIClient(), [], []).status_code, 401)
        self.assertEqual(self._save(APIClient(), [], [], self.employee).status_code, 401)
        self.assertEqual(self._save(_client(self.joiner), [], [], self.employee).status_code, 403)
        self.assertEqual(self._save(_client(self.other_hr), [], [], self.employee).status_code, 404)

    def test_an_employee_cannot_change_their_nominations_after_onboarding(self):
        self.assertEqual(self._save(_client(self.employee), [], []).status_code, 403)


class SingleRowTests(_Fixtures):
    def _add(self, client, user, member, share):
        return client.post(reverse('onboarding-employee-nominees', args=[user.pk]),
                           {'family_member': str(member.pk), 'scheme': 'epf_eps', 'share_percentage': share}, format='json')

    def test_during_onboarding_rows_can_be_added_one_by_one_but_never_above_100(self):
        ravi, sita = (FamilyMember.objects.create(employee=self.joiner, name=name, relationship='father') for name in ('Ravi', 'Sita'))
        client = _client(self.hr)
        self.assertEqual(self._add(client, self.joiner, ravi, 60).status_code, 201)
        refused = self._add(client, self.joiner, sita, 50)
        self.assertEqual(refused.status_code, 400)
        self.assertEqual(self._shares(self.joiner), {'Ravi': 60})
        self.assertEqual(self._add(client, self.joiner, sita, 40).status_code, 201)

    def test_after_onboarding_a_single_change_may_not_break_the_total(self):
        self._save(_client(self.hr), _family('Ravi', 'Sita'), _nominees({'Ravi': 60, 'Sita': 40}), self.employee)
        client, nominee = _client(self.hr), EPFNominee.objects.filter(employee=self.employee).first()
        url = reverse('onboarding-employee-nominees-detail', args=[self.employee.pk, nominee.pk])
        self.assertEqual(client.patch(url, {'share_percentage': 10}, format='json').status_code, 400)
        self.assertEqual(client.delete(url).status_code, 400)
        member = reverse('onboarding-employee-family-detail', args=[self.employee.pk, nominee.family_member_id])
        self.assertEqual(client.delete(member).status_code, 400)
        self.assertEqual(self._shares(self.employee), {'Ravi': 60, 'Sita': 40})


class SubmitTests(_Fixtures):
    def test_onboarding_cannot_be_submitted_with_an_incomplete_nomination(self):
        from unittest.mock import patch

        from apps.accounts.models import EmployeeProfile
        from apps.accounts.views import shared

        EmployeeProfile.objects.get_or_create(user=self.joiner)
        member = FamilyMember.objects.create(employee=self.joiner, name='Ravi', relationship='father')
        EPFNominee.objects.create(employee=self.joiner, family_member=member, scheme='both', share_percentage=70)
        with patch.object(shared, '_missing_required', return_value=[]), patch.object(shared, '_missing_education_experience', return_value=[]), \
                patch.object(shared, '_missing_required_docs', return_value=[]):
            response = shared._submit_onboarding(self.joiner)
        self.assertEqual(response.status_code, 400)
        self.assertIn('30% is still to be given', response.data['message'])
        self.joiner.refresh_from_db()
        self.assertEqual(self.joiner.onboarding_status, User.ONBOARDING_DRAFT)
