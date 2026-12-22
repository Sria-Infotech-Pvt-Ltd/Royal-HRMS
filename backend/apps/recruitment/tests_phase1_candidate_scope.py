"""Phase 1 remediation: candidate bulk delete (HRM-10) and candidate email recipient scope (HRM-11).

HRM-10: DELETE /recruitment/candidates/ deleted any candidate id, whatever branch the caller belonged to.
HRM-11: POST /recruitment/candidates/<pk>/send-email/ mailed any candidate or any employee id, and let the caller
        override system placeholders such as company_name.
"""
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.accounts.tests_employee_scope import make_branch
from apps.recruitment.models import Candidate

LIST_URL = '/api/recruitment/candidates/'


def _send_url(pk):
    return f'/api/recruitment/candidates/{pk}/send-email/'


class _World(TestCase):
    @classmethod
    def setUpTestData(cls):
        cache.clear()
        cls.hyd = make_branch('P1C-HYD', 'P1 Candidates Hyderabad')
        cls.blr = make_branch('P1C-BLR', 'P1 Candidates Bengaluru')
        recruiter_role = make_role('p1_recruiter', permission_codenames=[
            'recruitment.view', 'recruitment.edit', 'recruitment.delete', 'employees.view'])
        viewer_role = make_role('p1_recruit_viewer', permission_codenames=['recruitment.view'])
        admin_role = make_role('p1_recruit_admin', permission_codenames=[
            'recruitment.view', 'recruitment.edit', 'recruitment.delete', 'settings.edit', 'employees.view'])
        cls.hyd_recruiter = make_user('p1c-hyd-hr@example.com', recruiter_role, employee_id='P1C1', branch=cls.hyd.branch_name)
        cls.viewer = make_user('p1c-viewer@example.com', viewer_role, employee_id='P1C2', branch=cls.hyd.branch_name)
        cls.admin = make_user('p1c-admin@example.com', admin_role, employee_id='P1C3', branch=cls.hyd.branch_name)
        cls.blr_employee = make_user('p1c-blr-emp@example.com', employee_id='P1C4', branch=cls.blr.branch_name)
        cls.hyd_employee = make_user('p1c-hyd-emp@example.com', employee_id='P1C5', branch=cls.hyd.branch_name)

    def candidate(self, name, branch, **extra):
        return Candidate.objects.create(
            name=name, email=f'{name.lower().replace(" ", "-")}@example.com',
            position_applied='Tester', branch=branch, **extra)

    def client_for(self, user):
        client = APIClient()
        client.force_authenticate(user=user)
        return client


