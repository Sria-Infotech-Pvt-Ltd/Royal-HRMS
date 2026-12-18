"""Public application forms, links and submissions."""
from __future__ import annotations

import io
import json
import zipfile
from datetime import timedelta
from unittest import mock

import psycopg2
from django.core.cache import cache
from django.core.files.storage import InMemoryStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.notifications.models import Notification
from apps.recruitment import applications as svc
from apps.recruitment.models import (
    ApplicationForm, ApplicationLink, Candidate, CandidateApplication, CandidateEmail, CandidateLog,
)
from apps.recruitment.tests import REC_PERMS, _login
from apps.tenants.models import Client
from config.test_runner import TEST_COMPANY_CODE
from core.cache_service import TenantClientCacheService

PDF = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n'
DOC = bytes.fromhex('D0CF11E0A1B11AE1') + b'\x00' * 120
ACK_TASK = 'apps.recruitment.tasks.send_application_received_email_task.apply_async'
HR_EMAIL_TASK = 'apps.notifications.tasks.send_lifecycle_email_task.apply_async'


def _docx_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('[Content_Types].xml', '<Types/>')
        z.writestr('word/document.xml', '<w:document/>')
    return buf.getvalue()


@override_settings(PUBLIC_APPLICATION_MIN_FILL_SECONDS=0)
class ApplicationBase(TestCase):
    def setUp(self):
        cache.clear()
        from apps.branch.models import Branch, City, State
        state = State.objects.create(name='AppState', code='AS1')
        city = City.objects.create(name='AppCity', state=state)
        self.north = Branch.objects.create(branch_code='ANORTH', branch_name='App North', state=state, city=city,
                                           status=Branch.STATUS_ACTIVE)
        self.south = Branch.objects.create(branch_code='ASOUTH', branch_name='App South', state=state, city=city,
                                           status=Branch.STATUS_ACTIVE)
        hr_role = make_role('app_hr', permission_codenames=REC_PERMS)
        admin_role = make_role('app_admin', permission_codenames=REC_PERMS + ['settings.edit'])
        self.admin = make_user('app.admin@test.com', role=admin_role, employee_id='AA1')
        self.hr_north = make_user('app.north@test.com', role=hr_role, branch='App North', employee_id='AN1')
        self.hr_south = make_user('app.south@test.com', role=hr_role, branch='App South', employee_id='AS1')
        self.employee = make_user('app.emp@test.com', role=make_role('app_emp'), employee_id='AE1')

        storage = InMemoryStorage()
        patcher = mock.patch.object(CandidateApplication._meta.get_field('resume'), 'storage', storage)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.form = ApplicationForm.objects.create(name='Field Staff', fields=svc.default_form_fields(),
                                                   created_by=self.admin)
        svc.publish_form(self.form, self.admin)
        self.form.refresh_from_db()
        self.link = ApplicationLink.objects.create(form=self.form, position='Sales Executive', branch=self.north,
                                                   token=svc.new_link_token(), created_by=self.admin)

    def api(self, user):
        cl = APIClient()
        _login(cl, user.email)
        return cl

    def public_url(self, link=None, company=TEST_COMPANY_CODE):
        return reverse('public-application', kwargs={'company': company, 'token': (link or self.link).token})

    def fetch(self, link=None, company=TEST_COMPANY_CODE):
        return APIClient().get(self.public_url(link, company))

    def submit(self, answers=None, *, link=None, resume=None, version=None, fill_token=None, extra=None):
        form = self.fetch(link).data['data']
        payload = {
            'answers': json.dumps(answers if answers is not None else self.answers()),
            'form_version': version if version is not None else form['form']['version'],
            'fill_token': fill_token if fill_token is not None else form['fill_token'],
        }
        if resume is not None:
            payload['resume'] = resume
        payload.update(extra or {})
        return APIClient().post(self.public_url(link), payload, format='multipart')

    @staticmethod
    def answers(**overrides):
        data = {'full_name': 'Asha Rao', 'email': 'asha.rao@apply.test', 'phone': '9876543210'}
        data.update(overrides)
        return data


