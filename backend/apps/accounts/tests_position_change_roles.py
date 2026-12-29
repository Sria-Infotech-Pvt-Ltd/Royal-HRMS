"""Who may do what: employee, reporting manager, HR manager and HR admin, checked on the server for every step."""
from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile

from apps.accounts.models import AuditLog, PositionChangeApprover, PositionChangeDocument, PositionChangeRequest
from apps.accounts.position_change_test_support import HR_KEYS, PositionChangeTestCase
from apps.accounts.services_position_change_access import approvers_for
from apps.branch.models import Branch, City, State

PDF = b'%PDF-1.4\n%test file\n%%EOF'


class RaisingTests(PositionChangeTestCase):
    def test_only_the_employees_own_reporting_manager_can_raise_a_request(self):
        for person in (self.other_manager, self.hr, self.admin, self.colleague, self.employee):
            response = self.draft(person)
            self.assertIn(response.status_code, (403, 404), person.email)
        self.assertFalse(PositionChangeRequest.objects.exists())
        self.assertEqual(self.draft().status_code, 201)

    def test_the_button_is_offered_to_the_manager_only(self):
        url = f'/api/employees/{self.employee.employee_id}/position-change/'
        self.assertTrue(self.api(self.manager).get(url).json()['data']['can_raise'])
        self.assertFalse(self.api(self.hr).get(url).json()['data']['can_raise'])
        self.assertFalse(self.api(self.employee).get(url).json()['data']['can_raise'])
        self.assertEqual(self.api(self.colleague).get(url).status_code, 404)

    def test_a_manager_who_lost_the_employee_can_no_longer_submit_the_draft(self):
        saved = self.draft().json()['data']
        self.employee.reporting_manager = self.other_manager
        self.employee.save(update_fields=['reporting_manager'])
        self.assertEqual(self.step(self.manager, saved['id'], 'submit').status_code, 403)

    def test_somebody_without_a_manager_needs_the_admin_exception_which_is_off_reasoned_and_audited(self):
        self.employee = self.manager  # managers have no reporting manager
        fields = {'effective_date': self.today.isoformat()}
        self.assertEqual(self.draft(self.admin, **fields).status_code, 403)
        self.api(self.admin).put('/api/position-changes/settings/', {'can_admin_raise': True}, format='json')
        self.assertTrue(AuditLog.objects.filter(action='position_change_settings_updated', user=self.admin).exists())
        self.assertIn(self.draft(self.hr, **fields).status_code, (403, 404))
        saved = self.draft(self.admin, **fields)
        self.assertEqual(saved.status_code, 201, saved.content)
        change_id = saved.json()['data']['id']
        self.assertEqual(self.step(self.admin, change_id, 'submit').status_code, 400)  # a reason for the exception is mandatory
        self.api(self.admin).patch(f'/api/position-changes/{change_id}/', {'override_reason': 'No manager above'}, format='json')
        self.assertEqual(self.step(self.admin, change_id, 'submit').status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action='position_change_admin_override', user=self.admin).exists())
        self.assertEqual(self.step(self.admin, change_id, 'approve').status_code, 403)  # still decided by somebody else
        self.assertEqual(self.step(self.hr, change_id, 'approve').status_code, 200)