class CandidateBulkDeleteScopeTests(_World):
    def delete(self, user, candidates):
        return self.client_for(user).delete(LIST_URL, {'ids': [c.pk for c in candidates]}, format='json')

    def test_cannot_bulk_delete_other_branch_candidates(self):
        other = self.candidate('Blr Person', self.blr)
        response = self.delete(self.hyd_recruiter, [other])
        self.assertIn(response.status_code, (403, 404, 409), response.data)
        self.assertTrue(Candidate.objects.filter(pk=other.pk).exists())
        self.assertFalse(AuditLog.objects.filter(action='candidate_deleted', object_id=str(other.pk)).exists())

    def test_mixed_request_deletes_only_in_scope_candidates(self):
        mine = self.candidate('Hyd Person', self.hyd)
        other = self.candidate('Blr Person Two', self.blr)
        response = self.delete(self.hyd_recruiter, [mine, other])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(Candidate.objects.filter(pk=mine.pk).exists())
        self.assertTrue(Candidate.objects.filter(pk=other.pk).exists())
        self.assertTrue(AuditLog.objects.filter(action='candidate_deleted', object_id=str(mine.pk)).exists())
        self.assertFalse(AuditLog.objects.filter(action='candidate_deleted', object_id=str(other.pk)).exists())

    def test_same_branch_bulk_delete_still_works(self):
        first, second = self.candidate('Hyd One', self.hyd), self.candidate('Hyd Two', self.hyd)
        response = self.delete(self.hyd_recruiter, [first, second])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(Candidate.objects.filter(pk__in=[first.pk, second.pk]).count(), 0)

    def test_admin_can_bulk_delete_across_branches(self):
        mine, other = self.candidate('Admin Hyd', self.hyd), self.candidate('Admin Blr', self.blr)
        response = self.delete(self.admin, [mine, other])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(Candidate.objects.filter(pk__in=[mine.pk, other.pk]).count(), 0)

    def test_user_without_delete_permission_is_refused(self):
        mine = self.candidate('Viewer Target', self.hyd)
        response = self.delete(self.viewer, [mine])
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Candidate.objects.filter(pk=mine.pk).exists())

    def test_converted_candidate_in_scope_is_still_protected(self):
        converted = self.candidate('Converted', self.hyd, status=Candidate.STATUS_CONVERTED)
        response = self.delete(self.hyd_recruiter, [converted])
        self.assertEqual(response.status_code, 409)
        self.assertTrue(Candidate.objects.filter(pk=converted.pk).exists())

    def test_audit_rows_and_deletion_roll_back_together(self):
        mine = self.candidate('Atomic Target', self.hyd)
        # Direct check of the guarantee: a failure while writing audit rows leaves the candidate in place.
        with mock.patch('apps.recruitment.views.candidates_core.AuditLog.objects.create', side_effect=RuntimeError('audit down')):
            client = self.client_for(self.hyd_recruiter)
            client.raise_request_exception = False
            response = client.delete(LIST_URL, {'ids': [mine.pk]}, format='json')
        self.assertGreaterEqual(response.status_code, 500)
        self.assertTrue(Candidate.objects.filter(pk=mine.pk).exists())


class CandidateEmailRecipientScopeTests(_World):
    def send(self, user, pk, **body):
        payload = {'template_name': 'welcome_employee', **body}
        with mock.patch('apps.recruitment.views.candidate_review_email.send_template_email') as sender:
            response = self.client_for(user).post(_send_url(pk), payload, format='json')
        return response, sender

    def test_cannot_email_other_branch_candidate(self):
        other = self.candidate('Blr Mail Target', self.blr)
        response, sender = self.send(self.hyd_recruiter, other.pk)
        self.assertEqual(response.status_code, 404, response.data)
        sender.assert_not_called()

    def test_cannot_email_other_branch_employee_by_employee_id(self):
        response, sender = self.send(self.hyd_recruiter, self.blr_employee.employee_id)
        self.assertEqual(response.status_code, 404, response.data)
        sender.assert_not_called()

    def test_same_branch_candidate_can_be_emailed(self):
        mine = self.candidate('Hyd Mail Target', self.hyd)
        response, sender = self.send(self.hyd_recruiter, mine.pk)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(sender.call_args.kwargs['recipient_email'], mine.email)

    def test_same_branch_employee_can_be_emailed(self):
        response, sender = self.send(self.hyd_recruiter, self.hyd_employee.employee_id)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(sender.call_args.kwargs['recipient_email'], self.hyd_employee.email)

    def test_admin_can_email_across_branches(self):
        other = self.candidate('Admin Mail Target', self.blr)
        response, sender = self.send(self.admin, other.pk)
        self.assertEqual(response.status_code, 200, response.data)
        sender.assert_called_once()

    def test_user_without_edit_permission_is_refused(self):
        mine = self.candidate('Viewer Mail Target', self.hyd)
        response, sender = self.send(self.viewer, mine.pk)
        self.assertEqual(response.status_code, 403)
        sender.assert_not_called()

    def test_extra_context_cannot_override_system_values(self):
        mine = self.candidate('Spoof Target', self.hyd)
        response, sender = self.send(
            self.hyd_recruiter, mine.pk,
            extra_context={'company_name': 'Forged Corp', 'candidate_name': 'Forged Name', 'custom_note': 'kept'})
        self.assertEqual(response.status_code, 200, response.data)
        context = sender.call_args.kwargs['context']
        self.assertNotEqual(context['company_name'], 'Forged Corp')
        self.assertEqual(context['candidate_name'], 'Spoof Target')
        self.assertEqual(context['custom_note'], 'kept')