class FormConfigurationTests(ApplicationBase):
    def test_manager_creates_form_with_defaults_and_locked_fields(self):
        resp = self.api(self.admin).post(reverse('application-form-list'), {'name': 'Drivers'}, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        fields = {f['key']: f for f in resp.data['data']['fields']}
        self.assertTrue(fields['full_name']['required'] and fields['email']['required'])
        self.assertEqual(resp.data['data']['status'], 'draft')

    def test_locked_fields_cannot_be_removed_or_made_optional(self):
        fields = [f for f in svc.default_form_fields() if f['key'] != 'email']
        with self.assertRaises(svc.ApplicationError):
            svc.clean_form_fields(fields)
        fields = svc.default_form_fields()
        fields[0].update(required=False, visible=False)
        cleaned = svc.clean_form_fields(fields)
        self.assertTrue(cleaned[0]['required'] and cleaned[0]['visible'])

    def test_custom_field_validation(self):
        base = svc.default_form_fields()
        for bad in (
            {'key': 'shift', 'label': 'Shift', 'type': 'dropdown', 'options': []},
            {'key': 'shift', 'label': 'Shift', 'type': 'script'},
            {'key': 'Bad Key', 'label': 'X', 'type': 'text'},
            {'key': 'age', 'label': 'Age', 'type': 'number', 'min': 50, 'max': 18},
        ):
            with self.subTest(bad=bad), self.assertRaises(svc.ApplicationError):
                svc.clean_form_fields(base + [bad])
        with self.assertRaises(svc.ApplicationError):
            svc.clean_form_fields(base + [{'key': 'phone', 'label': 'Again', 'type': 'text'}])
        ok = svc.clean_form_fields(base + [{'key': 'shift', 'label': 'Shift', 'type': 'dropdown',
                                            'options': ['Day', 'Night'], 'required': True, 'visible': True}])
        self.assertEqual(ok[-1]['options'], ['Day', 'Night'])
        # A hidden field is never mandatory.
        hidden = svc.clean_form_fields(base + [{'key': 'x', 'label': 'X', 'type': 'text', 'required': True,
                                                'visible': False}])
        self.assertFalse(hidden[-1]['required'])

    def test_branch_user_can_use_but_not_manage_forms(self):
        cl = self.api(self.hr_north)
        self.assertEqual(cl.get(reverse('application-form-list')).status_code, 200)
        self.assertEqual(cl.post(reverse('application-form-list'), {'name': 'X'}, format='json').status_code, 403)
        self.assertEqual(cl.post(reverse('application-form-publish', args=[self.form.pk])).status_code, 403)
        self.assertEqual(self.api(self.employee).get(reverse('application-form-list')).status_code, 403)

    def test_branch_admin_manages_own_forms_only(self):
        ba_role = make_role('app_branch_admin', permission_codenames=REC_PERMS + ['settings.edit'])
        ba_role.can_manage_branch = True
        ba_role.save()
        ba = make_user('app.ba@test.com', role=ba_role, branch='App North', employee_id='AB1')
        cl = self.api(ba)
        self.assertTrue(cl.get(reverse('application-form-list')).data['data']['can_manage'])

        resp = cl.post(reverse('application-form-list'), {'name': 'North Drivers'}, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        own = resp.data['data']['id']
        self.assertTrue(resp.data['data']['can_edit'])
        self.assertEqual(cl.post(reverse('application-form-publish', args=[own])).status_code, 200)

        # A form created by a company-wide admin is shared: the Branch Admin cannot change it…
        self.assertFalse(cl.get(reverse('application-form-detail', args=[self.form.pk])).data['data']['can_edit'])
        self.assertEqual(cl.put(reverse('application-form-detail', args=[self.form.pk]),
                                {'name': 'Renamed'}, format='json').status_code, 403)
        self.assertEqual(cl.post(reverse('application-form-status', args=[self.form.pk]),
                                 {'is_active': False}, format='json').status_code, 403)
        self.form.refresh_from_db()
        self.assertEqual((self.form.name, self.form.is_active), ('Field Staff', True))
        # …but can copy it, and can share links for their own branch from their own form.
        self.assertEqual(cl.post(reverse('application-form-duplicate', args=[self.form.pk])).status_code, 201)
        resp = cl.post(reverse('application-link-list'),
                       {'form': own, 'position': 'Driver', 'branch': self.south.pk}, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['data']['branch'], self.north.pk)

    def test_draft_edits_do_not_reach_links_until_published(self):
        cl = self.api(self.admin)
        fields = self.form.fields + [{'key': 'shift', 'label': 'Preferred shift', 'type': 'dropdown',
                                      'options': ['Day', 'Night'], 'required': True, 'visible': True}]
        resp = cl.put(reverse('application-form-detail', args=[self.form.pk]),
                      {'name': 'Field Staff', 'fields': fields}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertTrue(resp.data['data']['has_unpublished_changes'])
        public = self.fetch().data['data']['form']
        self.assertEqual(public['version'], 1)
        self.assertNotIn('shift', [f['key'] for f in public['fields']])

        resp = cl.post(reverse('application-form-publish', args=[self.form.pk]))
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['data']['version'], 2)
        self.assertIn('shift', [f['key'] for f in self.fetch().data['data']['form']['fields']])

    def test_duplicate_and_deactivate(self):
        cl = self.api(self.admin)
        resp = cl.post(reverse('application-form-duplicate', args=[self.form.pk]))
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data['data']['status'], 'draft')
        self.assertEqual(resp.data['data']['fields'], self.form.fields)
        resp = cl.post(reverse('application-form-status', args=[self.form.pk]), {'is_active': False}, format='json')
        self.assertEqual(resp.data['data']['status'], 'inactive')
        self.assertEqual(self.fetch().status_code, 404)


class PublicFormTests(ApplicationBase):
    def test_public_form_shows_only_visible_fields_and_no_internal_data(self):
        resp = self.fetch()
        self.assertEqual(resp.status_code, 200, resp.data)
        data = resp.data['data']
        keys = [f['key'] for f in data['form']['fields']]
        self.assertEqual(keys, ['full_name', 'email', 'phone', 'resume'])
        self.assertEqual(data['position'], 'Sales Executive')
        self.assertNotIn('visible', data['form']['fields'][0])
        body = json.dumps(resp.data, default=str)
        for secret in ('app.admin@test.com', 'submission_count', 'created_by'):
            self.assertNotIn(secret, body)

    def test_unknown_company_or_token_or_disabled_module_is_not_available(self):
        self.assertEqual(self.fetch(company='NOPECO').status_code, 404)
        self.assertEqual(APIClient().get(reverse('public-application', kwargs={
            'company': TEST_COMPANY_CODE, 'token': 'x' * 32})).status_code, 404)

        client = Client.objects.get(company_code=TEST_COMPANY_CODE)
        modules = list(client.enabled_modules)
        Client.objects.filter(pk=client.pk).update(enabled_modules=[m for m in modules if m != 'recruitment'])
        TenantClientCacheService.invalidate(client.schema_name)
        try:
            self.assertEqual(self.fetch().status_code, 404)
        finally:
            Client.objects.filter(pk=client.pk).update(enabled_modules=modules)
            TenantClientCacheService.invalidate(client.schema_name)
        self.assertEqual(self.fetch().status_code, 200)

    def test_token_is_scoped_to_its_company(self):
        # A valid token under another (unknown) Company ID finds nothing: the link is
        # only ever looked up inside the schema of the company named in the URL.
        self.assertEqual(self.fetch(company='OTHERCO').status_code, 404)

    def test_inactive_expired_and_full_links(self):
        self.link.is_active = False
        self.link.save()
        self.assertEqual(self.fetch().status_code, 410)
        self.link.is_active = True
        self.link.expires_at = timezone.now() - timedelta(minutes=1)
        self.link.save()
        resp = self.fetch()
        self.assertEqual(resp.status_code, 410)
        self.assertEqual(resp.data['data']['code'], 'link_expired')
        self.link.expires_at = None
        self.link.max_submissions = 1
        self.link.submission_count = 1
        self.link.save()
        self.assertEqual(self.fetch().status_code, 410)


class SubmissionTests(ApplicationBase):
    def test_submission_creates_pending_candidate_and_notifies_after_commit(self):
        with mock.patch(ACK_TASK) as ack, mock.patch(HR_EMAIL_TASK) as hr_email:
            with self.captureOnCommitCallbacks(execute=False) as callbacks:
                resp = self.submit(resume=SimpleUploadedFile('My CV.pdf', PDF, content_type='application/pdf'))
            self.assertEqual(resp.status_code, 200, resp.data)
            # Nothing is sent before the transaction commits.
            self.assertFalse(Notification.objects.filter(notification_type='candidate_applied').exists())
            ack.assert_not_called()
            # "Commit": run the deferred callbacks (and the email hooks they register).
            with self.captureOnCommitCallbacks(execute=True):
                for callback in callbacks:
                    callback()
        cand = Candidate.objects.get(email='asha.rao@apply.test')
        self.assertEqual((cand.status, cand.source, cand.branch, cand.position_applied),
                         (Candidate.STATUS_PENDING, Candidate.SOURCE_PUBLIC_LINK, self.north, 'Sales Executive'))
        app = cand.application
        self.assertEqual(app.form_version, self.form.current_version)
        self.assertEqual(app.resume_name, 'My CV.pdf')
        self.assertNotIn('My CV', app.resume.name)
        self.link.refresh_from_db()
        self.assertEqual(self.link.submission_count, 1)
        self.assertTrue(CandidateLog.objects.filter(candidate=cand, title='Applied through application link').exists())

        notified = set(Notification.objects.filter(notification_type='candidate_applied')
                       .values_list('user__email', flat=True))
        self.assertIn('app.north@test.com', notified)
        self.assertIn('app.admin@test.com', notified)
        self.assertNotIn('app.south@test.com', notified)
        ack.assert_called_once()
        self.assertEqual(ack.call_args.kwargs['args'], [connection.schema_name, cand.pk])
        self.assertTrue(hr_email.called)
        # The acknowledgement goes through the shared candidate-email helper with the seeded
        # template (the test database has no SMTP, so the attempt itself is what is checked).
        from apps.accounts.models import EmailTemplate
        from apps.recruitment.views import _send_candidate_email
        self.assertEqual(EmailTemplate.objects.filter(
            name__in=['candidate_application_received', 'candidate_application_hr'], is_active=True).count(), 2)
        _send_candidate_email(cand, 'candidate_application_received', actor=None)
        self.assertTrue(CandidateEmail.objects.filter(candidate=cand,
                                                      template_used='candidate_application_received').exists())

    def test_mandatory_and_format_validation(self):
        cases = [
            (self.answers(phone=''), 'phone'),
            (self.answers(email='not-an-email'), 'email'),
            (self.answers(full_name='R2D2'), 'full_name'),
            ({'email': 'x@apply.test', 'phone': '9876543210'}, 'full_name'),
        ]
        for answers, field in cases:
            with self.subTest(field=field):
                resp = self.submit(answers)
                self.assertEqual(resp.status_code, 400, resp.data)
                self.assertEqual(resp.data['data']['field'], field)
        self.assertFalse(Candidate.objects.filter(source=Candidate.SOURCE_PUBLIC_LINK).exists())

    def test_required_resume_and_custom_field_rules(self):
        fields = self.form.fields
        for f in fields:
            if f['key'] == 'resume':
                f['required'] = True
        fields.append({'key': 'shift', 'label': 'Shift', 'type': 'dropdown', 'options': ['Day', 'Night'],
                       'required': True, 'visible': True})
        self.form.fields = fields
        self.form.save()
        svc.publish_form(self.form, self.admin)
        resp = self.submit(self.answers(shift='Day'))
        self.assertEqual(resp.data['data']['field'], 'resume')
        resp = self.submit(self.answers(shift='Evening'), resume=SimpleUploadedFile('cv.pdf', PDF))
        self.assertEqual(resp.data['data']['field'], 'shift')
        resp = self.submit(self.answers(shift='Night'), resume=SimpleUploadedFile('cv.pdf', PDF))
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(Candidate.objects.get(email='asha.rao@apply.test').application.answers['shift'], 'Night')

    def test_multiselect_field(self):
        with self.assertRaises(svc.ApplicationError):
            svc.clean_form_fields(svc.default_form_fields() + [
                {'key': 'skills', 'label': 'Skills', 'type': 'multiselect', 'options': []}])
        self.form.fields = self.form.fields + [{'key': 'skills', 'label': 'Technical skills', 'type': 'multiselect',
                                                'options': ['Java', 'Python', 'React'], 'required': True,
                                                'visible': True}]
        self.form.save()
        svc.publish_form(self.form, self.admin)
        published = next(f for f in self.fetch().data['data']['form']['fields'] if f['key'] == 'skills')
        self.assertEqual((published['type'], published['options']), ('multiselect', ['Java', 'Python', 'React']))

        for bad in ([], None, 'Java', ['Java', 'Cobol'], ['Java', 3]):
            with self.subTest(bad=bad):
                resp = self.submit(self.answers(skills=bad))
                self.assertEqual(resp.status_code, 400, resp.data)
                self.assertEqual(resp.data['data']['field'], 'skills')
        self.assertFalse(Candidate.objects.filter(email='asha.rao@apply.test').exists())

        resp = self.submit(self.answers(skills=['React', 'Java', 'React']))
        self.assertEqual(resp.status_code, 200, resp.data)
        cand = Candidate.objects.get(email='asha.rao@apply.test')
        self.assertEqual(cand.application.answers['skills'], ['Java', 'React'])   # form order, no repeats
        shown = self.api(self.hr_north).get(reverse('candidate-application', args=[cand.pk])).data['data']['answers']
        self.assertIn({'key': 'skills', 'label': 'Technical skills', 'type': 'multiselect', 'value': 'Java, React'},
                      shown)

    def test_resume_type_size_and_content_checks(self):
        bad = [
            SimpleUploadedFile('cv.exe', b'MZ' + b'\x00' * 50),
            SimpleUploadedFile('cv.pdf', b'<html>not a pdf</html>'),
            SimpleUploadedFile('cv.docx', PDF),
            SimpleUploadedFile('cv.docx', b'PK\x03\x04' + b'\x00' * 40),
            SimpleUploadedFile('cv.pdf', b'%PDF-' + b'0' * (svc.RESUME_MAX_BYTES + 1)),
        ]
        for upload in bad:
            with self.subTest(name=upload.name):
                resp = self.submit(resume=upload)
                self.assertEqual(resp.status_code, 400, resp.data)
                self.assertEqual(resp.data['data']['field'], 'resume')
        for i, (name, content) in enumerate((('cv.docx', _docx_bytes()), ('cv.doc', DOC))):
            resp = self.submit(self.answers(email=f'ok{i}@apply.test'), resume=SimpleUploadedFile(name, content))
            self.assertEqual(resp.status_code, 200, resp.data)

    def test_existing_email_gets_identical_response_and_record_is_untouched(self):
        existing = Candidate.objects.create(name='Original Name', email='Asha.Rao@apply.test',
                                            position_applied='Driver', branch=self.south,
                                            status=Candidate.STATUS_REJECTED)
        new = self.submit(self.answers(email='fresh@apply.test'))
        with mock.patch(ACK_TASK) as ack, mock.patch(HR_EMAIL_TASK):
            with self.captureOnCommitCallbacks(execute=True):
                dup = self.submit(self.answers(full_name='Changed Name'))
        ack.assert_not_called()
        self.assertEqual(dup.status_code, new.status_code)
        self.assertEqual(dup.data, new.data)
        existing.refresh_from_db()
        self.assertEqual((existing.name, existing.status, existing.branch, existing.position_applied),
                         ('Original Name', Candidate.STATUS_REJECTED, self.south, 'Driver'))
        self.assertEqual(Candidate.objects.filter(email__iexact='asha.rao@apply.test').count(), 1)
        self.assertFalse(CandidateApplication.objects.filter(candidate=existing).exists())
        self.assertTrue(CandidateLog.objects.filter(candidate=existing,
                                                    title='Applied again through an application link').exists())
        self.assertFalse(CandidateEmail.objects.filter(candidate=existing).exists())
        self.link.refresh_from_db()
        self.assertEqual(self.link.submission_count, 1)

    def test_same_email_submissions_are_serialised_by_a_database_lock(self):
        """While one submission holds the per-email lock, another session cannot take it."""
        resp = self.submit()
        self.assertEqual(resp.status_code, 200)
        # The test transaction is still open, so the first submission's xact lock is still held.
        db = connection.settings_dict
        other = psycopg2.connect(dbname=db['NAME'], user=db['USER'], password=db['PASSWORD'],
                                 host=db['HOST'] or None, port=db['PORT'] or None)
        try:
            with other.cursor() as cur:
                cur.execute('SELECT pg_try_advisory_xact_lock(%s, hashtext(%s))',
                            [svc._EMAIL_LOCK_NAMESPACE, f'{connection.schema_name}:asha.rao@apply.test'])
                self.assertFalse(cur.fetchone()[0])
                cur.execute('SELECT pg_try_advisory_xact_lock(%s, hashtext(%s))',
                            [svc._EMAIL_LOCK_NAMESPACE, f'{connection.schema_name}:someone.else@apply.test'])
                self.assertTrue(cur.fetchone()[0])
        finally:
            other.rollback()
            other.close()
        # The next submission for the address is recognised as existing, not duplicated.
        self.submit()
        self.assertEqual(Candidate.objects.filter(email='asha.rao@apply.test').count(), 1)

    def test_submission_limit_is_enforced(self):
        self.link.max_submissions = 1
        self.link.save()
        self.assertEqual(self.submit().status_code, 200)
        form = APIClient().get(self.public_url())
        self.assertEqual(form.status_code, 410)

    def test_link_closing_mid_submission_rolls_back(self):
        form = self.fetch().data['data']
        ApplicationLink.objects.filter(pk=self.link.pk).update(max_submissions=0)
        resp = APIClient().post(self.public_url(), {
            'answers': json.dumps(self.answers()), 'form_version': form['form']['version'],
            'fill_token': form['fill_token']}, format='multipart')
        self.assertEqual(resp.status_code, 410)
        self.assertFalse(Candidate.objects.filter(email='asha.rao@apply.test').exists())

    def test_form_updated_while_filling_returns_new_form(self):
        old = self.fetch().data['data']
        self.form.fields = self.form.fields + [{'key': 'city', 'label': 'City', 'type': 'text', 'visible': True}]
        self.form.save()
        svc.publish_form(self.form, self.admin)
        resp = APIClient().post(self.public_url(), {
            'answers': json.dumps(self.answers()), 'form_version': old['form']['version'],
            'fill_token': old['fill_token']}, format='multipart')
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.data['data']['code'], 'form_updated')
        self.assertEqual(resp.data['data']['form']['form']['version'], 2)
        self.assertFalse(Candidate.objects.filter(email='asha.rao@apply.test').exists())

    def test_honeypot_and_forged_token_store_nothing(self):
        resp = self.submit(extra={'website': 'http://spam.example'})
        self.assertEqual(resp.status_code, 200)
        resp = self.submit(fill_token='forged')
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.data['data']['code'], 'form_expired')
        self.assertFalse(Candidate.objects.filter(email='asha.rao@apply.test').exists())

    @override_settings(PUBLIC_APPLICATION_MIN_FILL_SECONDS=60)
    def test_too_fast_submission_is_silently_dropped(self):
        resp = self.submit()
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Candidate.objects.filter(email='asha.rao@apply.test').exists())