class DecidingTests(PositionChangeTestCase):
    def test_only_hr_of_the_branch_can_decide(self):
        change = self.submitted()
        for person in (self.manager, self.other_manager, self.admin, self.foreign_hr, self.colleague, self.employee):
            for name, body in (('approve', {}), ('reject', {'reason': 'No'})):
                self.assertIn(self.step(person, change.pk, name, body).status_code, (403, 404), (person.email, name))
        self.assertEqual(self.current_seat_id(), self.old_seat.pk)
        self.assertEqual(self.approve(change).status_code, 200)

    def test_a_manager_who_is_also_hr_cannot_approve_their_own_request(self):
        both = self.person('both', keys=HR_KEYS, team=True)
        self.employee.reporting_manager = both
        self.employee.save(update_fields=['reporting_manager'])
        change = self.submitted(both)
        self.assertEqual(self.step(both, change.pk, 'approve').status_code, 403)
        self.assertNotIn(both, approvers_for(change))
        self.assertEqual(self.approve(change).status_code, 200)

    def test_hr_cannot_decide_a_request_about_themselves(self):
        self.hr.reporting_manager = self.manager
        self.hr.save(update_fields=['reporting_manager'])
        self.employee, employee = self.hr, self.employee
        change = self.submitted()
        self.assertEqual(self.step(self.hr, change.pk, 'approve').status_code, 404)  # not even shown to them
        self.assertNotIn(self.hr, approvers_for(change))
        self.employee = employee

    def test_a_named_approver_replaces_the_default_for_that_branch(self):
        state, _ = State.objects.get_or_create(code='TG', defaults={'name': 'Telangana'})
        city, _ = City.objects.get_or_create(name='Hyderabad', state=state)
        north = Branch.objects.create(branch_name='North Branch', branch_code='NB1', state=state, city=city)
        for person in (self.employee, self.hr, self.second_hr):
            person.refresh_from_db()
            person.branch_fk = north
            person.save(update_fields=['branch_fk'])
        added = self.api(self.admin).post('/api/position-changes/settings/approvers/', {'user': str(self.foreign_hr.pk), 'branch': str(north.pk)}, format='json')
        self.assertEqual(added.status_code, 201, added.content)
        change = self.submitted()
        self.assertEqual(approvers_for(change), [self.foreign_hr])
        self.assertEqual(self.step(self.hr, change.pk, 'approve').status_code, 403)
        self.assertEqual(self.approve(change, self.foreign_hr).status_code, 200)
        row = PositionChangeApprover.objects.get()
        self.assertEqual(self.api(self.admin).delete(f'/api/position-changes/settings/approvers/{row.pk}/').status_code, 200)
        self.assertEqual(AuditLog.objects.filter(action__startswith='position_change_approver_').count(), 2)

    def test_hr_falls_back_to_the_branch_when_the_only_named_approver_raised_the_request(self):
        both = self.person('both2', keys=HR_KEYS, team=True)
        PositionChangeApprover.objects.create(user=both)
        self.employee.reporting_manager = both
        self.employee.save(update_fields=['reporting_manager'])
        self.assertEqual(self.approve(self.submitted(both)).status_code, 200)

    def test_a_seat_with_permissions_the_approver_does_not_hold_needs_somebody_who_does(self):
        from apps.accounts.factories import make_permission
        from apps.accounts.models import PositionPermission
        PositionPermission.objects.create(position=self.new_seat, permission=make_permission('settings.edit'))
        change = self.submitted()
        self.assertEqual(self.approve(change).status_code, 403)
        self.assertEqual(self.current_seat_id(), self.old_seat.pk)

    def test_only_people_with_the_hr_permissions_can_be_named(self):
        response = self.api(self.admin).post('/api/position-changes/settings/approvers/', {'user': str(self.manager.pk)}, format='json')
        self.assertEqual(response.status_code, 400)
        for person in (self.hr, self.manager, self.employee):
            self.assertEqual(self.api(person).get('/api/position-changes/settings/').status_code, 403)
            self.assertEqual(self.api(person).put('/api/position-changes/settings/', {'can_admin_raise': True}, format='json').status_code, 403)


