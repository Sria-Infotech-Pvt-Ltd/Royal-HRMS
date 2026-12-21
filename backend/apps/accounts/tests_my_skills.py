"""My Profile → Skills & Certificates: an employee adds skills one by one, each with an optional certificate.

Adding and removing follow the profile self-edit permission (employees.edit_own_profile), so this person holds it;
tests_employee_skills covers an employee without it (read-only)."""
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import EmployeeSkill


def _pdf(name='certificate.pdf'):
    return SimpleUploadedFile(name, b'%PDF-1.4\n' + b'0' * 4096, content_type='application/pdf')


class MySkillsTests(TestCase):
    def setUp(self):
        cache.clear()
        self_editor = make_role('skills_self_editor', permission_codenames=['employees.edit_own_profile'])
        self.employee = make_user('skills.employee@test.com', role=self_editor, employee_id='EMPSK001')
        self.other = make_user('skills.other@test.com', role=self_editor, employee_id='EMPSK002')
        self.client = APIClient()
        self.client.force_authenticate(user=self.employee)
        self.url = reverse('my-skills')

    def _add(self, name, certificate=None):
        payload = {'skill_name': name, **({'certificate': certificate} if certificate else {})}
        return self.client.post(self.url, payload, format='multipart')

    def _listed(self):
        return [row['skill_name'] for row in self.client.get(self.url).json()['data']['results']]

    def test_adds_a_skill_without_a_certificate(self):
        response = self._add('  Tally ERP  ')
        self.assertEqual(response.status_code, 201, response.json())
        self.assertEqual(response.json()['data']['skill_name'], 'Tally ERP')
        self.assertIsNone(response.json()['data']['certificate_url'])
        self.assertEqual(self._listed(), ['Tally ERP'])

    def test_adds_skills_one_by_one_each_with_its_own_certificate(self):
        self.assertEqual(self._add('Python', _pdf('python.pdf')).status_code, 201)
        self.assertEqual(self._add('Forklift operation', _pdf('forklift.pdf')).status_code, 201)
        rows = self.client.get(self.url).json()['data']['results']
        self.assertEqual([(row['skill_name'], row['certificate_name']) for row in rows],
                         [('Python', 'python.pdf'), ('Forklift operation', 'forklift.pdf')])
        self.assertTrue(all(row['certificate_url'] for row in rows))

    def test_the_skill_name_is_required_and_listed_once(self):
        self.assertEqual(self._add('   ').json()['message'], 'skill_name: Enter the skill name.')
        self._add('Python')
        response = self._add('python')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['message'], 'skill_name: This skill is already on your profile.')

    def test_a_certificate_follows_the_document_rules(self):
        fake = SimpleUploadedFile('certificate.pdf', b'MZ not really a pdf', content_type='application/pdf')
        self.assertEqual(self._add('Python', fake).status_code, 400)
        exe = SimpleUploadedFile('tool.exe', b'MZ' + b'0' * 100, content_type='application/x-msdownload')
        self.assertEqual(self._add('Python', exe).json()['message'], 'certificate: Only PDF, JPG, and PNG files are allowed.')
        self.assertFalse(EmployeeSkill.objects.exists())

    def test_removes_only_their_own_skill(self):
        mine = self._add('Python').json()['data']['id']
        theirs = EmployeeSkill.objects.create(employee=self.other, skill_text='Welding')
        self.assertEqual(self.client.delete(reverse('my-skill-detail', args=[theirs.id])).status_code, 404)
        self.assertEqual(self.client.delete(reverse('my-skill-detail', args=[mine])).status_code, 200)
        self.assertEqual(self._listed(), [])
        self.assertTrue(EmployeeSkill.objects.filter(id=theirs.id).exists())

    def test_never_lists_or_opens_someone_elses_skills(self):
        theirs = EmployeeSkill.objects.create(employee=self.other, skill_text='Welding')
        self.assertEqual(self._listed(), [])
        self.assertEqual(self.client.get(reverse('my-skill-certificate', args=[theirs.id])).status_code, 404)

    def test_needs_sign_in(self):
        self.client.force_authenticate(user=None)
        self.assertIn(self.client.get(self.url).status_code, (401, 403))