class LinkAndAccessTests(ApplicationBase):
    def test_branch_user_links_are_forced_to_and_scoped_by_own_branch(self):
        cl = self.api(self.hr_south)
        resp = cl.post(reverse('application-link-list'),
                       {'form': self.form.pk, 'position': 'Driver', 'branch': self.north.pk}, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['data']['branch'], self.south.pk)
        self.assertTrue(resp.data['data']['url_path'].startswith(f'/apply/{TEST_COMPANY_CODE}/'))
        ids = [link['id'] for link in cl.get(reverse('application-link-list')).data['data']['results']]
        self.assertNotIn(self.link.pk, ids)
        self.assertEqual(cl.patch(reverse('application-link-detail', args=[self.link.pk]),
                                  {'is_active': False}, format='json').status_code, 404)
        admin_ids = [link['id'] for link in
                     self.api(self.admin).get(reverse('application-link-list')).data['data']['results']]
        self.assertIn(self.link.pk, admin_ids)

    def test_link_validation_and_unpublished_form(self):
        cl = self.api(self.admin)
        draft = ApplicationForm.objects.create(name='Draft', fields=svc.default_form_fields())
        self.assertEqual(cl.post(reverse('application-link-list'), {'form': draft.pk, 'position': 'Driver'},
                                 format='json').status_code, 400)
        past = (timezone.now() - timedelta(days=1)).isoformat()
        resp = cl.post(reverse('application-link-list'),
                       {'form': self.form.pk, 'position': 'Driver', 'expires_at': past}, format='json')
        self.assertEqual(resp.data['data']['field'], 'expires_at')
        resp = cl.patch(reverse('application-link-detail', args=[self.link.pk]), {'is_active': False}, format='json')
        self.assertEqual(resp.data['data']['status'], 'inactive')

    def test_application_and_resume_only_for_users_who_can_open_the_candidate(self):
        self.submit(self.answers(current_location='Pune'),
                    resume=SimpleUploadedFile('cv.pdf', PDF, content_type='application/pdf'))
        cand = Candidate.objects.get(email='asha.rao@apply.test')
        north = self.api(self.hr_north)
        resp = north.get(reverse('candidate-application', args=[cand.pk]))
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['data']['form_version'], 1)
        self.assertTrue(resp.data['data']['has_resume'])
        file_resp = north.get(reverse('candidate-application-resume', args=[cand.pk]))
        self.assertEqual(file_resp.status_code, 200)
        self.assertEqual(file_resp['Content-Type'], 'application/pdf')
        self.assertEqual(file_resp['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(file_resp.content, PDF)

        south = self.api(self.hr_south)
        self.assertEqual(south.get(reverse('candidate-application', args=[cand.pk])).status_code, 404)
        self.assertEqual(south.get(reverse('candidate-application-resume', args=[cand.pk])).status_code, 404)
        self.assertEqual(self.api(self.employee).get(
            reverse('candidate-application-resume', args=[cand.pk])).status_code, 403)

    def test_list_shows_and_filters_source(self):
        self.submit()
        Candidate.objects.create(name='Hand Added', email='hand@apply.test', position_applied='Driver',
                                 source=Candidate.SOURCE_MANUAL)
        cl = self.api(self.admin)
        resp = cl.get(reverse('candidate-list-create'), {'source': 'public_link', 'page_size': 50})
        emails = {r['email']: r for r in resp.data['data']['results']}
        self.assertEqual(set(emails), {'asha.rao@apply.test'})
        self.assertEqual(emails['asha.rao@apply.test']['source_display'], 'Application link')


class SourceTests(ApplicationBase):
    def test_hr_and_referral_creation_record_their_source(self):
        resp = self.api(self.admin).post(reverse('candidate-list-create'), {
            'name': 'Manual Person', 'email': 'manual@apply.test', 'position_applied': 'Driver',
            'branch': self.north.pk}, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(Candidate.objects.get(email='manual@apply.test').source, Candidate.SOURCE_MANUAL)
        resp = self.api(self.employee).post(reverse('referral-list-create'), {
            'name': 'Referred Person', 'email': 'referred@apply.test', 'position_applied': 'Driver'}, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(Candidate.objects.get(email='referred@apply.test').source, Candidate.SOURCE_REFERRAL)

    def test_backfill_labels_only_identifiable_sources(self):
        import importlib
        from django.apps import apps as global_apps
        from apps.accounts.models import AuditLog
        migration = importlib.import_module('apps.recruitment.migrations.0016_public_applications')

        referral = Candidate.objects.create(name='R', email='r@bf.test', position_applied='X', referral_by=self.employee)
        manual = Candidate.objects.create(name='M', email='m@bf.test', position_applied='X', added_by=self.admin)
        CandidateLog.objects.create(candidate=manual, title='Added to interview list')
        bulk = [Candidate.objects.create(name=f'B{i}', email=f'b{i}@bf.test', position_applied='X',
                                         added_by=self.hr_north) for i in range(2)]
        AuditLog.objects.create(user=self.hr_north, action='bulk_candidate_import', module='recruitment',
                                changes={'created': 2})
        # A bulk entry whose count does not match is left alone rather than guessed.
        odd = Candidate.objects.create(name='O', email='o@bf.test', position_applied='X', added_by=self.hr_south)
        AuditLog.objects.create(user=self.hr_south, action='bulk_candidate_import', module='recruitment',
                                changes={'created': 5})
        unknown = Candidate.objects.create(name='U', email='u@bf.test', position_applied='X')

        migration.backfill_source(global_apps, None)
        got = {c.email: c.source for c in Candidate.objects.filter(email__endswith='@bf.test')}
        self.assertEqual(got[referral.email], 'referral')
        self.assertEqual(got[manual.email], 'manual')
        self.assertEqual({got[b.email] for b in bulk}, {'bulk_import'})
        self.assertEqual(got[odd.email], '')
        self.assertEqual(got[unknown.email], '')