class ListTests(PositionChangeTestCase):
    def setUp(self):
        super().setUp()
        self.change = self.submitted()

    def listed(self, user, query=''):
        return self.api(user).get(f'/api/position-changes/{query}')

    def test_each_role_sees_its_own_list(self):
        for person in (self.hr, self.second_hr, self.admin):
            self.assertEqual(self.listed(person).json()['data']['count'], 1, person.email)
        self.assertEqual(self.listed(self.foreign_hr).json()['data']['count'], 0)
        self.assertEqual(self.listed(self.manager).status_code, 403)
        self.assertEqual(self.listed(self.manager, '?scope=mine').json()['data']['count'], 1)
        self.assertEqual(self.listed(self.other_manager, '?scope=mine').json()['data']['count'], 0)
        self.assertEqual(self.api(self.other_manager).get(f'/api/position-changes/{self.change.pk}/').status_code, 404)

    def test_the_row_has_every_column_of_the_page(self):
        row = self.listed(self.hr).json()['data']['results'][0]
        self.assertEqual(row['employee']['employee_id'], self.employee.employee_id)
        self.assertEqual((row['current_position'], row['new_position'], row['change_type_display']), ('Software Engineer', 'Senior Engineer', 'Promotion'))
        self.assertEqual((row['requested_by']['name'], row['status_display']), (self.manager.full_name, 'Pending HR Approval'))
        self.assertEqual(row['effective_date'], self.today.isoformat())
        self.assertIsNotNone(row['submitted_at'])

    def test_filters_and_sorting(self):
        tomorrow = (self.today + timedelta(days=1)).isoformat()
        expected = {
            '?status=pending_hr': 1, '?status=approved': 0, '?search=employee': 1, '?search=nobody': 0, '?department=Platform%20Unit': 1,
            '?department=Elsewhere': 0, f'?requested_from={self.today.isoformat()}': 1, f'?requested_from={tomorrow}': 0,
            f'?requested_to={self.today.isoformat()}': 1, '?sort=-effective_date': 1, '?sort=password': 1,
        }
        for query, count in expected.items():
            self.assertEqual(self.listed(self.hr, query).json()['data']['count'], count, query)
        for query in ('?status=unknown', '?requested_from=yesterday', '?scope=everything'):
            self.assertEqual(self.listed(self.hr, query).status_code, 400, query)
        self.assertEqual(self.listed(self.hr).json()['data']['status_counts']['pending_hr'], 1)

    def test_the_screen_knows_what_the_viewer_may_do(self):
        url = f'/api/position-changes/{self.change.pk}/'
        for person, may_decide, may_cancel in ((self.hr, True, False), (self.manager, False, True), (self.admin, False, False)):
            data = self.api(person).get(url).json()['data']
            self.assertEqual((data['can_decide'], data['can_cancel']), (may_decide, may_cancel), person.email)


class DocumentTests(PositionChangeTestCase):
    def upload(self, actor, change_id, content=PDF, name='note.pdf', content_type='application/pdf'):
        return self.api(actor).post(f'/api/position-changes/{change_id}/documents/', {'file': SimpleUploadedFile(name, content, content_type)}, format='multipart')

    def test_files_belong_to_the_raisers_draft_and_are_frozen_once_submitted(self):
        change_id = self.draft().json()['data']['id']
        self.assertEqual(self.upload(self.manager, change_id).status_code, 201)
        self.assertEqual(self.upload(self.other_manager, change_id).status_code, 404)
        document = PositionChangeDocument.objects.get()
        self.assertEqual(self.step(self.manager, change_id, 'submit').status_code, 200)
        self.assertEqual(self.upload(self.manager, change_id).status_code, 404)
        self.assertEqual(self.api(self.manager).delete(f'/api/position-changes/{change_id}/documents/{document.pk}/').status_code, 404)
        self.assertEqual(PositionChangeDocument.objects.count(), 1)

    def test_only_real_pdf_and_image_files_up_to_five_are_accepted(self):
        change_id = self.draft().json()['data']['id']
        self.assertEqual(self.upload(self.manager, change_id, b'MZ program', 'cv.pdf').status_code, 400)
        self.assertEqual(self.upload(self.manager, change_id, b'text', 'a.txt', 'text/plain').status_code, 400)
        for _ in range(5):
            self.assertEqual(self.upload(self.manager, change_id).status_code, 201)
        self.assertEqual(self.upload(self.manager, change_id).status_code, 400)

    def test_discarding_a_draft_also_removes_its_files_from_the_storage(self):
        change_id = self.draft().json()['data']['id']
        self.upload(self.manager, change_id)
        stored_name = PositionChangeDocument.objects.get().file.name
        with patch('django.db.models.fields.files.FieldFile.delete', autospec=True) as remove, self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.api(self.manager).delete(f'/api/position-changes/{change_id}/').status_code, 200)
        self.assertEqual([call.args[0].name for call in remove.call_args_list], [stored_name])
        self.assertFalse(PositionChangeRequest.objects.filter(pk=change_id).exists())

    def test_only_people_who_may_see_the_request_can_open_a_file(self):
        change_id = self.draft().json()['data']['id']
        self.upload(self.manager, change_id)
        self.step(self.manager, change_id, 'submit')
        url = f'/api/position-changes/{change_id}/documents/{PositionChangeDocument.objects.get().pk}/'
        with patch('apps.accounts.views_position_change_documents.http_req.get') as fetch:
            fetch.return_value.iter_content.return_value = [PDF]
            for person, expected in ((self.hr, 200), (self.manager, 200), (self.employee, 404), (self.colleague, 404), (self.foreign_hr, 404)):
                self.assertEqual(self.api(person).get(url).status_code, expected, person.email)
