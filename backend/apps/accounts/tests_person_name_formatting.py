"""People's names are saved as "Ravi Kumar" whichever way they come in (core/person_names.py), names that must match a
document are left alone, and format_person_names fixes names already saved, with an audit entry per record."""
from io import StringIO

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, EmergencyContact, EmployeeProfile, FamilyMember, User
from apps.branch.models import Branch, City, State
from apps.recruitment.models import Candidate


class NamesFormattedOnSaveTests(TestCase):

    def setUp(self):
        self.user = make_user('ravi.kumar@example.com', full_name='RAVI KUMAR')

    def test_employee_name_is_saved_with_capital_then_small_letters(self):
        self.user.refresh_from_db()
        self.assertEqual(self.user.full_name, 'Ravi Kumar')
        self.user.full_name = 'anita   rao'
        self.user.save()
        self.user.refresh_from_db()
        self.assertEqual(self.user.full_name, 'Anita Rao')

    def test_family_and_emergency_contact_names_are_formatted(self):
        member = FamilyMember.objects.create(employee=self.user, name='SITA DEVI', relationship='mother')
        contact = EmergencyContact.objects.create(employee=self.user, name='gopal rao')
        member.refresh_from_db()
        contact.refresh_from_db()
        self.assertEqual(member.name, 'Sita Devi')
        self.assertEqual(contact.name, 'Gopal Rao')

    def test_profile_names_are_formatted_but_document_names_are_kept_exactly(self):
        profile, _ = EmployeeProfile.objects.get_or_create(user=self.user)
        profile.father_name = 'SURESH KUMAR'
        profile.name_as_per_aadhar = 'RAVI KUMAR'
        profile.account_holder_name = 'RAVI KUMAR'
        profile.save()
        profile.refresh_from_db()
        self.assertEqual(profile.father_name, 'Suresh Kumar')
        self.assertEqual(profile.name_as_per_aadhar, 'RAVI KUMAR')
        self.assertEqual(profile.account_holder_name, 'RAVI KUMAR')

    def test_a_save_limited_to_other_fields_does_not_touch_the_name(self):
        User.objects.filter(pk=self.user.pk).update(full_name='ANITA RAO')  # an old, unformatted row
        self.user.refresh_from_db()
        self.user.save(update_fields=['updated_at'])
        self.assertEqual(User.objects.get(pk=self.user.pk).full_name, 'ANITA RAO')
        self.assertEqual(self.user.full_name, 'ANITA RAO')


class FormatPersonNamesCommandTests(TestCase):

    def setUp(self):
        self.user = make_user('anita.rao@example.com', full_name='Anita Rao')
        self.member = FamilyMember.objects.create(employee=self.user, name='Sita Devi', relationship='mother')
        # Rows saved before names were formatted (queryset update skips the save hook).
        User.objects.filter(pk=self.user.pk).update(full_name='ANITA RAO')
        FamilyMember.objects.filter(pk=self.member.pk).update(name='sita devi')

    def _run(self, *args):
        out = StringIO()
        call_command('format_person_names', *args, stdout=out)
        return out.getvalue()

    def test_dry_run_counts_and_writes_nothing(self):
        output = self._run()
        self.assertIn('Would update (dry run): 2 record(s).', output)
        self.assertNotIn('ANITA', output)  # counts only, never the names
        self.assertEqual(User.objects.get(pk=self.user.pk).full_name, 'ANITA RAO')
        self.assertFalse(AuditLog.objects.filter(action='person_name_formatted').exists())

    def test_apply_formats_saved_names_and_audits_before_and_after(self):
        self.assertIn('Updated: 2 record(s).', self._run('--apply'))
        self.assertEqual(User.objects.get(pk=self.user.pk).full_name, 'Anita Rao')
        self.assertEqual(FamilyMember.objects.get(pk=self.member.pk).name, 'Sita Devi')
        log = AuditLog.objects.get(action='person_name_formatted', object_id=str(self.user.pk))
        self.assertIsNone(log.user)
        self.assertEqual(log.module, 'employees')
        self.assertEqual(log.changes, {'model': 'accounts.User', 'before': {'full_name': 'ANITA RAO'},
                                       'after': {'full_name': 'Anita Rao'}})
        self.assertIn('Updated: 0 record(s).', self._run('--apply'))  # running it again changes nothing


class CandidateImportFormatsNamesTests(TestCase):

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        role = make_role('recruiter_names', permission_codenames=['recruitment.create'])
        self.client.force_authenticate(user=make_user('recruiter@example.com', role=role))
        state, _ = State.objects.get_or_create(code='TG', defaults={'name': 'Telangana'})
        city, _ = City.objects.get_or_create(name='Hyderabad', state=state)
        Branch.objects.create(branch_code='BRN1', branch_name='Names Test Branch', state=state, city=city)

    def test_imported_candidate_names_are_formatted(self):
        csv = ('name,email,position,branch\n'
               'PRIYA SHARMA,priya@example.com,Analyst,Names Test Branch\n').encode()
        upload = SimpleUploadedFile('candidates.csv', csv, content_type='text/csv')
        resp = self.client.post(reverse('candidate-bulk-import'), {'file': upload}, format='multipart')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(Candidate.objects.get(email='priya@example.com').name, 'Priya Sharma')
