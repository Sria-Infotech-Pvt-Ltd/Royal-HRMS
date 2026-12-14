"""Training & Learning — backend tests."""
from __future__ import annotations

import datetime
import io
import re
import zipfile
from unittest import mock

from django.core.cache import cache
from django.core.files.storage import InMemoryStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.conf import settings
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.accounts.tests import _login
from apps.assessments.models import Assessment, AssessmentItem, AssessmentSection, CandidateAssignment
from apps.assessments.scoring import score_answers, section_weighted_score
from apps.notifications.models import Notification
from apps.training import services, storage as tstorage, validation
from apps.training.models import (
    TrainingAssessmentAttempt, TrainingAssignment, TrainingCourse, TrainingMaterial, TrainingMaterialProgress,
)
from apps.training.tasks import send_deadline_notifications

ALL = ['training.view', 'training.create', 'training.edit', 'training.delete', 'training.assign',
       'training.view_all_progress', 'training.manage_assessments', 'training.view_reports']

PDF = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n'
MP4 = b'\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom' + b'\x00' * 64


def ooxml(folder: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('[Content_Types].xml', '<Types/>')
        z.writestr(f'{folder}/document.xml', '<x/>')
    return buf.getvalue()


def png() -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (4, 4), 'red').save(buf, 'PNG')
    return buf.getvalue()


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.storage = InMemoryStorage(base_url='/media/')
        for model, field in ((TrainingMaterial, 'document_file'), (TrainingMaterial, 'video_file'),
                             (TrainingCourse, 'thumbnail')):
            p = mock.patch.object(model._meta.get_field(field), 'storage', self.storage)
            p.start()
            self.addCleanup(p.stop)
        hr_role = make_role('tr_hr', permission_codenames=ALL)
        mgr_role = make_role('tr_mgr', can_manage_team=True, permission_codenames=['training.view'])
        emp_role = make_role('tr_emp')
        kw = {'onboarding_status': 'complete'}
        self.hr = make_user('tr.hr@test.com', role=hr_role, full_name='North HR', branch='North', employee_id='TH', **kw)
        self.hr_south = make_user('tr.hrs@test.com', role=hr_role, full_name='South HR', branch='South',
                                  employee_id='THS', **kw)
        self.mgr = make_user('tr.mgr@test.com', role=mgr_role, full_name='Mgr', branch='North', employee_id='TM', **kw)
        self.emp = make_user('tr.emp@test.com', role=emp_role, full_name='Asha', branch='North', department='Sales',
                             employee_id='TE1', reporting_manager=self.mgr, **kw)
        self.emp2 = make_user('tr.emp2@test.com', role=emp_role, full_name='Ravi', branch='North', department='Ops',
                              employee_id='TE2', **kw)
        self.south = make_user('tr.emp3@test.com', role=emp_role, full_name='Kiran', branch='South',
                               department='Sales', employee_id='TE3', **kw)
        self.course = TrainingCourse.objects.create(title='Safety Basics', created_by=self.hr)

    def api(self, user):
        cl = APIClient(HTTP_ORIGIN=settings.FRONTEND_URL)       # requests come from the app's own pages
        _login(cl, user.email)
        return cl

    def doc(self, course=None, **kw):
        kw.setdefault('min_view_seconds', 0)
        return TrainingMaterial.objects.create(course=course or self.course, title='Handbook', order=1,
                                               material_type='document', file_format='pdf',
                                               document_file=SimpleUploadedFile('h.pdf', PDF), **kw)

    def video(self, course=None, **kw):
        kw.setdefault('duration_seconds', 100)
        return TrainingMaterial.objects.create(course=course or self.course, title='Intro video', order=2,
                                               material_type='video', file_format='mp4',
                                               video_file=SimpleUploadedFile('v.mp4', MP4), **kw)

    def assessment(self, max_attempts=2, pass_percentage=60):
        a = Assessment.objects.create(title='Safety quiz', pass_percentage=pass_percentage, max_attempts=max_attempts)
        self.q = [AssessmentItem.objects.create(assessment=a, item_type='quiz', title=f'Q{n}', question=f'Q{n}?',
                                                option_a='A', option_b='B', option_c='C', correct_option='a', order=n)
                  for n in range(3)]
        return a

    def assign(self, employee=None, course=None, **kw):
        return services.assign_course(course or self.course, [employee or self.emp], assigned_by=self.hr, **kw)


# ── Courses ───────────────────────────────────────────────────────────────────

class CourseTests(Base):
    def test_create_edit_and_permissions(self):
        url = reverse('training-courses')
        self.assertEqual(self.api(self.emp).post(url, {'title': 'X'}, format='json').status_code, 403)
        self.assertEqual(self.api(self.hr).post(url, {'title': ' '}, format='json').status_code, 400)
        resp = self.api(self.hr).post(url, {'title': 'Fire drill', 'category': 'Safety', 'is_mandatory': True,
                                            'duration_minutes': 45, 'start_date': '2026-12-01',
                                            'deadline': '2026-12-31'}, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        cid = resp.data['data']['id']
        bad = self.api(self.hr).patch(reverse('training-course-detail', args=[cid]), {'deadline': '2026-11-01'},
                                      format='json')
        self.assertEqual(bad.status_code, 400)
        ok = self.api(self.hr).patch(reverse('training-course-detail', args=[cid]),
                                     {'title': 'Fire drill 2026', 'is_active': False}, format='json')
        self.assertEqual(ok.status_code, 200, ok.data)
        self.assertFalse(TrainingCourse.objects.get(pk=cid).is_active)
        self.assertTrue(AuditLog.objects.filter(action='training_course_created').exists())
        self.assertEqual(self.api(self.emp).get(url).status_code, 403)

    def test_delete_archives_when_history_exists(self):
        empty = TrainingCourse.objects.create(title='Draft')
        self.assertFalse(self.api(self.hr).delete(reverse('training-course-detail', args=[empty.pk]))
                         .data['data']['archived'])
        self.assertFalse(TrainingCourse.objects.filter(pk=empty.pk).exists())
        self.assign()
        resp = self.api(self.hr).delete(reverse('training-course-detail', args=[self.course.pk]))
        self.assertTrue(resp.data['data']['archived'])
        self.course.refresh_from_db()
        self.assertIsNotNone(self.course.archived_at)
        self.assertEqual(TrainingAssignment.objects.count(), 1)              # history kept

    def test_link_assessment_requires_mcq_and_permission(self):
        a = self.assessment()
        empty = Assessment.objects.create(title='Empty')
        url = reverse('training-course-detail', args=[self.course.pk])
        self.assertEqual(self.api(self.hr).patch(url, {'assessment': str(empty.pk)}, format='json').status_code, 400)
        self.assertEqual(self.api(self.hr).patch(url, {'assessment': str(a.pk)}, format='json').status_code, 200)
        self.course.refresh_from_db()
        self.assertEqual(self.course.assessment_id, a.pk)
        opts = self.api(self.hr).get(reverse('training-assessment-options')).data['data']
        self.assertEqual([o['id'] for o in opts if o['eligible']], [str(a.pk)])
        # Ineligible ones are listed with the reason instead of being left out.
        by_id = {o['id']: o for o in opts}
        self.assertIn('No multiple-choice questions', by_id[str(empty.pk)]['reason'])
        Assessment.objects.filter(pk=empty.pk).update(is_active=False)
        opts = self.api(self.hr).get(reverse('training-assessment-options')).data['data']
        self.assertIn('Inactive', {o['id']: o for o in opts}[str(empty.pk)]['reason'])
        self.assertEqual(self.api(self.emp).get(reverse('training-assessment-options')).status_code, 403)
        # No record limit: every assessment is returned (no paging), linkable ones included.
        made = Assessment.objects.bulk_create([Assessment(title=f'Bulk {n:02d}') for n in range(55)])
        AssessmentItem.objects.bulk_create([AssessmentItem(assessment=x, item_type='quiz', title='Q', question='Q?',
                                                           option_a='A', option_b='B', correct_option='a', order=1)
                                            for x in made])
        opts = self.api(self.hr).get(reverse('training-assessment-options')).data['data']
        self.assertEqual(len(opts), Assessment.objects.count())
        self.assertEqual(sum(1 for o in opts if o['eligible']), 56)

    def test_assessment_delete_keeps_history_and_links(self):
        admin = make_user('tr.asadmin@test.com', role=make_role('tr_asadmin', permission_codenames=[
            'assessments.delete', 'assessments.view']), full_name='Assess Admin', onboarding_status='complete')
        url = lambda x: reverse('assessment-detail', args=[x.pk])           # noqa: E731
        # Linked to a training course → refused, nothing removed.
        linked = self.assessment()
        TrainingCourse.objects.filter(pk=self.course.pk).update(assessment=linked)
        resp = self.api(admin).delete(url(linked))
        self.assertEqual(resp.status_code, 409)
        self.assertIn('Safety Basics', resp.data['message'])
        self.assertTrue(Assessment.objects.filter(pk=linked.pk).exists())
        # Completed result → refused, the result stays.
        done = Assessment.objects.create(title='Done')
        CandidateAssignment.objects.create(employee=self.emp, assessment=done, status=CandidateAssignment.STATUS_COMPLETE)
        resp = self.api(admin).delete(url(done))
        self.assertEqual(resp.status_code, 409)
        self.assertIn('1 completed result', resp.data['message'])
        self.assertEqual(CandidateAssignment.objects.filter(assessment=done).count(), 1)
        # Default onboarding assessment → refused.
        default = Assessment.objects.create(title='Default', is_default=True)
        self.assertEqual(self.api(admin).delete(url(default)).status_code, 409)
        # Still-active assignment → the existing refusal.
        active = Assessment.objects.create(title='Active')
        CandidateAssignment.objects.create(employee=self.emp, assessment=active)
        self.assertIn('active candidate assignments', self.api(admin).delete(url(active)).data['message'])
        # Unused → deleted; without the permission → 403.
        unused = Assessment.objects.create(title='Unused')
        self.assertEqual(self.api(self.emp).delete(url(unused)).status_code, 403)
        self.assertEqual(self.api(admin).delete(url(unused)).status_code, 200)
        self.assertFalse(Assessment.objects.filter(pk=unused.pk).exists())


# ── Materials & files ─────────────────────────────────────────────────────────

class MaterialTests(Base):
    def upload(self, name, data, kind='document', user=None, **extra):
        if kind == 'video':
            extra.setdefault('duration_seconds', 120)                   # tracked videos need their length
        return self.api(user or self.hr).post(
            reverse('training-materials', args=[self.course.pk]),
            {'material_type': kind, 'title': name, 'file': SimpleUploadedFile(name, data), **extra}, format='multipart')

    def test_valid_uploads(self):
        for name, data, kind, fmt in (('a.pdf', PDF, 'document', 'pdf'), ('s.pptx', ooxml('ppt'), 'document', 'pptx'),
                                      ('w.docx', ooxml('word'), 'document', 'docx'), ('v.mp4', MP4, 'video', 'mp4')):
            with self.subTest(name=name):
                resp = self.upload(name, data, kind)
                self.assertEqual(resp.status_code, 201, resp.data)
                self.assertEqual(resp.data['data']['file_format'], fmt)
        self.assertEqual(list(self.course.materials.values_list('order', flat=True)), [1, 2, 3, 4])

    def test_content_and_type_checks(self):
        cases = [('fake.pdf', b'MZ\x90\x00 not a pdf', 'document'), ('a.exe', PDF, 'document'),
                 ('s.pptx', ooxml('word'), 'document'), ('broken.pdf', b'%PDF-1.4 no end', 'document'),
                 ('v.mp4', PDF, 'video'), ('v.avi', MP4, 'video'), ('empty.pdf', b'', 'document')]
        for name, data, kind in cases:
            with self.subTest(name=name):
                self.assertEqual(self.upload(name, data, kind).status_code, 400)
        self.assertFalse(self.course.materials.exists())
        self.assertEqual(self.upload('a.pdf', PDF, user=self.emp).status_code, 403)

    def test_size_limit(self):
        with mock.patch.object(validation, 'DOC_MAX_BYTES', 10):
            self.assertEqual(self.upload('a.pdf', PDF).status_code, 400)

    def test_thumbnail(self):
        url = reverse('training-course-thumbnail', args=[self.course.pk])
        bad = self.api(self.hr).post(url, {'thumbnail': SimpleUploadedFile('t.png', b'not png')}, format='multipart')
        self.assertEqual(bad.status_code, 400)
        ok = self.api(self.hr).post(url, {'thumbnail': SimpleUploadedFile('t.png', png())}, format='multipart')
        self.assertEqual(ok.status_code, 200, ok.data)
        file_url = reverse('training-course-thumbnail-file', args=[self.course.pk])
        self.assertEqual(self.api(self.emp2).get(file_url).status_code, 404)        # not assigned
        self.assign()
        self.assertEqual(self.api(self.emp).get(file_url).status_code, 200)

    def test_external_links(self):
        url = reverse('training-materials', args=[self.course.pk])
        good = {
            'https://www.youtube.com/watch?v=dQw4w9WgXcQ': ('youtube', 'dQw4w9WgXcQ'),
            'https://youtu.be/dQw4w9WgXcQ?t=5': ('youtube', 'dQw4w9WgXcQ'),
            'https://www.youtube.com/embed/dQw4w9WgXcQ': ('youtube', 'dQw4w9WgXcQ'),
            'https://vimeo.com/123456': ('vimeo', '123456'),
            'https://cdn.example.com/media/intro.mp4': ('direct', ''),
        }
        for link, (provider, vid) in good.items():
            with self.subTest(link=link):
                parsed = validation.parse_external_video(link)
                self.assertEqual((parsed['provider'], parsed['embed_id']), (provider, vid))
        bad = ['http://www.youtube.com/watch?v=dQw4w9WgXcQ', 'javascript:alert(1)', 'https://localhost/v.mp4',
               'https://10.0.0.5/v.mp4', 'https://192.168.1.2/a.mp4', 'https://user:pw@example.com/a.mp4',
               'https://example.com:8443/a.mp4', 'https://example.com/page.html', 'https://intranet.local/a.mp4',
               'https://www.youtube.com/watch?v=short', 'file:///etc/passwd', 'https://[::1]/a.mp4']
        for link in bad:
            with self.subTest(link=link):
                with self.assertRaises(validation.TrainingValidationError):
                    validation.parse_external_video(link)
        resp = self.api(self.hr).post(url, {'material_type': 'external_video', 'title': 'Talk', 'duration_seconds': 212,
                                            'external_url': 'https://youtu.be/dQw4w9WgXcQ'}, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertTrue(resp.data['data']['is_tracked'])

    def test_remove_keeps_history_and_reorder(self):
        d, v = self.doc(), self.video()
        self.assign()
        a = TrainingAssignment.objects.get()
        services.record_open(a, d)
        self.assertEqual(self.api(self.hr).delete(reverse('training-material-detail', args=[d.pk])).status_code, 200)
        d.refresh_from_db()
        self.assertTrue(d.is_archived)                                    # had progress -> archived
        self.assertTrue(TrainingMaterialProgress.objects.filter(material=d).exists())
        self.api(self.hr).delete(reverse('training-material-detail', args=[v.pk]))
        self.assertFalse(TrainingMaterial.objects.filter(pk=v.pk).exists())   # no progress -> deleted
        m1, m2 = self.doc(), self.video()
        url = reverse('training-materials-reorder', args=[self.course.pk])
        self.assertEqual(self.api(self.hr).post(url, {'order': [str(m2.pk)]}, format='json').status_code, 400)
        self.assertEqual(self.api(self.hr).post(url, {'order': [str(m2.pk), str(m1.pk)]}, format='json')
                         .status_code, 200)
        m1.refresh_from_db()
        m2.refresh_from_db()
        self.assertEqual((m2.order, m1.order), (1, 2))


# ── Assignment ────────────────────────────────────────────────────────────────

class AssignmentTests(Base):
    def post(self, user, body):
        return self.api(user).post(reverse('training-assign', args=[self.course.pk]), body, format='json')

    def test_individual_department_branch_all_without_duplicates(self):
        r = self.post(self.hr, {'employee_ids': [str(self.emp.pk)], 'due_date': '2026-12-31'})
        self.assertEqual(r.data['data'], {'assigned': 1, 'already_assigned': 0})
        self.assertEqual(Notification.objects.filter(user=self.emp, title='Training Assigned').count(), 1)
        r = self.post(self.hr, {'departments': ['sales']})                 # Asha (dup) — Kiran is South
        self.assertEqual(r.data['data'], {'assigned': 0, 'already_assigned': 1})
        r = self.post(self.hr, {'branches': ['North']})
        self.assertEqual(r.data['data']['assigned'], 3)                     # Ravi, Mgr, North HR
        r = self.post(self.hr, {'all': True})
        self.assertEqual(r.data['data']['assigned'], 0)
        self.assertFalse(TrainingAssignment.objects.filter(employee=self.south).exists())
        self.assertEqual(Notification.objects.filter(user=self.emp, title='Training Assigned').count(), 1)

    def test_scope_and_permissions(self):
        self.assertEqual(self.post(self.hr, {'employee_ids': [str(self.south.pk)]}).status_code, 403)
        self.assertEqual(self.post(self.emp, {'employee_ids': [str(self.emp2.pk)]}).status_code, 403)
        self.assertEqual(self.post(self.hr, {}).status_code, 400)
        self.assertEqual(self.post(self.hr_south, {'all': True}).data['data']['assigned'], 2)   # South only
        self.assertEqual(self.post(self.hr, {'employee_ids': [str(self.emp.pk)], 'due_date': '2020-01-01'})
                         .status_code, 400)
        picker = self.api(self.hr).get(reverse('training-employee-picker')).data['data']
        self.assertNotIn(str(self.south.pk), {e['id'] for e in picker['employees']})
        self.assertEqual(picker['branches'], ['North'])

    def test_inactive_course_cannot_be_assigned(self):
        self.course.is_active = False
        self.course.save()
        self.assertEqual(self.post(self.hr, {'all': True}).status_code, 400)

    def test_unassign_only_before_start(self):
        self.assign()
        a = TrainingAssignment.objects.get()
        url = reverse('training-assignment-delete', args=[a.pk])
        services.record_open(a, self.doc())
        self.assertEqual(self.api(self.hr).delete(url).status_code, 409)
        TrainingMaterialProgress.objects.all().delete()
        TrainingAssignment.objects.filter(pk=a.pk).update(status='assigned')
        self.assertEqual(self.api(self.hr_south).delete(url).status_code, 404)       # other branch
        self.assertEqual(self.api(self.hr).delete(url).status_code, 200)


class AssignTabExistingAssignmentTests(Base):
    """Assign tab: the picker marks who already has the course (with its status), the preview counts
    eligible / already assigned / new for every mode without creating anything, and re-assigning
    never touches an existing assignment's progress, attempts, score, status or due date."""

    def picker(self, user, **params):
        params.setdefault('course', str(self.course.pk))
        return self.api(user).get(reverse('training-employee-picker'), params)

    def preview(self, user, body):
        return self.api(user).post(reverse('training-assign-preview', args=[self.course.pk]), body, format='json')

    def rows(self, resp):
        return {e['id']: e for e in resp.data['data']['employees']}

    def test_picker_marks_existing_assignments_with_their_status(self):
        self.assign(self.emp)
        self.assign(self.emp2)
        self.assign(self.mgr)
        TrainingAssignment.objects.filter(employee=self.emp2).update(status=TrainingAssignment.STATUS_COMPLETED)
        TrainingAssignment.objects.filter(employee=self.mgr).update(
            status=TrainingAssignment.STATUS_ASSIGNED, due_date=timezone.localdate() - datetime.timedelta(days=1))
        r = self.picker(self.hr)
        self.assertEqual(r.status_code, 200)
        rows = self.rows(r)
        self.assertEqual(rows[str(self.emp.pk)]['assignment']['status'], 'assigned')
        self.assertEqual(rows[str(self.emp2.pk)]['assignment']['status'], 'completed')
        self.assertEqual(rows[str(self.mgr.pk)]['assignment']['status'], 'overdue')
        self.assertIsNone(rows[str(self.hr.pk)]['assignment'])               # North HR: not assigned
        data = r.data['data']
        self.assertEqual(data['eligible_total'], 4)                           # North: HR, Mgr, Asha, Ravi
        self.assertEqual(data['already_assigned_total'], 3)

    def test_picker_reports_in_progress_and_failed(self):
        self.assign(self.emp)
        self.assign(self.emp2)
        TrainingAssignment.objects.filter(employee=self.emp).update(status=TrainingAssignment.STATUS_IN_PROGRESS)
        TrainingAssignment.objects.filter(employee=self.emp2).update(status=TrainingAssignment.STATUS_FAILED)
        rows = self.rows(self.picker(self.hr))
        self.assertEqual(rows[str(self.emp.pk)]['assignment']['status'], 'in_progress')
        self.assertEqual(rows[str(self.emp2.pk)]['assignment']['status'], 'failed')

    def test_picker_counts_only_this_course(self):
        other = TrainingCourse.objects.create(title='Other course', created_by=self.hr)
        self.assign(self.emp, course=other)
        r = self.picker(self.hr)
        self.assertIsNone(self.rows(r)[str(self.emp.pk)]['assignment'])
        self.assertEqual(r.data['data']['already_assigned_total'], 0)

    def test_picker_without_course_is_unchanged_and_bad_course_is_404(self):
        self.assign(self.emp)
        r = self.api(self.hr).get(reverse('training-employee-picker'))
        self.assertNotIn('assignment', r.data['data']['employees'][0])
        self.assertNotIn('already_assigned_total', r.data['data'])
        self.assertEqual(self.picker(self.hr, course='not-a-uuid').status_code, 404)
        self.assertEqual(self.picker(self.hr, course='00000000-0000-0000-0000-000000000000').status_code, 404)

    def test_picker_limit_reports_total_and_search_reaches_beyond_it(self):
        with mock.patch('apps.training.views.PICKER_LIMIT', 2):
            data = self.picker(self.hr).data['data']
            self.assertEqual(len(data['employees']), 2)
            self.assertEqual((data['total'], data['limit']), (4, 2))
            shown = {e['id'] for e in data['employees']}
            hidden = [u for u in (self.hr, self.mgr, self.emp, self.emp2) if str(u.pk) not in shown]
            found = self.picker(self.hr, search=hidden[0].employee_id).data['data']['employees']
            self.assertEqual([e['id'] for e in found], [str(hidden[0].pk)])
        # ...and an employee found by search can be assigned.
        r = self.api(self.hr).post(reverse('training-assign', args=[self.course.pk]),
                                   {'employee_ids': [str(hidden[0].pk)]}, format='json')
        self.assertEqual(r.data['data'], {'assigned': 1, 'already_assigned': 0})

    def test_preview_counts_every_mode_and_creates_nothing(self):
        self.assign(self.emp)                                                   # Asha (North, Sales)
        before_notes = Notification.objects.count()
        r = self.preview(self.hr, {'employee_ids': [str(self.emp.pk), str(self.emp2.pk)]})
        self.assertEqual(r.data['data'], {'eligible': 2, 'already_assigned': 1, 'new': 1})
        r = self.preview(self.hr, {'departments': ['sales']})                  # Kiran (South) is out of scope
        self.assertEqual(r.data['data'], {'eligible': 1, 'already_assigned': 1, 'new': 0})
        r = self.preview(self.hr, {'departments': ['Sales', 'ops'], 'branches': ['North']})   # overlap counted once
        self.assertEqual(r.data['data'], {'eligible': 4, 'already_assigned': 1, 'new': 3})
        r = self.preview(self.hr, {'all': True})
        self.assertEqual(r.data['data'], {'eligible': 4, 'already_assigned': 1, 'new': 3})
        self.assertEqual(TrainingAssignment.objects.count(), 1)
        self.assertEqual(Notification.objects.count(), before_notes)

    def test_preview_matches_the_real_assignment(self):
        self.assign(self.emp)
        body = {'branches': ['North']}
        p = self.preview(self.hr, body).data['data']
        r = self.api(self.hr).post(reverse('training-assign', args=[self.course.pk]), body, format='json').data['data']
        self.assertEqual((p['new'], p['already_assigned']), (r['assigned'], r['already_assigned']))
        self.assertEqual(self.preview(self.hr, body).data['data']['new'], 0)  # nothing new is left

    def test_preview_permissions_and_validation(self):
        self.assertEqual(self.preview(self.emp, {'all': True}).status_code, 403)
        self.assertEqual(self.preview(self.hr, {'employee_ids': [str(self.south.pk)]}).status_code, 403)
        self.assertEqual(self.preview(self.hr, {}).status_code, 400)
        self.assertEqual(self.api(self.emp).get(reverse('training-employee-picker'),
                                                {'course': str(self.course.pk)}).status_code, 403)

    def test_branch_scope_for_branch_hr_branch_admin_and_system_admin(self):
        self.assign(self.south)
        # Branch HR (training perms only) — own branch.
        self.assertEqual(self.preview(self.hr_south, {'all': True}).data['data'],
                         {'eligible': 2, 'already_assigned': 1, 'new': 1})
        self.assertEqual(set(self.rows(self.picker(self.hr_south))), {str(self.hr_south.pk), str(self.south.pk)})
        # Branch Admin (settings.edit, branch-restricted) — still own branch only.
        ba_role = make_role('tr_branch_admin', permission_codenames=ALL + ['settings.edit'])
        ba_role.can_manage_branch = True
        ba_role.save()
        ba = make_user('tr.ba@test.com', role=ba_role, full_name='Branch Admin', branch='South',
                       employee_id='TBA', onboarding_status='complete')
        self.assertEqual(self.preview(ba, {'all': True}).data['data'],
                         {'eligible': 3, 'already_assigned': 1, 'new': 2})
        self.assertNotIn(str(self.emp.pk), self.rows(self.picker(ba)))
        self.assertEqual(self.preview(ba, {'employee_ids': [str(self.emp.pk)]}).status_code, 403)
        # System Admin (settings.edit) — every branch.
        sa_role = make_role('tr_system_admin', permission_codenames=ALL + ['settings.edit'])
        sa = make_user('tr.sa@test.com', role=sa_role, full_name='System Admin', branch='North',
                       employee_id='TSA', onboarding_status='complete')
        data = self.preview(sa, {'all': True}).data['data']
        self.assertEqual((data['already_assigned'], data['eligible']),
                         (1, len(self.rows(self.picker(sa)))))
        self.assertIn(str(self.south.pk), self.rows(self.picker(sa)))

    def test_reassigning_keeps_progress_attempts_score_status_and_due_date(self):
        due = timezone.localdate() + datetime.timedelta(days=10)
        self.assign(self.emp, due_date=due)
        a = TrainingAssignment.objects.get(employee=self.emp)
        services.record_open(a, self.doc())
        TrainingAssignment.objects.filter(pk=a.pk).update(
            status=TrainingAssignment.STATUS_IN_PROGRESS, attempts_used=1, best_score_percent=40,
            assessment_passed=False)
        before = TrainingAssignment.objects.values().get(pk=a.pk)
        progress_before = list(TrainingMaterialProgress.objects.filter(assignment=a).values())
        notes = Notification.objects.filter(user=self.emp).count()
        new_due = (timezone.localdate() + datetime.timedelta(days=30)).isoformat()
        for body in ({'employee_ids': [str(self.emp.pk)]}, {'departments': ['Sales']},
                     {'branches': ['North']}, {'all': True}):
            r = self.api(self.hr).post(reverse('training-assign', args=[self.course.pk]),
                                       {**body, 'due_date': new_due}, format='json')
            self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(TrainingAssignment.objects.filter(employee=self.emp, course=self.course).count(), 1)
        self.assertEqual(TrainingAssignment.objects.values().get(pk=a.pk), before)
        self.assertEqual(list(TrainingMaterialProgress.objects.filter(assignment=a).values()), progress_before)
        self.assertEqual(Notification.objects.filter(user=self.emp).count(), notes)
        self.assertEqual(self.rows(self.picker(self.hr))[str(self.emp.pk)]['assignment']['status'], 'in_progress')


class NewJoinerTests(Base):
    def setUp(self):
        super().setUp()
        self.course.auto_assign_new_joiners = True
        self.course.new_joiner_deadline_days = 14
        self.course.new_joiner_branches = ['North']
        self.course.save()

    def onboard(self, user):
        user.onboarding_status = 'complete'
        with self.captureOnCommitCallbacks(execute=True):
            user.save(update_fields=['onboarding_status'])

    def joiner(self, email, branch='North', dept='Sales'):
        return make_user(email, role=make_role('tr_emp'), full_name='New', branch=branch, department=dept,
                         onboarding_status='submitted')

    def test_assigned_on_onboarding_completion_once(self):
        u = self.joiner('tr.new1@test.com')
        self.onboard(u)
        a = TrainingAssignment.objects.get(employee=u)
        self.assertEqual((a.source, a.due_date), ('onboarding', timezone.localdate() + datetime.timedelta(days=14)))
        self.onboard(u)                                                    # saving again: no duplicate
        self.assertEqual(TrainingAssignment.objects.filter(employee=u).count(), 1)

    def test_filters_and_no_retroactive_assignment(self):
        self.onboard(self.joiner('tr.new2@test.com', branch='South'))
        with self.captureOnCommitCallbacks(execute=True):
            self.emp.full_name = 'Asha K'
            self.emp.save()                                                # already complete employee
        self.assertFalse(TrainingAssignment.objects.exists())

    def test_module_disabled(self):
        u = self.joiner('tr.new3@test.com')
        with mock.patch('apps.tenants.access.module_enabled', return_value=False):
            self.onboard(u)
        self.assertFalse(TrainingAssignment.objects.exists())


# ── Employee learning ─────────────────────────────────────────────────────────

class LearningTests(Base):
    def setUp(self):
        super().setUp()
        self.d, self.v = self.doc(min_view_seconds=30), self.video()
        self.assign()
        self.a = TrainingAssignment.objects.get(employee=self.emp)

    def act(self, material, action, body=None, user=None):
        return self.api(user or self.emp).post(
            reverse('training-my-material', args=[self.a.pk, material.pk, action]), body or {}, format='json')

    def test_only_own_assignments_and_files(self):
        self.assertEqual(len(self.api(self.emp).get(reverse('training-my')).data['data']), 1)
        self.assertEqual(self.api(self.emp2).get(reverse('training-my')).data['data'], [])
        self.assertEqual(self.api(self.emp2).get(reverse('training-my-detail', args=[self.a.pk])).status_code, 404)
        self.assertEqual(self.act(self.d, 'open', user=self.emp2).status_code, 404)
        file_url = reverse('training-material-file', args=[self.d.pk])
        self.assertEqual(self.api(self.emp2).get(file_url).status_code, 404)
        resp = self.api(self.emp).get(file_url)
        self.assertEqual((resp.status_code, resp['Content-Type']), (200, 'application/pdf'))
        self.assertEqual(resp['Cache-Control'], 'private, no-store')
        vid = self.api(self.emp).get(reverse('training-material-video', args=[self.v.pk]))
        self.assertEqual((vid.status_code, vid.data['data']['url']), (200, None))    # local storage: stream
        ranged = self.api(self.emp).get(reverse('training-material-file', args=[self.v.pk]), HTTP_RANGE='bytes=0-9')
        self.assertEqual((ranged.status_code, len(ranged.content)), (206, 10))
        detail = self.api(self.emp).get(reverse('training-my-detail', args=[self.a.pk])).data['data']
        self.assertNotIn('document_file', str(detail))

    def test_opening_does_not_complete(self):
        self.act(self.d, 'open')
        self.act(self.v, 'open')
        self.a.refresh_from_db()
        self.assertEqual(self.a.status, 'in_progress')
        self.assertFalse(TrainingMaterialProgress.objects.filter(completed_at__isnull=False).exists())

    def test_document_needs_open_and_minimum_time(self):
        self.assertEqual(self.act(self.d, 'confirm').status_code, 400)           # not opened
        self.act(self.d, 'open')
        self.assertEqual(self.act(self.d, 'confirm').status_code, 400)           # too soon
        TrainingMaterialProgress.objects.filter(material=self.d).update(
            opened_at=timezone.now() - datetime.timedelta(seconds=31))
        resp = self.act(self.d, 'confirm')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['data']['material']['progress']['completion_method'], 'read')

    def test_video_watch_tracking_cannot_be_skipped(self):
        t0 = timezone.now()
        with mock.patch('apps.training.services.timezone.now', return_value=t0):
            self.act(self.v, 'progress', {'position': 0, 'duration': 5})          # HR set 100 s; 5 ignored
        with mock.patch('apps.training.services.timezone.now', return_value=t0 + datetime.timedelta(seconds=10)):
            self.act(self.v, 'progress', {'position': 99})                        # skipped ahead
        p = TrainingMaterialProgress.objects.get(material=self.v)
        self.assertLessEqual(p.watched_seconds, 15)                                # only real elapsed time counts
        self.assertIsNone(p.completed_at)
        with mock.patch('apps.training.services.timezone.now', return_value=t0 + datetime.timedelta(seconds=11)):
            self.act(self.v, 'progress', {'position': 100})                        # jumping to the end again
        p.refresh_from_db()
        self.assertIsNone(p.completed_at)
        self.assertEqual(self.act(self.v, 'confirm').status_code, 400)            # tracked: no manual shortcut
        start = t0 + datetime.timedelta(seconds=20)
        for step in range(0, 11):                                                  # watch 0 -> 100 in real time
            with mock.patch('apps.training.services.timezone.now',
                            return_value=start + datetime.timedelta(seconds=10 * step)):
                self.act(self.v, 'progress', {'position': 10 * step})
        p.refresh_from_db()
        self.assertIsNotNone(p.completed_at, p.watched_seconds)
        self.assertEqual(p.completion_method, 'tracked')

    def test_untracked_video_needs_hr_permission_to_confirm(self):
        vimeo = TrainingMaterial.objects.create(course=self.course, title='Vimeo', order=3,
                                                material_type='external_video', provider='vimeo', embed_id='1',
                                                external_url='https://vimeo.com/1')
        self.act(vimeo, 'open')
        self.assertEqual(self.act(vimeo, 'confirm').status_code, 400)
        self.assertEqual(self.act(vimeo, 'progress', {'position': 5}).status_code, 400)
        vimeo.allow_manual_completion = True
        vimeo.save()
        self.assertEqual(self.act(vimeo, 'confirm').status_code, 200)

    def test_course_completes_without_assessment(self):
        self.v.is_required = False
        self.v.save()
        self.act(self.d, 'open')
        TrainingMaterialProgress.objects.filter(material=self.d).update(
            opened_at=timezone.now() - datetime.timedelta(minutes=5))
        self.act(self.d, 'confirm')
        self.a.refresh_from_db()
        self.assertEqual(self.a.status, 'completed')
        self.assertTrue(Notification.objects.filter(user=self.emp, title='Training Completed').exists())


class AssessmentFlowTests(Base):
    def setUp(self):
        super().setUp()
        self.course.assessment = self.assessment(max_attempts=2)
        self.course.save()
        self.d = self.doc()
        self.assign()
        self.a = TrainingAssignment.objects.get(employee=self.emp)

    def start(self):
        return self.api(self.emp).post(reverse('training-my-assessment', args=[self.a.pk, 'start']), format='json')

    def submit(self, answers):
        return self.api(self.emp).post(reverse('training-my-assessment', args=[self.a.pk, 'submit']),
                                       {'answers': answers}, format='json')

    def finish_materials(self):
        services.record_open(self.a, self.d)
        services.confirm_material(self.a, self.d)

    def answers(self, right):
        return {str(q.id): ('a' if n < right else 'b') for n, q in enumerate(self.q)}

    def test_locked_until_materials_done_and_no_answer_leak(self):
        self.assertEqual(self.start().status_code, 400)
        self.finish_materials()
        resp = self.start()
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(len(resp.data['data']['questions']), 3)
        self.assertNotIn('correct', str(resp.data['data']))
        self.assertEqual(self.start().data['data']['attempt_id'], resp.data['data']['attempt_id'])  # same open attempt

    def test_fail_twice_then_reset_then_pass(self):
        self.finish_materials()
        self.start()
        r = self.submit(self.answers(1))                    # 33% < 60%
        self.assertFalse(r.data['data']['passed'])
        self.a.refresh_from_db()
        self.assertEqual((self.a.status, self.a.attempts_used), ('in_progress', 1))
        self.start()
        self.submit(self.answers(0))
        self.a.refresh_from_db()
        self.assertEqual(self.a.status, 'failed')
        self.assertEqual(self.start().status_code, 409)
        reset = self.api(self.hr).post(reverse('training-assignment-reset', args=[self.a.pk]))
        self.assertEqual(reset.status_code, 200)
        self.start()
        r = self.submit(self.answers(2))                    # 67% >= 60%
        self.assertTrue(r.data['data']['passed'])
        self.a.refresh_from_db()
        self.assertEqual((self.a.status, self.a.best_score_percent), ('completed', 67))
        self.assertEqual(list(TrainingAssessmentAttempt.objects.filter(assignment=self.a)
                              .order_by('attempt_number').values_list('attempt_number', flat=True)), [1, 2, 3])
        self.assertEqual(Notification.objects.filter(user=self.emp, title='Assessment Result').count(), 3)

    def test_optional_retake_after_pass_keeps_completion_and_best_score(self):
        self.finish_materials()
        self.start()
        self.submit(self.answers(3))                              # 100%: passed on attempt 1 of 2
        self.a.refresh_from_db()
        self.assertEqual(self.a.status, 'completed')
        state = services.assessment_state(self.a)
        self.assertEqual((state['can_retake'], state['attempts_left']), (True, 1))
        self.assertEqual(self.start().status_code, 200)
        r = self.submit(self.answers(0))                          # retake scores 0%
        self.assertFalse(r.data['data']['passed'])
        self.a.refresh_from_db()
        self.assertEqual((self.a.status, self.a.assessment_passed, self.a.best_score_percent),
                         ('completed', True, 100))                # pass and best score kept
        self.assertFalse(services.assessment_state(self.a)['can_attempt'])
        self.assertEqual(self.start().status_code, 409)           # attempt limit (2) reached
        self.assertIn('best score is 100%',
                      Notification.objects.filter(user=self.emp, title='Assessment Result').first().message)

    def test_retake_raises_best_score(self):
        self.finish_materials()
        self.start()
        self.submit(self.answers(2))                              # 67%: passed
        self.start()
        self.submit(self.answers(3))                              # retake 100%
        self.a.refresh_from_db()
        self.assertEqual((self.a.status, self.a.best_score_percent), ('completed', 100))

    def test_unlimited_attempts_allow_two_retakes_after_pass(self):
        self.course.assessment.max_attempts = 0                   # 0 = unlimited
        self.course.assessment.save()
        self.finish_materials()
        self.start()
        self.submit(self.answers(2))                              # passed
        for _ in range(2):
            self.assertEqual(self.start().status_code, 200)
            self.submit(self.answers(1))
        self.assertEqual(self.start().status_code, 409)           # capped at 2 retakes
        self.a.refresh_from_db()
        self.assertEqual((self.a.status, self.a.assessment_passed), ('completed', True))

    def test_does_not_touch_onboarding_assessment_gate(self):
        status_before = type(self.emp).objects.get(pk=self.emp.pk).assessment_status
        self.finish_materials()
        self.start()
        self.submit(self.answers(3))
        self.assertFalse(CandidateAssignment.objects.exists())
        self.assertEqual(type(self.emp).objects.get(pk=self.emp.pk).assessment_status, status_before)

    def test_time_limit(self):
        self.course.assessment.time_limit_mins = 1
        self.course.assessment.save()
        self.finish_materials()
        self.start()
        TrainingAssessmentAttempt.objects.update(started_at=timezone.now() - datetime.timedelta(minutes=5))
        r = self.submit(self.answers(3))
        self.assertFalse(r.data['data']['passed'])


class ScoringTests(Base):
    def test_matches_assessment_engine(self):
        a = self.assessment()
        sec = AssessmentSection.objects.create(assessment=a, title='S', score=10)
        AssessmentItem.objects.filter(pk__in=[self.q[0].pk, self.q[1].pk]).update(section=sec)
        r = score_answers(a, {str(self.q[0].id): 'a', str(self.q[1].id): 'b', str(self.q[2].id): 'a'})
        # section: 1 of 2 right -> 5 of 10; unsectioned item right -> 1 of 1
        self.assertEqual((r['score'], r['max_score'], r['percentage']), (6, 11, 55))
        self.assertEqual(section_weighted_score([sec], [{'id': self.q[0].id, 'section_id': sec.id},
                                                        {'id': self.q[1].id, 'section_id': sec.id}],
                                                {self.q[0].id}), (5, 10))


# ── Reporting & access ────────────────────────────────────────────────────────

class ReportTests(Base):
    def setUp(self):
        super().setUp()
        self.assign(self.emp, due_date=timezone.localdate() - datetime.timedelta(days=1))   # overdue
        self.assign(self.emp2)
        self.assign(self.south)

    def test_branch_scope_filters_and_csv(self):
        rows = self.api(self.hr).get(reverse('training-reports')).data['data']
        self.assertEqual({r['employee']['name'] for r in rows}, {'Asha', 'Ravi'})
        rows = self.api(self.hr_south).get(reverse('training-reports')).data['data']
        self.assertEqual({r['employee']['name'] for r in rows}, {'Kiran'})
        overdue = self.api(self.hr).get(reverse('training-reports'), {'status': 'overdue'}).data['data']
        self.assertEqual([r['employee']['name'] for r in overdue], ['Asha'])
        dept = self.api(self.hr).get(reverse('training-reports'), {'department': 'Ops'}).data['data']
        self.assertEqual([r['employee']['name'] for r in dept], ['Ravi'])
        csv_resp = self.api(self.hr).get(reverse('training-reports'), {'export': 'csv'})
        self.assertEqual(csv_resp['Content-Type'], 'text/csv')
        self.assertIn(b'Safety Basics', csv_resp.content)
        self.assertNotIn(b'Kiran', csv_resp.content)
        dash = self.api(self.hr).get(reverse('training-dashboard')).data['data']
        self.assertEqual((dash['assigned'], dash['overdue'], dash['not_started']), (2, 1, 1))

    def test_manager_sees_direct_reports_only_and_employees_nothing(self):
        rows = self.api(self.mgr).get(reverse('training-course-progress', args=[self.course.pk])).data['data']
        self.assertEqual([r['employee']['name'] for r in rows], ['Asha'])
        self.assertEqual(self.api(self.mgr).get(reverse('training-reports')).status_code, 403)
        self.assertEqual(self.api(self.emp).get(reverse('training-course-progress', args=[self.course.pk]))
                         .status_code, 403)
        self.assertEqual(self.api(self.emp).get(reverse('training-dashboard')).status_code, 403)

    def test_module_switched_off(self):
        with mock.patch('apps.tenants.models.Client.has_module', return_value=False):
            resp = self.api(self.hr).get(reverse('training-courses'))
        self.assertEqual(resp.status_code, 403)
        self.assertIn('Training & Learning', resp.json()['message'])


class DeadlineTaskTests(Base):
    def test_reminder_and_overdue_once(self):
        today = timezone.localdate()
        self.assign(self.emp, due_date=today + datetime.timedelta(days=2))
        self.assign(self.emp2, due_date=today - datetime.timedelta(days=1))
        Notification.objects.all().delete()
        self.assertEqual(send_deadline_notifications(today), {'reminded': 1, 'overdue': 1})
        self.assertEqual(send_deadline_notifications(today), {'reminded': 0, 'overdue': 0})
        self.assertEqual(list(Notification.objects.filter(user=self.emp).values_list('title', flat=True)),
                         ['Training Due Soon'])
        self.assertEqual(list(Notification.objects.filter(user=self.emp2).values_list('title', flat=True)),
                         ['Training Overdue'])


# ── Audit fixes (C-1, C-2, C-3, C-4, C-6, C-7, C-10, optional videos) ───────────

class AuditFixTests(Base):
    def setUp(self):
        super().setUp()
        self.t0 = timezone.now()

    def beat(self, a, m, position, at, duration=None):
        with mock.patch('apps.training.services.timezone.now', return_value=self.t0 + datetime.timedelta(seconds=at)):
            return services.record_heartbeat(a, m, position, duration)

    def my_assignment(self):
        self.assign()
        return TrainingAssignment.objects.get(employee=self.emp)

    # C-1 — watched time can't grow faster than real time
    def test_c1_rapid_or_fast_forward_updates_do_not_count(self):
        v = self.video(duration_seconds=100)
        a = self.my_assignment()
        self.beat(a, v, 0, 0)
        p = self.beat(a, v, 50, 0.5)                                 # 0.5 s later: ignored
        self.assertEqual((p.watched_seconds, p.last_position_seconds), (0, 0))
        for n in range(1, 11):                                        # every 3 s, claims 10 s of video
            p = self.beat(a, v, 10 * n, 3 * n)
        self.assertLessEqual(p.watched_seconds, 30 * services.WATCH_RATE_TOLERANCE + 0.01)
        self.assertIsNone(p.completed_at)
        p = self.beat(a, v, float('inf'), 40)                         # junk position
        self.assertTrue(p.last_position_seconds <= 100)

    def test_c1_total_never_exceeds_time_since_opened(self):
        v = self.video(duration_seconds=1000)
        a = self.my_assignment()
        for n in range(0, 61):                                        # 10.5 s of video every 10 s
            p = self.beat(a, v, 10.5 * n, 10 * n)
        self.assertLessEqual(p.watched_seconds, 600 + services.WATCH_TIME_SLACK_SECONDS)

    def test_c1_normal_viewing_still_completes(self):
        v = self.video(duration_seconds=60)
        a = self.my_assignment()
        for n in range(0, 7):
            p = self.beat(a, v, 10 * n, 10 * n)
        self.assertIsNotNone(p.completed_at)

    # C-2 — the browser's video length is ignored; HR must enter it
    def test_c2_browser_duration_ignored(self):
        v = TrainingMaterial.objects.create(course=self.course, title='Old video', order=5, material_type='video',
                                            file_format='mp4', video_file=SimpleUploadedFile('o.mp4', MP4))
        a = self.my_assignment()
        self.beat(a, v, 0, 0, duration=10)
        p = self.beat(a, v, 10, 10, duration=10)
        self.assertIsNone(p.duration_seconds)
        self.assertIsNone(p.completed_at)

    def test_c2_video_length_required_for_tracked_videos(self):
        url = reverse('training-materials', args=[self.course.pk])
        hr = self.api(self.hr)
        r = hr.post(url, {'material_type': 'external_video', 'title': 'YT',
                          'external_url': 'https://youtu.be/dQw4w9WgXcQ'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('duration_seconds', r.data['data'])
        r = hr.post(url, {'material_type': 'video', 'title': 'Up', 'file': SimpleUploadedFile('v.mp4', MP4)},
                    format='multipart')
        self.assertEqual(r.status_code, 400)
        r = hr.post(url, {'material_type': 'external_video', 'title': 'Vimeo',
                          'external_url': 'https://vimeo.com/123'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)                 # not tracked: length optional
        r = hr.post(url, {'material_type': 'external_video', 'title': 'YT', 'duration_seconds': 90,
                          'external_url': 'https://youtu.be/dQw4w9WgXcQ'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        mid = r.data['data']['id']
        r = hr.patch(reverse('training-material-detail', args=[mid]), {'duration_seconds': ''}, format='json')
        self.assertEqual(r.status_code, 400)

    # C-3 — only a failed assessment can be reset
    def test_c3_reset_only_when_failed(self):
        self.course.assessment = self.assessment()
        self.course.save()
        a = self.my_assignment()
        url = reverse('training-assignment-reset', args=[a.pk])
        self.assertEqual(self.api(self.hr).post(url).status_code, 409)                    # assigned
        TrainingAssignment.objects.filter(pk=a.pk).update(status='completed', assessment_passed=True)
        self.assertEqual(self.api(self.hr).post(url).status_code, 409)                    # completed + passed
        a.refresh_from_db()
        self.assertEqual((a.status, a.assessment_passed), ('completed', True))
        TrainingAssignment.objects.filter(pk=a.pk).update(status='failed', assessment_passed=False)
        self.assertEqual(self.api(self.hr).post(url).status_code, 200)

    # C-4 — an assessment without questions is never an automatic pass
    def test_c4_empty_assessment_cannot_be_taken_or_passed(self):
        self.course.assessment = self.assessment()
        self.course.save()
        a = self.my_assignment()
        cl = self.api(self.emp)
        self.assertEqual(cl.post(reverse('training-my-assessment', args=[a.pk, 'start'])).status_code, 200)
        AssessmentItem.objects.filter(assessment=self.course.assessment).delete()          # HR empties it
        r = cl.post(reverse('training-my-assessment', args=[a.pk, 'submit']), {'answers': {}}, format='json')
        self.assertEqual(r.status_code, 409)
        a.refresh_from_db()
        self.assertNotEqual(a.assessment_passed, True)
        self.assertEqual(a.status, 'assigned')
        state = services.assessment_state(a)
        self.assertEqual((state['has_questions'], state['can_attempt']), (False, False))
        self.assertEqual(cl.post(reverse('training-my-assessment', args=[a.pk, 'start'])).status_code, 409)

    # C-6 — CSV values that a spreadsheet would run as formulas are neutralised
    def test_c6_csv_formula_injection(self):
        self.course.title = '=HYPERLINK("http://x","click")'
        self.course.save()
        self.assign()
        content = self.api(self.hr).get(reverse('training-reports'), {'export': 'csv'}).content
        self.assertIn(b"'=HYPERLINK", content)
        self.assertNotIn(b',=HYPERLINK', content)
        from apps.training.views import _csv_safe
        self.assertEqual([_csv_safe(v) for v in ('+1', '-2', '@x', 'ok', 5)], ["'+1", "'-2", "'@x", 'ok', 5])

    # C-7 — a past course deadline is not used as the default due date
    def test_c7_past_course_deadline_not_used_as_due_date(self):
        today = timezone.localdate()
        self.course.deadline = today - datetime.timedelta(days=3)
        self.course.save()
        url = reverse('training-assign', args=[self.course.pk])
        self.api(self.hr).post(url, {'employee_ids': [str(self.emp.pk)]}, format='json')
        self.assertIsNone(TrainingAssignment.objects.get(employee=self.emp).due_date)
        self.course.deadline = today + datetime.timedelta(days=10)
        self.course.save()
        self.api(self.hr).post(url, {'employee_ids': [str(self.emp2.pk)]}, format='json')
        self.assertEqual(TrainingAssignment.objects.get(employee=self.emp2).due_date, self.course.deadline)

    def test_c7_new_joiner_without_days_and_past_deadline(self):
        self.course.auto_assign_new_joiners = True
        self.course.new_joiner_deadline_days = 0
        self.course.deadline = timezone.localdate() - datetime.timedelta(days=1)
        self.course.save()
        u = make_user('tr.new9@test.com', role=make_role('tr_emp'), full_name='New', branch='North',
                      onboarding_status='submitted')
        u.onboarding_status = 'complete'
        with self.captureOnCommitCallbacks(execute=True):
            u.save(update_fields=['onboarding_status'])
        self.assertIsNone(TrainingAssignment.objects.get(employee=u).due_date)

    # C-10 — nothing opens before the course start date
    def test_c10_course_not_open_before_start_date(self):
        self.course.start_date = timezone.localdate() + datetime.timedelta(days=2)
        self.course.assessment = self.assessment()
        self.course.save()
        d = self.doc()
        a = self.my_assignment()
        cl = self.api(self.emp)
        r = cl.post(reverse('training-my-material', args=[a.pk, d.pk, 'open']), format='json')
        self.assertEqual(r.status_code, 409)
        self.assertIn('starts on', r.data['message'])
        self.assertEqual(cl.post(reverse('training-my-assessment', args=[a.pk, 'start'])).status_code, 409)
        detail = cl.get(reverse('training-my-detail', args=[a.pk])).data['data']
        self.assertEqual(detail['starts_on'], self.course.start_date.isoformat())
        self.assertFalse(detail['assessment']['can_attempt'])
        self.course.start_date = timezone.localdate()                                       # starts today: open
        self.course.save()
        self.assertEqual(cl.post(reverse('training-my-material', args=[a.pk, d.pk, 'open']), format='json')
                         .status_code, 200)
        self.assertIsNone(cl.get(reverse('training-my-detail', args=[a.pk])).data['data']['starts_on'])

    # Course setting: video watching optional — the assessment decides completion
    def test_videos_optional_needs_assessment_and_skips_videos(self):
        url = reverse('training-course-detail', args=[self.course.pk])
        r = self.api(self.hr).patch(url, {'videos_optional': True}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('videos_optional', r.data['data'])
        quiz = self.assessment()
        r = self.api(self.hr).patch(url, {'videos_optional': True, 'assessment': str(quiz.pk)}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue(r.data['data']['videos_optional'])
        v, d = self.video(), self.doc()
        a = self.my_assignment()
        cl = self.api(self.emp)
        detail = cl.get(reverse('training-my-detail', args=[a.pk])).data['data']
        required = {m['id']: m['is_required'] for m in detail['materials']}
        self.assertEqual((required[str(v.pk)], required[str(d.pk)]), (False, True))
        self.assertFalse(detail['assessment']['unlocked'])                                 # document still required
        services.record_open(a, d)
        services.confirm_material(a, d)
        self.assertTrue(services.assessment_state(a)['unlocked'])                          # video not watched
        cl.post(reverse('training-my-assessment', args=[a.pk, 'start']))
        cl.post(reverse('training-my-assessment', args=[a.pk, 'submit']),
                {'answers': {str(q.id): 'a' for q in self.q}}, format='json')
        a.refresh_from_db()
        self.assertEqual(a.status, 'completed')
        r = self.api(self.hr).patch(url, {'assessment': ''}, format='json')                 # can't unlink now
        self.assertEqual(r.status_code, 400)

    def test_without_videos_optional_video_blocks_assessment(self):
        self.course.assessment = self.assessment()
        self.course.save()
        self.video()
        a = self.my_assignment()
        self.assertFalse(services.assessment_state(a)['unlocked'])



# ── MinIO storage for newly uploaded training videos ──────────────────────────

def _box(kind: bytes, payload: bytes = b'') -> bytes:
    return (8 + len(payload)).to_bytes(4, 'big') + kind + payload


MDAT_PAYLOAD = bytes(range(256)) * 2                # recognisable media bytes: chunk n starts at n * 128
CHUNKS = 4


def mp4(*, faststart=True, video=b'avc1', audio=b'mp4a', moov=True, table=b'stco', tail=b'') -> bytes:
    """A minimal MP4: ftyp, moov (one track per codec, each with a chunk offset table pointing
    into mdat) and mdat — index first, or at the end like most screen recorders."""
    ftyp = _box(b'ftyp', b'isom\x00\x00\x02\x00isomiso2avc1mp41')
    mdat = _box(b'mdat', MDAT_PAYLOAD)

    def index(media_start):
        def trak(fmt):
            stsd = _box(b'stsd', b'\x00' * 4 + (1).to_bytes(4, 'big') + _box(fmt, b'\x00' * 16))
            width = 4 if table == b'stco' else 8
            offsets = b''.join((media_start + n * 128).to_bytes(width, 'big') for n in range(CHUNKS))
            chunk_table = _box(table, b'\x00' * 4 + CHUNKS.to_bytes(4, 'big') + offsets) if table else b''
            return _box(b'trak', _box(b'mdia', _box(b'minf', _box(b'stbl', stsd + chunk_table))))
        return _box(b'moov', _box(b'mvhd', b'\x00' * 100) + trak(video) + (trak(audio) if audio else b''))

    if not moov:
        return ftyp + mdat + tail
    size = len(index(0))
    if faststart:
        return ftyp + index(len(ftyp) + size + 8) + mdat + tail
    return ftyp + mdat + index(len(ftyp) + 8) + tail


def chunk_bytes(data: bytes) -> list[bytes]:
    """The 16 bytes each chunk offset of the file points at (every table, every track)."""
    found = []
    moov = next((o, n) for k, o, n in validation._mp4_top_boxes(SimpleUploadedFile('x.mp4', data)) if k == b'moov')
    validation._shift_chunk_offsets(data[moov[0]:moov[0] + moov[1]], lambda o: (found.append(o), o)[1])
    return [data[o:o + 16] for o in found]


def hls_probe_available() -> bool:
    from apps.training.hls import probe_available
    return probe_available()


MINIO_SETTINGS = dict(
    TRAINING_VIDEO_STORAGE='minio', TRAINING_MINIO_VIDEO_MAX_MB=500, MINIO_ENDPOINT_URL='http://127.0.0.1:9000',
    MINIO_PUBLIC_URL='https://storage.test', MINIO_TRAINING_BUCKET='royalhrms-training',
    MINIO_ACCESS_KEY='test-access', MINIO_SECRET_KEY='test-secret', MINIO_REGION='us-east-1',
    MINIO_SIGNED_URL_TTL_SECONDS=1800,
)


@override_settings(**MINIO_SETTINGS)
class MinioVideoTests(Base):
    """Internal client mocked (upload / delete); the public client is a real boto3 client, which signs
    locally without any network request — so the signed URL itself is checked."""

    def setUp(self):
        super().setUp()
        self.s3 = mock.MagicMock(name='internal-s3')
        real = tstorage._make_client

        def make(endpoint, access, secret, region):
            return self.s3 if endpoint == MINIO_SETTINGS['MINIO_ENDPOINT_URL'] else real(endpoint, access, secret,
                                                                                         region)
        p = mock.patch.object(tstorage, '_make_client', side_effect=make)
        p.start()
        self.addCleanup(p.stop)
        self.prefix = f'{connection.schema_name}/training/videos/'

    def upload(self, data=None, name='intro.mp4', user=None, client=None):
        return (client or self.api(user or self.hr)).post(
            reverse('training-materials', args=[self.course.pk]),
            {'material_type': 'video', 'title': 'Induction', 'duration_seconds': 120,
             'file': SimpleUploadedFile(name, mp4() if data is None else data)}, format='multipart')

    def minio_video(self, **kw):
        kw.setdefault('duration_seconds', 100)
        return TrainingMaterial.objects.create(course=self.course, title='Induction', order=3, material_type='video',
                                               file_format='mp4', video_object_key=f'{self.prefix}{"a" * 32}.mp4', **kw)

    def source(self, m, user):
        return self.api(user).get(reverse('training-material-video', args=[m.pk]))

    # Upload ──

    def test_upload_goes_to_minio_under_the_company_prefix(self):
        resp = self.upload()
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['data']['video_storage'], 'minio')
        m = TrainingMaterial.objects.get(pk=resp.data['data']['id'])
        self.assertRegex(m.video_object_key, '^' + re.escape(self.prefix) + r'[0-9a-f]{32}\.mp4$')
        self.assertFalse(m.video_file)                                          # nothing on Cloudinary
        self.assertEqual((m.file_format, m.original_name), ('mp4', 'intro.mp4'))
        self.assertNotIn(m.video_object_key, str(resp.data))                    # the key is never exposed
        self.s3.upload_fileobj.assert_called_once()
        args, kwargs = self.s3.upload_fileobj.call_args
        self.assertEqual(args[1:], ('royalhrms-training', m.video_object_key))
        self.assertEqual(kwargs['ExtraArgs']['ContentType'], 'video/mp4')
        self.assertEqual(kwargs['ExtraArgs']['ContentDisposition'], 'inline')
        cfg = kwargs['Config']                                                  # bounded-memory multipart
        self.assertEqual((cfg.multipart_chunksize, cfg.max_concurrency), (16 * 1024 * 1024, 2))
        self.assertFalse(hasattr(args[0], 'decode'))                            # a file object, not bytes
        detail = self.api(self.hr).get(reverse('training-course-detail', args=[self.course.pk])).data['data']
        self.assertEqual(detail['video_upload'],
                         {'max_mb': 500, 'formats': ['mp4'], 'detects_length': hls_probe_available()})

    def test_each_upload_gets_its_own_key(self):
        keys = {TrainingMaterial.objects.get(pk=self.upload().data['data']['id']).video_object_key for _ in range(2)}
        self.assertEqual(len(keys), 2)

    def test_size_limit_is_configurable(self):
        with override_settings(TRAINING_MINIO_VIDEO_MAX_MB=1):
            resp = self.upload(mp4() + b'\x00' * (1024 * 1024))
            self.assertEqual(resp.status_code, 400)
            self.assertIn('1 MB or smaller', resp.data['message'])
            detail = self.api(self.hr).get(reverse('training-course-detail', args=[self.course.pk])).data['data']
            self.assertEqual(detail['video_upload']['max_mb'], 1)
        self.s3.upload_fileobj.assert_not_called()

    def test_invalid_content_and_formats(self):
        cases = [
            ('clip.webm', b'\x1a\x45\xdf\xa3' + b'\x00' * 64, 'Upload an MP4'),
            ('clip.mov', mp4(), 'Upload an MP4'),
            ('fake.mp4', b'MZ\x90\x00 not a video at all', 'not a valid MP4'),
            ('fragmented.mp4', mp4(faststart=False, tail=_box(b'moof', b'\x00' * 8)), 'Fast start'),
            ('no-table.mp4', mp4(faststart=False, table=b''), 'Fast start'),
            ('no-index.mp4', mp4(moov=False), 'damaged'),
            ('hevc.mp4', mp4(video=b'hvc1'), 'H.264'),
            ('silent.mp4', mp4(video=b'mp4v'), 'H.264'),
            ('ac3.mp4', mp4(audio=b'ac-3'), 'AAC'),
            ('broken.mp4', mp4(moov=False)[:-200], 'damaged'),
            ('empty.mp4', b'', 'empty'),
        ]
        for name, data, msg in cases:
            with self.subTest(name=name):
                resp = self.upload(data, name=name)
                self.assertEqual(resp.status_code, 400, resp.data)
                self.assertIn(msg, resp.data['message'])
        self.s3.upload_fileobj.assert_not_called()
        self.assertFalse(TrainingMaterial.objects.exists())

    def stored_bytes(self):
        """Capture what is sent to MinIO (the mocked upload reads the file object it is given)."""
        sent = {}

        def capture(fileobj, bucket, key, **kw):
            sent['data'] = fileobj.read()
            sent['closed_after'] = fileobj
        self.s3.upload_fileobj.side_effect = capture
        return sent

    def test_index_at_the_end_is_moved_to_the_front(self):
        for table in (b'stco', b'co64'):
            with self.subTest(table=table):
                original = mp4(faststart=False, table=table)
                sent = self.stored_bytes()
                resp = self.upload(original)
                self.assertEqual(resp.status_code, 201, resp.data)
                stored = sent['data']
                self.assertEqual(len(stored), len(original))                       # nothing re-encoded or lost
                kinds = [k for k, _o, _n in validation._mp4_top_boxes(SimpleUploadedFile('s.mp4', stored))]
                self.assertEqual(kinds, [b'ftyp', b'moov', b'mdat'])
                self.assertEqual(chunk_bytes(stored), chunk_bytes(original))        # every chunk still found
                self.assertIn(MDAT_PAYLOAD, stored)                                 # media bytes unchanged
                self.assertTrue(validation.validate_minio_video(SimpleUploadedFile('s.mp4', stored)).faststart)
                self.assertTrue(sent['closed_after'].closed)                       # temporary file removed
                m = TrainingMaterial.objects.get(pk=resp.data['data']['id'])
                self.assertEqual(m.file_size, len(original))
                log = AuditLog.objects.filter(action='training_material_added').latest('created_at')
                self.assertTrue(log.changes['optimized_for_streaming'])

    def test_already_streamable_video_is_stored_as_is(self):
        original = mp4()
        sent = self.stored_bytes()
        self.assertEqual(self.upload(original).status_code, 201)
        self.assertEqual(sent['data'], original)
        log = AuditLog.objects.filter(action='training_material_added').latest('created_at')
        self.assertFalse(log.changes['optimized_for_streaming'])

    def test_data_after_the_index_keeps_its_place(self):
        original = mp4(faststart=False, tail=_box(b'free', b'\x07' * 32))
        sent = self.stored_bytes()
        self.assertEqual(self.upload(original).status_code, 201)
        self.assertEqual(sent['data'][-40:], original[-40:])
        self.assertEqual(chunk_bytes(sent['data']), chunk_bytes(original))

    def test_temporary_file_removed_when_storage_fails(self):
        made = []
        real = validation.tempfile.TemporaryFile

        def track(*a, **kw):
            made.append(real(*a, **kw))
            return made[-1]
        self.s3.upload_fileobj.side_effect = RuntimeError('storage down')
        with mock.patch.object(validation.tempfile, 'TemporaryFile', side_effect=track):
            resp = self.upload(mp4(faststart=False))
        self.assertEqual(resp.status_code, 502)
        self.assertEqual(len(made), 1)
        self.assertTrue(made[0].closed)
        self.assertFalse(TrainingMaterial.objects.exists())

    def test_disk_error_while_preparing_is_reported(self):
        with mock.patch.object(validation.tempfile, 'TemporaryFile', side_effect=OSError('No space left on device')):
            resp = self.upload(mp4(faststart=False))
        self.assertEqual(resp.status_code, 503)
        self.assertIn('prepared for streaming', resp.data['message'])
        self.s3.upload_fileobj.assert_not_called()
        self.assertFalse(TrainingMaterial.objects.exists())

    def test_relocation_copies_in_bounded_chunks(self):
        reads = []
        inner = SimpleUploadedFile('big.mp4', mp4(faststart=False))

        class Tracked:                                     # records every read size
            name, size = inner.name, inner.size

            def seek(self, n):
                return inner.seek(n)

            def read(self, n=-1):
                reads.append(n)
                return inner.read(n)
        upload = Tracked()
        with mock.patch.object(validation, '_COPY_CHUNK', 64):
            layout = validation.validate_minio_video(upload)
            reads.clear()
            with validation.faststart_file(upload, layout) as out:
                out.read()
        self.assertTrue(reads)
        self.assertTrue(all(0 < n <= 64 for n in reads), reads)                # never the whole file at once

    def test_video_without_audio_is_accepted(self):
        self.assertEqual(self.upload(mp4(audio=None)).status_code, 201)

    def test_public_schema_is_refused(self):
        with mock.patch.object(tstorage, '_tenant_schema', return_value='public'):
            resp = self.upload()
            with self.assertRaises(tstorage.MinioVideoError):
                tstorage.new_video_key()
        self.assertEqual(resp.status_code, 400)
        self.assertIn('company account', resp.data['message'])
        self.s3.upload_fileobj.assert_not_called()

    def test_failed_upload_does_not_fall_back_to_cloudinary(self):
        self.s3.upload_fileobj.side_effect = RuntimeError('connection reset')
        resp = self.upload()
        self.assertEqual(resp.status_code, 502)
        self.assertIn('could not be uploaded', resp.data['message'])
        self.assertFalse(TrainingMaterial.objects.exists())
        self.assertEqual(self.storage.listdir('')[1], [])                     # nothing sent to Cloudinary
        key = self.s3.upload_fileobj.call_args.args[2]
        self.s3.delete_object.assert_called_once_with(Bucket='royalhrms-training', Key=key)   # leftovers removed

    def test_database_failure_removes_the_uploaded_object(self):
        cl = self.api(self.hr)
        cl.raise_request_exception = False
        with mock.patch('apps.training.views._audit', side_effect=RuntimeError('db down')):
            resp = self.upload(client=cl)
        self.assertEqual(resp.status_code, 500)
        self.assertFalse(TrainingMaterial.objects.exists())                    # rolled back
        key = self.s3.upload_fileobj.call_args.args[2]
        self.s3.delete_object.assert_called_once_with(Bucket='royalhrms-training', Key=key)

    # Playback ──

    def test_signed_url_only_for_allowed_users(self):
        m = self.minio_video()
        self.assign()
        resp = self.source(m, self.emp)
        self.assertEqual(resp.status_code, 200, resp.data)
        url = resp.data['data']['url']
        self.assertTrue(url.startswith(f'https://storage.test/royalhrms-training/{m.video_object_key}?'), url)
        self.assertIn('X-Amz-Expires=1800', url)
        self.assertIn('X-Amz-Signature=', url)
        self.assertEqual((resp.data['data']['expires_in'], resp.data['data']['content_type']), (1800, 'video/mp4'))
        self.assertEqual(resp['Cache-Control'], 'private, no-store')
        self.assertEqual(self.source(m, self.hr).status_code, 200)              # course manager
        for outsider in (self.emp2, self.mgr):                                  # not assigned / view-only
            with self.subTest(user=outsider.email):
                self.assertEqual(self.source(m, outsider).status_code, 404)
        m.refresh_from_db()
        self.assertNotIn('X-Amz', m.video_object_key)                           # links are never stored
        self.s3.get_object.assert_not_called()

    def test_signed_url_lifetime_is_configurable(self):
        m = self.minio_video()
        with override_settings(MINIO_SIGNED_URL_TTL_SECONDS=600):
            resp = self.source(m, self.hr)
        self.assertIn('X-Amz-Expires=600', resp.data['data']['url'])
        self.assertEqual(resp.data['data']['expires_in'], 600)
        first, second = (self.source(m, self.hr).data['data']['url'] for _ in range(2))
        self.assertTrue(first and second)                                       # a fresh link on every request

    def test_minio_video_is_never_streamed_through_the_server(self):
        m = self.minio_video()
        self.assign()
        resp = self.api(self.emp).get(reverse('training-material-file', args=[m.pk]), HTTP_RANGE='bytes=0-9')
        self.assertEqual(resp.status_code, 409)
        self.s3.get_object.assert_not_called()
        self.s3.download_fileobj.assert_not_called()

    def test_archived_material_or_course(self):
        m = self.minio_video()
        self.assign()
        m.is_archived = True
        m.save()
        self.assertEqual(self.source(m, self.emp).status_code, 404)
        m.is_archived = False
        m.save()
        self.course.archived_at = timezone.now()
        self.course.save()
        self.assertEqual(self.source(m, self.emp).status_code, 404)

    def test_other_company_keys_are_never_signed_or_deleted(self):
        m = self.minio_video()
        for key in (f'tenant_other/training/videos/{"b" * 32}.mp4', f'{self.prefix}../../tenant_other/x.mp4',
                    f'{self.prefix}{"b" * 32}.mp4/../../other.mp4', f'{self.prefix}notes.txt'):
            with self.subTest(key=key):
                TrainingMaterial.objects.filter(pk=m.pk).update(video_object_key=key)
                self.assertEqual(self.source(m, self.hr).status_code, 404)
                self.assertFalse(tstorage.delete_video(key))
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.api(self.hr).delete(reverse('training-material-detail', args=[m.pk])).status_code,
                             200)
        self.s3.delete_object.assert_not_called()

    def test_induction_new_joiner_can_watch(self):
        m = self.minio_video()
        TrainingAssignment.objects.create(course=self.course, employee=self.emp2, source='onboarding')
        self.assertEqual(self.source(m, self.emp2).status_code, 200)

    def test_existing_cloudinary_video_still_plays_when_minio_is_on(self):
        old = self.video()                                     # uploaded before MinIO (Cloudinary field)
        self.assign()
        out = self.api(self.emp).get(reverse('training-my-detail', args=[
            TrainingAssignment.objects.get(employee=self.emp).pk])).data['data']
        self.assertEqual({x['id']: x['video_storage'] for x in out['materials']}[str(old.pk)], 'cloudinary')
        resp = self.source(old, self.emp)
        self.assertEqual((resp.status_code, resp.data['data']['url']), (200, None))   # legacy path (no signer here)
        streamed = self.api(self.emp).get(reverse('training-material-file', args=[old.pk]), HTTP_RANGE='bytes=0-9')
        self.assertEqual(streamed.status_code, 206)
        self.s3.upload_fileobj.assert_not_called()

    # Delete ──

    def test_material_object_deleted_only_after_commit(self):
        m = self.minio_video()
        key = m.video_object_key
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            resp = self.api(self.hr).delete(reverse('training-material-detail', args=[m.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(TrainingMaterial.objects.filter(pk=m.pk).exists())
        self.s3.delete_object.assert_not_called()                              # not before commit
        self.assertEqual(len(callbacks), 2)                  # the MP4, then the material's HLS streams
        callbacks[0]()
        self.s3.delete_object.assert_called_once_with(Bucket='royalhrms-training', Key=key)

    def test_failed_database_delete_keeps_the_object(self):
        m = self.minio_video()
        cl = self.api(self.hr)
        cl.raise_request_exception = False
        with self.captureOnCommitCallbacks(execute=True), \
                mock.patch.object(TrainingMaterial, 'delete', side_effect=RuntimeError('db down')):
            resp = cl.delete(reverse('training-material-detail', args=[m.pk]))
        self.assertEqual(resp.status_code, 500)
        self.assertTrue(TrainingMaterial.objects.filter(pk=m.pk).exists())
        self.s3.delete_object.assert_not_called()

    def test_material_with_progress_is_archived_and_object_kept(self):
        m = self.minio_video()
        self.assign()
        a = TrainingAssignment.objects.get(employee=self.emp)
        TrainingMaterialProgress.objects.create(assignment=a, material=m, opened_at=timezone.now())
        with self.captureOnCommitCallbacks(execute=True):
            self.api(self.hr).delete(reverse('training-material-detail', args=[m.pk]))
        m.refresh_from_db()
        self.assertTrue(m.is_archived)
        self.s3.delete_object.assert_not_called()

    def test_course_delete_removes_minio_and_cloudinary_files(self):
        old, new = self.video(), self.minio_video()
        old_name = old.video_file.name
        self.assertTrue(self.storage.exists(old_name))
        with self.captureOnCommitCallbacks(execute=True):
            resp = self.api(self.hr).delete(reverse('training-course-detail', args=[self.course.pk]))
        self.assertEqual(resp.data['data'], {'archived': False})
        self.assertFalse(self.storage.exists(old_name))                        # Cloudinary file, as before
        self.s3.delete_object.assert_called_once_with(Bucket='royalhrms-training', Key=new.video_object_key)

    def test_course_with_history_is_archived_and_objects_kept(self):
        self.minio_video()
        self.assign()
        with self.captureOnCommitCallbacks(execute=True):
            resp = self.api(self.hr).delete(reverse('training-course-detail', args=[self.course.pk]))
        self.assertEqual(resp.data['data'], {'archived': True})
        self.s3.delete_object.assert_not_called()

    def test_failed_storage_delete_after_commit_is_logged_not_raised(self):
        m = self.minio_video()
        self.s3.delete_object.side_effect = RuntimeError('storage down')
        with self.assertLogs('apps.training.storage', level='ERROR') as logs, \
                self.captureOnCommitCallbacks(execute=True):
            resp = self.api(self.hr).delete(reverse('training-material-detail', args=[m.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertIn('manual cleanup', '\n'.join(logs.output))

    def test_unconfigured_storage_fails_clearly(self):
        with override_settings(MINIO_SECRET_KEY=''):
            resp = self.upload()
        self.assertEqual(resp.status_code, 400)
        self.assertIn('not configured', resp.data['message'])
        self.assertFalse(TrainingMaterial.objects.exists())


class UploadOriginTests(Base):
    """CSRF guard on material uploads (cookie-only requests must come from the app's own origin)."""

    def post(self, cl, **headers):
        return cl.post(reverse('training-materials', args=[self.course.pk]),
                       {'material_type': 'document', 'title': 'Policy', 'file': SimpleUploadedFile('p.pdf', PDF)},
                       format='multipart', **headers)

    def bare(self, user=None):
        """Logged in (cookie), but no default Origin header."""
        cl = APIClient()
        _login(cl, (user or self.hr).email)
        return cl

    @override_settings(FRONTEND_URL='https://royalhrms.test', CSRF_TRUSTED_ORIGINS=['https://*.partner.test'],
                       CORS_ALLOWED_ORIGINS=['https://admin.royalhrms.test'])
    def test_cookie_uploads_need_a_trusted_origin(self):
        cl = self.bare()
        allowed = [{'HTTP_ORIGIN': 'https://royalhrms.test'}, {'HTTP_ORIGIN': 'https://ROYALHRMS.test/'},
                   {'HTTP_ORIGIN': 'https://admin.royalhrms.test'}, {'HTTP_ORIGIN': 'https://hr.partner.test'},
                   {'HTTP_REFERER': 'https://royalhrms.test/dashboard/training/1'}]
        for headers in allowed:
            with self.subTest(**headers):
                self.assertEqual(self.post(cl, **headers).status_code, 201)
        refused = [{'HTTP_ORIGIN': 'https://evil.example'}, {'HTTP_ORIGIN': 'https://storage.royalhrms.test'},
                   {'HTTP_ORIGIN': 'http://royalhrms.test'}, {'HTTP_ORIGIN': 'https://royalhrms.test.evil.example'},
                   {'HTTP_ORIGIN': 'https://partner.test'}, {'HTTP_ORIGIN': 'null'},
                   {'HTTP_REFERER': 'https://evil.example/page'}, {}]
        before = TrainingMaterial.objects.count()
        for headers in refused:
            with self.subTest(**headers):
                resp = self.post(cl, **headers)
                self.assertEqual(resp.status_code, 403)
                self.assertIn('Royal HRMS website', resp.data['message'])
        self.assertEqual(TrainingMaterial.objects.count(), before)              # nothing stored

    def test_bearer_requests_are_not_affected(self):
        cl = self.bare()
        token = cl.cookies['royal_access_token'].value
        # Mobile app / Next.js proxy: Authorization header (plus the cookie), no Origin header.
        self.assertEqual(self.post(cl, HTTP_AUTHORIZATION=f'Bearer {token}').status_code, 201)

    def test_permission_check_still_applies(self):
        self.assertEqual(self.post(self.api(self.emp)).status_code, 403)
        resp = self.post(self.api(self.emp))
        self.assertNotIn('Royal HRMS website', resp.data['message'])            # refused for permission


class CloudinaryDefaultVideoTests(Base):
    """Without TRAINING_VIDEO_STORAGE=minio, uploads behave exactly as before."""

    def test_default_flag_keeps_cloudinary_uploads(self):
        self.assertFalse(tstorage.minio_enabled())
        resp = self.api(self.hr).post(reverse('training-materials', args=[self.course.pk]), {
            'material_type': 'video', 'title': 'Old way', 'duration_seconds': 60,
            'file': SimpleUploadedFile('v.webm', b'\x1a\x45\xdf\xa3' + b'\x00' * 64)}, format='multipart')
        self.assertEqual(resp.status_code, 201, resp.data)
        m = TrainingMaterial.objects.get(pk=resp.data['data']['id'])
        self.assertTrue(m.video_file)
        self.assertEqual((m.video_object_key, resp.data['data']['video_storage']), ('', 'cloudinary'))
        detail = self.api(self.hr).get(reverse('training-course-detail', args=[self.course.pk])).data['data']
        self.assertEqual(detail['video_upload'], {'max_mb': 9, 'formats': ['mp4', 'webm']})



# ── "Block Clock-in Until Completion" ─────────────────────────────────────────

class TrainingClockInBlockTests(Base):
    """A mandatory course with block_clock_in blocks clock-in from the day after the
    assignment's due date until the course is completed (assessment passed), the due
    date is extended, or the course is deactivated / archived / unassigned. Clock-out
    always works. Corrections can't get round it; HR overrides need a reason and are
    audited. Past blocked dates stay blocked after the block lifts."""

    def setUp(self):
        super().setUp()
        from apps.hrms.models import REQ_APPROVED, WorkFromHomeRequest
        p = mock.patch('apps.tenants.models.Client.has_module', side_effect=lambda key: True)
        p.start()
        self.addCleanup(p.stop)
        self.today = timezone.localdate()
        self.course.is_mandatory = True
        self.course.block_clock_in = True
        self.course.assessment = self.assessment(max_attempts=2)
        self.course.save()
        self.d = self.doc()
        self.assign(due_date=self.today)
        self.a = TrainingAssignment.objects.get(employee=self.emp)
        for u in (self.emp, self.emp2):          # approved WFH today: a punch needs no office geofence
            WorkFromHomeRequest.objects.create(employee=u, start_date=self.today, end_date=self.today,
                                               latitude=17.385044, longitude=78.486671, status=REQ_APPROVED)
        self.att_hr = make_user('tr.atthr@test.com', employee_id='TAH', full_name='Att HR', branch='North',
                                onboarding_status='complete',
                                role=make_role('tr_att_hr', permission_codenames=[
                                    'attendance.create', 'attendance.edit', 'attendance.view', 'settings.edit']))

    # helpers
    def overdue(self, days=1):
        TrainingAssignment.objects.filter(pk=self.a.pk).update(due_date=self.today - datetime.timedelta(days=days))
        self.a.refresh_from_db()

    def punch(self, user=None, kind='IN', mode='wfh'):
        return self.api(user or self.emp).post(reverse('attendance-punch'), {
            'punch_type': kind, 'attendance_mode': mode, 'latitude': 17.385044, 'longitude': 78.486671},
            format='json')

    def block(self, user=None):
        return self.api(user or self.emp).get(reverse('attendance-today')).data['data']['training_block']

    def windows(self):
        return list(AuditLog.objects.filter(action=services.BLOCK_WINDOW_ACTION, object_id=str(self.emp.pk))
                    .values_list('changes', flat=True))

    def finish_materials(self):
        services.record_open(self.a, self.d)
        services.confirm_material(self.a, self.d)

    def answers(self, right):
        return {str(q.id): ('a' if n < right else 'b') for n, q in enumerate(self.q)}

    def attempt(self, right):
        cl = self.api(self.emp)
        cl.post(reverse('training-my-assessment', args=[self.a.pk, 'start']), format='json')
        return cl.post(reverse('training-my-assessment', args=[self.a.pk, 'submit']),
                       {'answers': self.answers(right)}, format='json')

    # due date
    def test_not_blocked_until_the_due_date_has_passed(self):
        self.assertEqual(self.block(), [])
        self.assertEqual(self.punch().status_code, 200)                       # due today: allowed

    def test_blocked_after_due_date_in_every_mode_with_popup_details(self):
        self.overdue()
        info = self.block()
        self.assertEqual([(b['course_title'], b['reason']) for b in info], [('Safety Basics', 'Not started.')])
        for mode in ('wfh', 'office', 'field', 'client_location'):
            r = self.punch(mode=mode)
            self.assertEqual(r.status_code, 403, (mode, r.data))
            self.assertTrue(r.data['data']['training_blocked'])
            self.assertEqual(r.data['data']['courses'][0]['course_title'], 'Safety Basics')
            self.assertIn('Clock-in is blocked', r.data['message'])
        self.assertEqual(self.api(self.emp).get(reverse('training-my')).status_code, 200)   # still reachable
        self.assertEqual(self.punch(self.emp2).status_code, 200)               # not assigned: unaffected

    def test_no_due_date_optional_course_and_unticked_box_never_block(self):
        TrainingAssignment.objects.filter(pk=self.a.pk).update(due_date=None)
        self.assertEqual(self.block(), [])
        self.overdue()
        TrainingCourse.objects.filter(pk=self.course.pk).update(block_clock_in=False)
        self.assertEqual(self.block(), [])                                     # default for existing courses
        TrainingCourse.objects.filter(pk=self.course.pk).update(block_clock_in=True, is_mandatory=False)
        self.assertEqual(self.block(), [])

    def test_checkbox_rules_and_permissions(self):
        url = reverse('training-course-detail', args=[self.course.pk])
        new = self.api(self.hr).post(reverse('training-courses'), {'title': 'Optional', 'block_clock_in': True},
                                     format='json')
        self.assertEqual(new.status_code, 400)
        self.assertIn('Only a mandatory course', new.data['message'])
        ok = self.api(self.hr).post(reverse('training-courses'),
                                    {'title': 'Fire drill', 'is_mandatory': True, 'block_clock_in': True}, format='json')
        self.assertEqual((ok.status_code, ok.data['data']['block_clock_in']), (201, True))
        plain = self.api(self.hr).post(reverse('training-courses'), {'title': 'Plain', 'is_mandatory': True},
                                       format='json')
        self.assertFalse(plain.data['data']['block_clock_in'])                 # off unless ticked
        self.assertEqual(self.api(self.emp).patch(url, {'block_clock_in': False}, format='json').status_code, 403)
        self.overdue()
        r = self.api(self.hr).patch(url, {'is_mandatory': False}, format='json')  # made optional: stops blocking
        self.assertEqual((r.status_code, r.data['data']['block_clock_in']), (200, False))
        self.assertEqual(self.block(), [])
        self.assertEqual(self.windows()[0]['reason'], 'blocking_turned_off')

    # assessment
    def test_assessment_pending_failed_reset_and_pass(self):
        self.overdue(days=3)
        self.finish_materials()
        self.assertIn('Assessment pending', self.block()[0]['reason'])
        self.attempt(1)
        self.assertIn('not passed yet', self.block()[0]['reason'])
        self.attempt(0)                                                        # attempts used up
        self.a.refresh_from_db()
        self.assertEqual(self.a.status, 'failed')
        self.assertIn('contact HR', self.block()[0]['reason'])
        self.api(self.hr).post(reverse('training-assignment-reset', args=[self.a.pk]))
        self.assertEqual(len(self.block()), 1)                                 # reset alone does not lift it
        self.assertEqual(self.punch().status_code, 403)
        self.attempt(3)                                                        # passed → completed
        self.assertEqual(self.block(), [])
        self.assertEqual(self.punch().status_code, 200)
        w = self.windows()
        self.assertEqual(len(w), 1)
        self.assertEqual((w[0]['from'], w[0]['to'], w[0]['reason']),
                         ((self.today - datetime.timedelta(days=2)).isoformat(), self.today.isoformat(), 'completed'))

    def test_multiple_blocking_courses_all_must_be_completed(self):
        other = TrainingCourse.objects.create(title='Data Privacy', is_mandatory=True, block_clock_in=True,
                                              created_by=self.hr)
        self.doc(course=other)
        services.assign_course(other, [self.emp], assigned_by=self.hr, due_date=self.today)
        TrainingAssignment.objects.filter(employee=self.emp).update(due_date=self.today - datetime.timedelta(days=1))
        self.assertEqual({b['course_title'] for b in self.block()}, {'Safety Basics', 'Data Privacy'})
        self.course.block_clock_in = False                                     # one course stops blocking
        self.api(self.hr).patch(reverse('training-course-detail', args=[self.course.pk]),
                                {'block_clock_in': False}, format='json')
        self.assertEqual([b['course_title'] for b in self.block()], ['Data Privacy'])

    def test_already_clocked_in_can_clock_out(self):
        self.assertEqual(self.punch().status_code, 200)                       # not blocked yet
        self.overdue()
        self.assertEqual(self.punch(kind='OUT').status_code, 200)

    # lifting
    def test_extend_due_date_deactivate_archive_and_unassign_lift_the_block(self):
        self.overdue(days=2)
        url = reverse('training-assignment-extend', args=[self.a.pk])
        new_due = (self.today + datetime.timedelta(days=7)).isoformat()
        self.assertEqual(self.api(self.emp).post(url, {'due_date': new_due, 'reason': 'x'}, format='json').status_code,
                         403)
        self.assertEqual(self.api(self.hr).post(url, {'due_date': new_due}, format='json').status_code, 400)
        past = (self.today - datetime.timedelta(days=1)).isoformat()
        self.assertEqual(self.api(self.hr).post(url, {'due_date': past, 'reason': 'x'}, format='json').status_code, 400)
        r = self.api(self.hr).post(url, {'due_date': new_due, 'reason': 'On leave last week'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.block(), [])
        self.assertEqual(self.windows()[0]['reason'], 'due_date_extended')
        self.assertTrue(AuditLog.objects.filter(action='training_due_date_extended').exists())
        # Deactivate / reactivate / archive, checked on another employee (emp's dates through
        # today are already recorded by the extension, so nothing new is written for emp today).
        services.assign_course(self.course, [self.emp2], assigned_by=self.hr, due_date=self.today)
        TrainingAssignment.objects.filter(employee=self.emp2).update(due_date=self.today - datetime.timedelta(days=2))
        detail = reverse('training-course-detail', args=[self.course.pk])
        self.assertEqual(len(self.block(self.emp2)), 1)
        self.api(self.hr).patch(detail, {'is_active': False}, format='json')
        self.assertEqual(self.block(self.emp2), [])
        self.api(self.hr).patch(detail, {'is_active': True}, format='json')
        self.assertEqual(len(self.block(self.emp2)), 1)                       # blocks again
        archive = TrainingCourse.objects.create(title='Code of Conduct', is_mandatory=True, block_clock_in=True,
                                                created_by=self.hr)
        services.assign_course(archive, [self.south], assigned_by=self.hr, due_date=self.today)
        TrainingAssignment.objects.filter(employee=self.south).update(due_date=self.today - datetime.timedelta(days=1))
        self.assertEqual(len(services.clock_in_block(self.south)), 1)
        self.assertEqual(self.api(self.hr).delete(reverse('training-course-detail', args=[archive.pk]))
                         .data['data']['archived'], True)
        self.assertEqual(services.clock_in_block(self.south), [])
        reasons = {(w.object_id, w.changes['reason']) for w in AuditLog.objects.filter(
            action=services.BLOCK_WINDOW_ACTION)}
        self.assertEqual(reasons, {(str(self.emp.pk), 'due_date_extended'), (str(self.emp2.pk), 'course_deactivated'),
                                   (str(self.south.pk), 'course_archived')})
        # Blocked dates recorded by the extension stay blocked for corrections.
        self.assertEqual(services.blocked_courses_on(self.emp, self.today - datetime.timedelta(days=1)),
                         ['Safety Basics'])

    def test_unassign_lifts_and_keeps_history(self):
        self.overdue()
        r = self.api(self.hr).delete(reverse('training-assignment-delete', args=[self.a.pk]))
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.block(), [])
        self.assertEqual(services.blocked_courses_on(self.emp, self.today), ['Safety Basics'])

    # corrections and HR overrides
    def correction(self, day, kind='IN'):
        body = {'date': day.isoformat(), 'punch_type': kind, 'reason': 'forgot_to_punch'}
        if kind in ('IN', 'BOTH'):
            body['correct_in_time'] = '09:30'
        if kind in ('OUT', 'BOTH'):
            body['correct_out_time'] = '18:00'
        return self.api(self.emp).post(reverse('attendance-correction'), body, format='json')

    def test_correction_requests_cannot_bypass_even_after_completion(self):
        self.overdue(days=3)                                                   # blocked from today-2
        blocked_day, before = self.today - datetime.timedelta(days=2), self.today - datetime.timedelta(days=4)
        for kind in ('IN', 'BOTH'):
            r = self.correction(blocked_day, kind)
            self.assertEqual(r.status_code, 409, r.data)
            self.assertIn("clock-in was blocked", r.data['message'])
        self.assertNotEqual(self.correction(blocked_day, 'OUT').status_code, 409)   # clock-out only: allowed
        self.assertEqual(self.correction(before, 'IN').status_code, 201)            # before the block
        self.finish_materials()
        self.attempt(3)                                                              # completed
        self.assertEqual(self.correction(self.today - datetime.timedelta(days=1), 'IN').status_code, 409)

    def test_correction_approval_is_an_hr_override_with_remarks(self):
        from apps.attendance.models import AttendanceCorrection, AttendancePunch
        self.overdue(days=3)
        day = self.today - datetime.timedelta(days=1)
        # An approver who can review corrections but may not record attendance manually.
        reviewer = make_user('tr.reviewer@test.com', employee_id='TRV', full_name='Reviewer', branch='North',
                             onboarding_status='complete',
                             role=make_role('tr_reviewer', permission_codenames=['attendance.create']))
        by_reviewer = AttendanceCorrection.objects.create(
            employee=self.emp, date=day, punch_type='IN', requested_in_time=datetime.time(9, 30),
            reason='forgot_to_punch', status=AttendanceCorrection.STATUS_PENDING, created_by=self.emp,
            l1_approver=reviewer, l2_approver=None)
        r = self.api(reviewer).patch(reverse('hr-correction-review', args=[by_reviewer.pk]),
                                     {'action': 'approve', 'remarks': 'ok'}, format='json')
        self.assertEqual(r.status_code, 409, r.data)
        self.assertIn('Only HR can approve', r.data['message'])
        self.assertFalse(AttendancePunch.objects.filter(employee=self.emp).exists())
        by_hr = AttendanceCorrection.objects.create(
            employee=self.emp, date=day - datetime.timedelta(days=1), punch_type='IN',
            requested_in_time=datetime.time(9, 30), reason='forgot_to_punch',
            status=AttendanceCorrection.STATUS_L2_PENDING, created_by=self.emp, l2_approver=self.att_hr)
        url = reverse('hr-correction-review', args=[by_hr.pk])
        r = self.api(self.att_hr).patch(url, {'action': 'approve'}, format='json')
        self.assertEqual(r.status_code, 409, r.data)
        self.assertIn('Enter remarks', r.data['message'])
        r = self.api(self.att_hr).patch(url, {'action': 'approve', 'remarks': 'Was at the client site'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue(AttendancePunch.objects.filter(employee=self.emp, punch_type='IN').exists())
        log = AuditLog.objects.get(action=services.BLOCK_OVERRIDE_ACTION)
        self.assertEqual((log.changes['source'], log.changes['reason']), ('correction_approval', 'Was at the client site'))

    def test_hr_manual_entry_is_audited_as_override(self):
        from apps.attendance.models import AttendanceAuditLog
        self.overdue(days=3)
        day = self.today - datetime.timedelta(days=1)
        body = {'employee_id': str(self.emp.pk), 'date': day.isoformat(), 'status': 'present',
                'clock_in': '09:30', 'clock_out': '18:00', 'reason': 'Trained offline, records late'}
        r = self.api(self.att_hr).post(reverse('hr-attendance-create'), body, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(AuditLog.objects.get(action=services.BLOCK_OVERRIDE_ACTION).changes['source'],
                         'hr_manual_create')
        self.assertIn('HR override', AttendanceAuditLog.objects.filter(employee=self.emp).latest('created_at').action)
        absent = {**body, 'date': (day - datetime.timedelta(days=1)).isoformat(), 'status': 'absent',
                  'clock_in': None, 'clock_out': None, 'reason': 'No show'}
        self.assertEqual(self.api(self.att_hr).post(reverse('hr-attendance-create'), absent, format='json')
                         .status_code, 201)
        self.assertEqual(AuditLog.objects.filter(action=services.BLOCK_OVERRIDE_ACTION).count(), 1)  # absent: no override
        r = self.api(self.att_hr).post(reverse('hr-attendance-create'),
                                       {**body, 'date': self.today.isoformat(), 'reason': '   '}, format='json')
        self.assertIn(r.status_code, (400, 409))                                # a blank reason never passes

    def test_import_rows_on_blocked_dates_need_an_override_reason(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.overdue(days=3)
        day = (self.today - datetime.timedelta(days=1)).isoformat()

        def upload(**extra):
            f = SimpleUploadedFile('a.csv', f'employee_id,date,punch_in,punch_out\nTE1,{day},09:00,18:00\n'.encode(),
                                   content_type='text/csv')
            return self.api(self.att_hr).post(reverse('hr-attendance-import'), {'file': f, **extra}, format='multipart')

        preview = upload(dry_run='true')
        self.assertEqual((preview.data['data']['failed'], preview.data['data']['training_override_rows']), (1, 0))
        self.assertIn('Clock-in was blocked', preview.data['data']['errors'][0]['reason'])
        self.assertEqual(upload().status_code, 400)                             # nothing imported
        preview = upload(dry_run='true', override_reason='Device outage, verified')
        self.assertEqual((preview.data['data']['failed'], preview.data['data']['training_override_rows']), (0, 1))
        r = upload(override_reason='Device outage, verified')
        self.assertEqual(r.status_code, 200, r.data)
        log = AuditLog.objects.get(action=services.BLOCK_OVERRIDE_ACTION)
        self.assertEqual((log.changes['source'], log.changes['date']), ('import', day))

    def test_invalid_punch_convert_to_clock_in_needs_reason(self):
        from apps.attendance.models import AttendancePunch
        from apps.attendance.services_invalid_punch import convert_invalid_punch
        self.overdue(days=3)
        day = self.today - datetime.timedelta(days=1)
        stray = AttendancePunch.objects.create(
            employee=self.emp, punch_type='OUT', source='manual',
            punched_at=timezone.make_aware(datetime.datetime.combine(day, datetime.time(18, 0))))
        with self.assertRaisesRegex(ValueError, 'Enter a reason'):
            convert_invalid_punch(str(stray.pk), 'IN', '09:30', self.att_hr)
        convert_invalid_punch(str(stray.pk), 'IN', '09:30', self.att_hr, override_reason='Verified with manager')
        self.assertEqual(AuditLog.objects.get(action=services.BLOCK_OVERRIDE_ACTION).changes['source'],
                         'invalid_punch_convert')

    # other channels / company settings
    def test_voice_clock_in_is_refused_with_the_training_message(self):
        from django.test import RequestFactory
        from apps.attendance.models import AttendancePunch
        from apps.voice_commands.executor_attendance import execute_clock_in
        self.overdue()
        request = RequestFactory().post('/')
        request.user = self.emp
        out = execute_clock_in(request, 'wfh', latitude=17.385044, longitude=78.486671)
        self.assertFalse(out.success)
        self.assertIn('Clock-in is blocked', out.message)
        self.assertFalse(AttendancePunch.objects.filter(employee=self.emp).exists())

    def test_company_without_the_training_module_is_never_blocked(self):
        self.overdue()
        with mock.patch('apps.tenants.models.Client.has_module', side_effect=lambda key: key != 'training'):
            self.assertEqual(services.clock_in_block(self.emp), [])
            self.assertEqual(self.punch().status_code, 200)

    def test_absence_alert_mentions_the_training_block(self):
        from apps.attendance.services_absence import _fire_alert
        self.overdue()
        _fire_alert(self.emp, 3, 'manager_only', self.today - datetime.timedelta(days=3))
        to_mgr = Notification.objects.get(user=self.mgr, title='Absence Alert')
        self.assertIn('clock-in is blocked because mandatory training is overdue (Safety Basics)', to_mgr.message)
        self.assertIn('complete your overdue mandatory training',
                      Notification.objects.get(user=self.emp, title='You Were Marked Absent').message)


# ── HLS streaming ─────────────────────────────────────────────────────────────

import os as _os
import shutil as _shutil
import subprocess as _subprocess
import tempfile as _tempfile
from unittest import skipUnless

from apps.training import hls
from apps.training.tasks import convert_training_video_hls

_FFMPEG = _shutil.which(settings.FFMPEG_BIN or '')
_FFPROBE = _shutil.which(settings.FFPROBE_BIN or '')
REAL_FFMPEG = bool(_FFMPEG and _FFPROBE)


class FakeS3:
    """In-memory stand-in for the internal MinIO client (the public client stays real: it only signs)."""

    def __init__(self):
        self.objects: dict[str, tuple[bytes, str]] = {}

    def upload_fileobj(self, fileobj, bucket, key, ExtraArgs=None, Config=None):
        self.objects[key] = (fileobj.read(), (ExtraArgs or {}).get('ContentType', ''))

    def upload_file(self, path, bucket, key, ExtraArgs=None):
        with open(path, 'rb') as f:
            self.objects[key] = (f.read(), (ExtraArgs or {}).get('ContentType', ''))

    def download_file(self, bucket, key, path, Config=None):
        if key not in self.objects:
            raise RuntimeError('NoSuchKey')
        with open(path, 'wb') as f:
            f.write(self.objects[key][0])

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise RuntimeError('NoSuchKey')
        return {'Body': io.BytesIO(self.objects[Key][0])}

    def list_objects_v2(self, Bucket, Prefix, Delimiter=None, ContinuationToken=None):
        keys = sorted(k for k in self.objects if k.startswith(Prefix))
        if Delimiter:
            dirs = sorted({Prefix + k[len(Prefix):].split('/', 1)[0] + '/' for k in keys if '/' in k[len(Prefix):]})
            return {'CommonPrefixes': [{'Prefix': d} for d in dirs], 'IsTruncated': False}
        return {'Contents': [{'Key': k} for k in keys], 'IsTruncated': False}

    def delete_objects(self, Bucket, Delete):
        for o in Delete['Objects']:
            self.objects.pop(o['Key'], None)

    def delete_object(self, Bucket, Key):
        self.objects.pop(Key, None)


def make_test_video(path: str, *, seconds=14, size='640x360', audio=True) -> None:
    cmd = [_FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i', f'testsrc2=size={size}:rate=30']
    if audio:
        cmd += ['-f', 'lavfi', '-i', 'sine=frequency=440']
    cmd += ['-t', str(seconds), '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p']
    cmd += (['-c:a', 'aac'] if audio else []) + ['-movflags', '+faststart', path]
    _subprocess.run(cmd, check=True, timeout=120)


CONVERSION_SETTINGS = dict(**MINIO_SETTINGS, TRAINING_HLS_CONVERT=True, TRAINING_HLS_PLAYBACK=True,
                           TRAINING_HLS_MIN_FREE_MB=1, TRAINING_HLS_MAX_ATTEMPTS=3)


class MinioVideoFixture(Base):
    """Fake MinIO bucket, temp dir and helpers shared by the HLS and optimized-MP4 tests (no tests here)."""

    def setUp(self):
        super().setUp()
        self.s3 = FakeS3()
        real = tstorage._make_client

        def make(endpoint, access, secret, region):
            return self.s3 if endpoint == MINIO_SETTINGS['MINIO_ENDPOINT_URL'] else real(endpoint, access, secret,
                                                                                         region)
        p = mock.patch.object(tstorage, '_make_client', side_effect=make)
        p.start()
        self.addCleanup(p.stop)
        self.tmp = _tempfile.mkdtemp(prefix='hls-tests-')
        self.addCleanup(_shutil.rmtree, self.tmp, True)
        o = override_settings(TRAINING_HLS_TMP_DIR=self.tmp)
        o.enable()
        self.addCleanup(o.disable)
        self.schema = connection.schema_name
        self.vprefix = f'{self.schema}/training/videos/'
        self.hprefix = f'{self.schema}/training/hls/'
        self._keys = iter('0123456789abcdef')

    def material(self, data: bytes = b'not a video', **kw):
        kw.setdefault('duration_seconds', 120)
        kw.setdefault('hls_status', TrainingMaterial.HLS_PENDING)
        key = f'{self.vprefix}{next(self._keys) * 32}.mp4'
        self.s3.objects[key] = (data, 'video/mp4')
        return TrainingMaterial.objects.create(course=self.course, title='Skill Up', order=5, material_type='video',
                                               file_format='mp4', video_object_key=key, file_size=len(data), **kw)

    def real_video(self, **kw) -> bytes:
        path = _os.path.join(self.tmp, 'src-input.mp4')
        make_test_video(path, **kw)
        with open(path, 'rb') as f:
            data = f.read()
        _os.remove(path)
        return data

    def ready(self, m, variants=('360p', '480p')):
        """A published stream (files in the fake bucket) without running FFmpeg."""
        prefix = f'{self.hprefix}{m.pk.hex}/{"d" * 32}/'
        master = '#EXTM3U\n#EXT-X-VERSION:6\n' + ''.join(
            f'#EXT-X-STREAM-INF:BANDWIDTH=1,RESOLUTION=1x1\n{v}/index.m3u8\n' for v in variants)
        self.s3.objects[prefix + 'master.m3u8'] = (master.encode(), '')
        for v in variants:
            self.s3.objects[f'{prefix}{v}/index.m3u8'] = (
                b'#EXTM3U\n#EXT-X-TARGETDURATION:6\n#EXT-X-PLAYLIST-TYPE:VOD\n#EXTINF:6.0,\nseg_00000.ts\n'
                b'#EXTINF:4.0,\nseg_00001.ts\n#EXT-X-ENDLIST\n', '')
            for n in range(2):
                self.s3.objects[f'{prefix}{v}/seg_0000{n}.ts'] = (b'ts', '')
        TrainingMaterial.objects.filter(pk=m.pk).update(
            hls_status='ready', hls_prefix=prefix,
            hls_variants=[{'name': v, 'width': 1, 'height': 1, 'bandwidth': 1} for v in variants])
        m.refresh_from_db()
        return prefix

    def playlist(self, m, user, name='master', slash=False):
        url = reverse('training-material-hls', kwargs={'pk': str(m.pk), 'name': name}) + ('/' if slash else '')
        return self.api(user).get(url)

    def mp4_ready(self, m, gen='e'):
        """A published optimized MP4 (file in the fake bucket) without running FFmpeg."""
        prefix = f'{self.hprefix}{m.pk.hex}/{gen * 32}/'
        self.s3.objects[prefix + 'optimized.mp4'] = (b'mp4', 'video/mp4')
        TrainingMaterial.objects.filter(pk=m.pk).update(
            hls_status='ready', optimized_mp4={'prefix': prefix, 'name': '1080p', 'width': 1920, 'height': 1080,
                                               'bytes': 3, 'kbps': 400})
        m.refresh_from_db()
        return prefix

    def source(self, m, user=None):
        return self.api(user or self.hr).get(reverse('training-material-video', args=[m.pk])).data['data']

    @staticmethod
    def convert(m):
        lock = hls.ConversionLock()
        assert lock.acquire()
        try:
            return hls.convert_material(m.pk, lock)
        finally:
            lock.release()


@override_settings(**CONVERSION_SETTINGS, TRAINING_VIDEO_OUTPUT='hls')
class HlsStreamingTests(MinioVideoFixture):
    # Variant plan / command ──

    def test_variant_plan_never_upscales_and_keeps_aspect_ratio(self):
        def names(w, h):
            return [(v['name'], v['width'], v['height']) for v in hls.plan_variants(w, h)]
        self.assertEqual(names(1920, 1080), [('360p', 640, 360), ('480p', 854, 480), ('720p', 1280, 720)])
        self.assertEqual(names(854, 480), [('360p', 640, 360), ('480p', 854, 480)])
        self.assertEqual(names(1080, 1920), [('360p', 360, 640), ('480p', 480, 854), ('720p', 720, 1280)])
        self.assertEqual(names(426, 240), [('240p', 426, 240)])                 # small source: its own size
        with self.assertRaises(hls.HlsError):
            hls.plan_variants(0, 0)

    @override_settings(TRAINING_HLS_FFMPEG_THREADS=1)
    def test_ffmpeg_command_uses_the_tested_settings_and_one_thread(self):
        with mock.patch.object(hls, '_bin', return_value='ffmpeg'):
            cmd = hls.build_ffmpeg_command('in.mp4', 'out', hls.plan_variants(1280, 720), True)
        joined = ' '.join(cmd)
        for part in ('-filter_threads 1', '-filter_complex_threads 1', '-threads 1', '-c:v libx264', '-r 25',
                     '-g 150', '-keyint_min 150', '-sc_threshold 0', '-hls_time 6', '-hls_playlist_type vod',
                     '-b:v:0 250k', '-maxrate:v:0 300k', '-b:v:1 450k', '-maxrate:v:1 500k', '-b:v:2 800k',
                     '-maxrate:v:2 900k', '-b:a:0 64k', '-b:a:1 64k', '-b:a:2 96k', '-c:a aac',
                     'v:0,a:0,name:360p v:1,a:1,name:480p v:2,a:2,name:720p', 'out/%v/seg_%05d.ts'):
            self.assertIn(part, joined)
        with mock.patch.object(hls, '_bin', return_value='ffmpeg'):
            silent = ' '.join(hls.build_ffmpeg_command('in.mp4', 'out', hls.plan_variants(640, 360), False))
        self.assertNotIn('-c:a', silent)
        self.assertIn('v:0,name:360p', silent)

    # Real conversion (FFmpeg) ──

    @skipUnless(REAL_FFMPEG, 'ffmpeg / ffprobe not installed')
    def test_real_conversion_publishes_a_validated_stream(self):
        m = self.material(self.real_video(seconds=14, size='854x480'))
        self.assign()
        p = TrainingMaterialProgress.objects.create(assignment=TrainingAssignment.objects.get(employee=self.emp),
                                                    material=m, watched_seconds=33.0, last_position_seconds=40.0)
        original = self.s3.objects[m.video_object_key]
        lock = hls.ConversionLock()
        self.assertTrue(lock.acquire())
        try:
            self.assertEqual(hls.convert_material(m.pk, lock), 'ready')
        finally:
            lock.release()
        m.refresh_from_db()
        self.assertEqual(m.hls_status, 'ready')
        self.assertEqual([v['name'] for v in m.hls_variants], ['360p', '480p'])   # 480p source: no 720p
        self.assertEqual(m.detected_duration_seconds, 14)
        self.assertEqual(m.duration_seconds, 120)                       # existing video: HR value not changed
        self.assertTrue(m.hls_prefix.startswith(f'{self.hprefix}{m.pk.hex}/'))
        files = [k for k in self.s3.objects if k.startswith(m.hls_prefix)]
        self.assertIn(m.hls_prefix + 'master.m3u8', files)
        segs = [k for k in files if k.endswith('.ts')]
        self.assertEqual(len(segs), 6)                                  # 2 variants x 3 segments (6+6+2 s)
        self.assertEqual(self.s3.objects[segs[0]][1], 'video/mp2t')
        self.assertEqual(self.s3.objects[m.hls_prefix + 'master.m3u8'][1], 'application/vnd.apple.mpegurl')
        self.assertEqual(self.s3.objects[m.video_object_key], original)  # original MP4 untouched
        self.assertEqual(_os.listdir(self.tmp), [])                     # temporary files removed
        p.refresh_from_db()
        self.assertEqual((p.watched_seconds, p.last_position_seconds, p.completed_at), (33.0, 40.0, None))

        # Playback: employee gets the master with relative quality playlists, then signed segments.
        master = self.playlist(m, self.emp)
        self.assertEqual(master.status_code, 200)
        self.assertEqual(master['Content-Type'], 'application/vnd.apple.mpegurl')
        self.assertEqual(master['Cache-Control'], 'private, no-store')
        body = master.content.decode()
        self.assertIn('\n360p.m3u8\n', body)
        self.assertIn('\n480p.m3u8\n', body)
        variant = self.playlist(m, self.emp, '480p', slash=True).content.decode()   # Next.js adds the slash
        urls = [ln for ln in variant.splitlines() if ln.startswith('https://')]
        self.assertEqual(len(urls), 3)
        self.assertTrue(all(u.startswith(f'https://storage.test/royalhrms-training/{m.hls_prefix}480p/seg_')
                            and 'X-Amz-Expires=1800' in u and 'X-Amz-Signature=' in u for u in urls))
        self.assertIn('#EXT-X-ENDLIST', variant)

    @skipUnless(REAL_FFMPEG, 'ffmpeg / ffprobe not installed')
    def test_management_command_converts_existing_videos_once(self):
        from django.core.management import call_command
        m = self.material(self.real_video(seconds=7, size='640x360', audio=False), hls_status='')
        out = io.StringIO()
        call_command('convert_training_videos_hls', '--schema', self.schema, stdout=out)   # dry run
        self.assertIn('DRY RUN', out.getvalue())
        m.refresh_from_db()
        self.assertEqual(m.hls_status, '')
        self.assertFalse(any(k.startswith(self.hprefix) for k in self.s3.objects))
        out = io.StringIO()
        call_command('convert_training_videos_hls', '--schema', self.schema, '--material', str(m.pk), '--apply',
                     stdout=out)
        m.refresh_from_db()
        self.assertEqual(m.hls_status, 'ready', out.getvalue())
        self.assertEqual(TrainingMaterial.objects.count(), 1)           # nothing duplicated
        out = io.StringIO()
        with mock.patch.object(hls, 'convert_material') as conv:
            call_command('convert_training_videos_hls', '--schema', self.schema, '--apply', stdout=out)
        conv.assert_not_called()                                         # ready videos are skipped
        self.assertIn('already converted', out.getvalue())

    # Failures / retries ──

    @skipUnless(REAL_FFMPEG, 'ffmpeg / ffprobe not installed')
    def test_unreadable_file_fails_permanently_and_keeps_the_mp4(self):
        m = self.material(b'definitely not a video' * 100)
        self.assertEqual(hls.convert_material(m.pk, None), 'failed')
        m.refresh_from_db()
        self.assertEqual(m.hls_status, 'failed')
        self.assertEqual(m.hls_error, 'The video file could not be read.')
        self.assertNotIn('/', m.hls_error)                               # no paths / keys / URLs
        self.assertFalse(any(k.startswith(self.hprefix) for k in self.s3.objects))
        self.assertIn(m.video_object_key, self.s3.objects)
        self.assertEqual(_os.listdir(self.tmp), [])
        source = self.api(self.hr).get(reverse('training-material-video', args=[m.pk])).data['data']
        self.assertTrue(source['url'])                                   # MP4 still served
        self.assertIsNone(source['hls'])

    def test_transient_failures_are_retried_a_bounded_number_of_times(self):
        m = self.material()
        results = []
        with mock.patch.object(tstorage, 'download_video', side_effect=ConnectionError('storage down')):
            for _ in range(3):
                results.append(hls.convert_material(m.pk, None))
        self.assertEqual(results, ['retry', 'retry', 'failed'])
        m.refresh_from_db()
        self.assertEqual((m.hls_status, m.hls_attempts), ('failed', 3))
        self.assertEqual(m.hls_error, hls.GENERIC_ERROR)
        self.assertEqual(_os.listdir(self.tmp), [])

    def test_failure_after_upload_removes_the_partial_stream(self):
        m = self.material()
        info = hls.MediaInfo(duration=10, width=640, height=360, has_audio=False)

        def fake_ffmpeg(cmd, timeout, heartbeat):
            out = cmd[-1].rsplit('/', 2)[0]
            with open(_os.path.join(out, 'master.m3u8'), 'w') as f:
                f.write('#EXTM3U\n')
            with open(_os.path.join(out, '360p', 'index.m3u8'), 'w') as f:
                f.write('x')
        with mock.patch.object(hls, 'probe', return_value=info), \
                mock.patch.object(hls, '_bin', return_value='ffmpeg'), \
                mock.patch.object(hls, 'run_ffmpeg', side_effect=fake_ffmpeg), \
                mock.patch.object(hls, 'validate_output', return_value=[{'name': '360p'}]), \
                mock.patch.object(tstorage, 'upload_hls_file',
                                  side_effect=[None, ConnectionError('network')]):
            self.assertEqual(hls.convert_material(m.pk, None), 'retry')
        self.assertFalse(any(k.startswith(self.hprefix) for k in self.s3.objects))
        m.refresh_from_db()
        self.assertEqual((m.hls_status, m.hls_prefix), ('pending', ''))

    def test_not_enough_disk_space(self):
        m = self.material()
        with override_settings(TRAINING_HLS_MIN_FREE_MB=10 ** 9):
            self.assertEqual(hls.convert_material(m.pk, None), 'retry')
        m.refresh_from_db()
        self.assertEqual(m.hls_status, 'pending')

    # Duplicates / lock / recovery ──

    def test_only_one_request_is_queued(self):
        m = self.material(hls_status='')
        with mock.patch.object(hls, 'enqueue') as enq, self.captureOnCommitCallbacks(execute=True):
            self.assertTrue(hls.request_conversion(m.pk))
            self.assertFalse(hls.request_conversion(m.pk))               # already pending
        enq.assert_called_once_with(self.schema, m.pk)

    def test_conversion_lock_has_one_owner(self):
        a, b = hls.ConversionLock(), hls.ConversionLock()
        self.assertTrue(a.acquire())
        self.assertFalse(b.acquire())
        self.assertFalse(b.renew())                                      # not the owner
        b.release()                                                      # a non-owner can't release it
        self.assertTrue(b.held_by_anyone())
        self.assertTrue(a.renew())
        a.release()
        self.assertTrue(b.acquire())
        b.release()

    def test_a_material_is_converted_only_from_pending_or_interrupted(self):
        self.assertEqual(hls.convert_material(self.material(hls_status='ready').pk, None), 'skipped')
        self.assertEqual(hls.convert_material(self.material(hls_status='failed').pk, None), 'skipped')
        self.assertEqual(hls.convert_material(self.material(hls_status='').pk, None), 'skipped')

    def test_conversion_runs_only_in_the_dedicated_video_worker(self):
        from celery.exceptions import Retry
        m = self.material()
        with mock.patch.dict(_os.environ, {'ROYALHRMS_VIDEO_WORKER': ''}), \
                mock.patch.object(convert_training_video_hls, 'retry', side_effect=Retry()) as retry, \
                mock.patch.object(hls, 'convert_material') as conv:
            with self.assertRaises(Retry):
                convert_training_video_hls.run(self.schema, str(m.pk))
        conv.assert_not_called()
        self.assertEqual(retry.call_args.kwargs['queue'], 'training_video')

    @mock.patch.dict(_os.environ, {'ROYALHRMS_VIDEO_WORKER': '1'})
    def test_task_waits_while_another_conversion_holds_the_lock(self):
        from celery.exceptions import Retry
        m = self.material()
        other = hls.ConversionLock()
        self.assertTrue(other.acquire())
        try:
            with mock.patch.object(convert_training_video_hls, 'retry', side_effect=Retry()) as retry, \
                    mock.patch.object(hls, 'convert_material') as conv:
                with self.assertRaises(Retry):
                    convert_training_video_hls.run(self.schema, str(m.pk))
            conv.assert_not_called()
            retry.assert_called_once()
        finally:
            other.release()
        self.assertEqual(convert_training_video_hls.run('tenant_does_not_exist', str(m.pk)), 'skipped')

    def test_stale_processing_is_recovered(self):
        m = self.material(hls_status='processing')
        TrainingMaterial.objects.filter(pk=m.pk).update(hls_updated_at=timezone.now() - datetime.timedelta(minutes=20))
        fresh = self.material(hls_status='processing')
        TrainingMaterial.objects.filter(pk=fresh.pk).update(hls_updated_at=timezone.now())
        with mock.patch.object(hls, 'enqueue', return_value=True) as enq:
            self.assertEqual(hls.recover_stale(), {'reset': 1, 'requeued': 1})
        enq.assert_called_once_with(self.schema, m.pk)                   # the running one is left alone
        m.refresh_from_db()
        fresh.refresh_from_db()
        self.assertEqual((m.hls_status, fresh.hls_status), ('pending', 'processing'))

    def test_leftover_generations_and_temp_files_are_cleaned_up(self):
        m = self.material()
        published = self.ready(m)
        TrainingMaterial.objects.filter(pk=m.pk).update(hls_status='pending')
        leftover = f'{self.hprefix}{m.pk.hex}/{"9" * 32}/'
        self.s3.objects[leftover + 'master.m3u8'] = (b'x', '')
        _os.makedirs(_os.path.join(self.tmp, f'{hls.TMP_DIR_PREFIX}old'))
        with mock.patch.object(tstorage, 'download_video', side_effect=ConnectionError('x')):
            hls.convert_material(m.pk, None)
        self.assertNotIn(leftover + 'master.m3u8', self.s3.objects)
        self.assertIn(published + 'master.m3u8', self.s3.objects)        # the published stream is kept
        self.assertEqual(_os.listdir(self.tmp), [])

    def test_material_deleted_during_conversion_leaves_no_files(self):
        m = self.material(hls_status='processing')
        prefix = f'{self.hprefix}{m.pk.hex}/{"7" * 32}/'
        self.s3.objects[prefix + 'master.m3u8'] = (b'x', '')
        snapshot = TrainingMaterial.objects.get(pk=m.pk)
        TrainingMaterial.objects.filter(pk=m.pk).delete()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(hls._publish(snapshot, prefix, [], 10), 'deleted')
        self.assertFalse(any(k.startswith(prefix) for k in self.s3.objects))

    def test_deleting_a_material_removes_its_streams_and_archiving_keeps_them(self):
        m = self.material()
        prefix = self.ready(m)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.api(self.hr).delete(reverse('training-material-detail', args=[m.pk])).status_code,
                             200)
        self.assertFalse(any(k.startswith(prefix) for k in self.s3.objects))
        self.assertNotIn(m.video_object_key, self.s3.objects)
        kept = self.material()
        kprefix = self.ready(kept)
        self.assign()
        TrainingMaterialProgress.objects.create(assignment=TrainingAssignment.objects.get(employee=self.emp),
                                                material=kept)
        with self.captureOnCommitCallbacks(execute=True):
            self.api(self.hr).delete(reverse('training-material-detail', args=[kept.pk]))
        kept.refresh_from_db()
        self.assertTrue(kept.is_archived)
        self.assertIn(kprefix + 'master.m3u8', self.s3.objects)

    def test_orphan_cleanup_command(self):
        from django.core.management import call_command
        m = self.material()
        published = self.ready(m)
        orphan = f'{self.hprefix}{"1" * 32}/{"2" * 32}/master.m3u8'
        stale_gen = f'{self.hprefix}{m.pk.hex}/{"3" * 32}/master.m3u8'
        self.s3.objects[orphan] = self.s3.objects[stale_gen] = (b'x', '')
        call_command('convert_training_videos_hls', '--schema', self.schema, '--cleanup-orphans',
                     stdout=io.StringIO())
        self.assertIn(orphan, self.s3.objects)                           # dry run
        call_command('convert_training_videos_hls', '--schema', self.schema, '--cleanup-orphans', '--apply',
                     stdout=io.StringIO())
        self.assertNotIn(orphan, self.s3.objects)
        self.assertNotIn(stale_gen, self.s3.objects)
        self.assertIn(published + 'master.m3u8', self.s3.objects)

    # Playback access ──

    def test_playlists_follow_training_access_and_the_feature_flag(self):
        m = self.material()
        self.ready(m)
        self.assign()
        self.assertEqual(self.playlist(m, self.emp).status_code, 200)
        self.assertEqual(self.playlist(m, self.hr).status_code, 200)
        for outsider in (self.emp2, self.mgr):
            self.assertEqual(self.playlist(m, outsider).status_code, 404)
        self.assertEqual(self.playlist(m, self.emp, '720p').status_code, 404)    # not a variant of this stream
        anon = APIClient().get(reverse('training-material-hls', kwargs={'pk': str(m.pk), 'name': 'master'}))
        self.assertIn(anon.status_code, (401, 403))
        with override_settings(TRAINING_HLS_PLAYBACK=False):
            self.assertEqual(self.playlist(m, self.emp).status_code, 404)        # rollback: MP4 only
            self.assertIsNone(self.api(self.emp).get(
                reverse('training-material-video', args=[m.pk])).data['data']['hls'])
        src = self.api(self.emp).get(reverse('training-material-video', args=[m.pk])).data['data']
        self.assertEqual(src['hls'], {'qualities': ['360p', '480p']})
        self.assertTrue(src['url'])                                       # MP4 fallback always included

    def test_segment_links_are_signed_per_request_with_the_configured_lifetime(self):
        m = self.material()
        self.ready(m)
        with override_settings(MINIO_SIGNED_URL_TTL_SECONDS=600):
            body = self.playlist(m, self.hr, '360p').content.decode()
        self.assertIn('X-Amz-Expires=600', body)
        self.assertNotIn('\nseg_00000.ts\n', body)                        # never an unsigned segment
        self.assertNotIn('test-secret', body)

    def test_another_companys_stream_is_never_served_or_deleted(self):
        m = self.material()
        self.ready(m)
        other = f'tenant_other/training/hls/{m.pk.hex}/{"d" * 32}/'
        TrainingMaterial.objects.filter(pk=m.pk).update(hls_prefix=other)
        self.assertEqual(self.playlist(m, self.hr).status_code, 404)
        self.assertFalse(tstorage.owns_hls_key(other + 'master.m3u8'))
        self.assertFalse(tstorage.delete_hls_dir(f'tenant_other/training/hls/{m.pk.hex}/'))
        self.assertFalse(tstorage.delete_hls_dir(self.vprefix))           # never the original videos
        self.assertFalse(tstorage.owns_hls_key(f'{self.hprefix}{m.pk.hex}/{"d" * 32}/../../x.ts'))

    # Upload / HR actions ──

    def upload(self):
        return self.api(self.hr).post(reverse('training-materials', args=[self.course.pk]),
                                      {'material_type': 'video', 'title': 'Skill Up', 'duration_seconds': 120,
                                       'file': SimpleUploadedFile('s.mp4', mp4())}, format='multipart')

    def test_new_upload_uses_the_detected_length_and_queues_conversion(self):
        with mock.patch.object(hls, 'detect_upload_duration', return_value=216), \
                mock.patch.object(hls, 'enqueue') as enq, self.captureOnCommitCallbacks(execute=True):
            resp = self.upload()
        self.assertEqual(resp.status_code, 201, resp.data)
        d = resp.data['data']
        self.assertEqual((d['duration_seconds'], d['detected_duration_seconds'], d['hls_status']),
                         (216, 216, 'pending'))
        enq.assert_called_once()
        audit = AuditLog.objects.filter(action='training_material_added').latest('id').changes
        self.assertEqual((audit['entered_length_seconds'], audit['detected_length_seconds']), (120, 216))

    def test_upload_without_detection_or_conversion_behaves_as_before(self):
        with mock.patch.object(hls, 'detect_upload_duration', return_value=None), \
                mock.patch.object(hls, 'enqueue') as enq, override_settings(TRAINING_HLS_CONVERT=False), \
                self.captureOnCommitCallbacks(execute=True):
            resp = self.upload()
        d = resp.data['data']
        self.assertEqual((d['duration_seconds'], d['detected_duration_seconds'], d['hls_status']), (120, None, ''))
        enq.assert_not_called()

    def test_retry_button_only_for_failed_conversions(self):
        m = self.material(hls_status='failed', hls_error='The video file could not be read.')
        url = reverse('training-material-hls-retry', args=[m.pk])
        self.assertEqual(self.api(self.emp).post(url).status_code, 403)
        with mock.patch.object(hls, 'enqueue') as enq, self.captureOnCommitCallbacks(execute=True):
            first = self.api(self.hr).post(url)
            second = self.api(self.hr).post(url)
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(first.data['data']['hls_status'], 'pending')
        self.assertEqual(second.status_code, 409)
        self.assertEqual(second.data['message'], 'This video is already being prepared.')
        enq.assert_called_once()
        self.assertEqual(AuditLog.objects.filter(action='training_video_conversion_retried').count(), 1)
        with override_settings(TRAINING_HLS_CONVERT=False):
            TrainingMaterial.objects.filter(pk=m.pk).update(hls_status='failed')
            self.assertEqual(self.api(self.hr).post(url).status_code, 409)

    # Length correction / progress ──

    def test_confirming_the_detected_length_keeps_history(self):
        m = self.material(hls_status='ready', duration_seconds=120, detected_duration_seconds=216)
        self.assign()
        self.assign(employee=self.emp2)
        a1 = TrainingAssignment.objects.get(employee=self.emp)
        a2 = TrainingAssignment.objects.get(employee=self.emp2)
        done = TrainingMaterialProgress.objects.create(assignment=a1, material=m, watched_seconds=110,
                                                       completed_at=timezone.now(), completion_method='tracked')
        mid = TrainingMaterialProgress.objects.create(assignment=a2, material=m, watched_seconds=60)
        listed = self.api(self.hr).get(reverse('training-course-detail', args=[self.course.pk])).data['data']
        row = next(x for x in listed['materials'] if x['id'] == str(m.pk))
        self.assertTrue(row['duration_mismatch'])
        url = reverse('training-material-confirm-duration', args=[m.pk])
        self.assertEqual(self.api(self.emp).post(url).status_code, 403)
        resp = self.api(self.hr).post(url)
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual((resp.data['data']['duration_seconds'], resp.data['data']['duration_mismatch']),
                         (216, False))
        done.refresh_from_db()
        mid.refresh_from_db()
        self.assertIsNotNone(done.completed_at)                           # completed stays completed
        self.assertEqual((done.watched_seconds, mid.watched_seconds), (110, 60))   # nothing rewritten
        audit = AuditLog.objects.get(action='training_video_length_corrected').changes
        self.assertEqual((audit['from_seconds'], audit['to_seconds']), (120, 216))
        self.assertEqual(self.api(self.hr).post(url).status_code, 409)    # already matches
        # In progress: measured against the corrected length from now on.
        out = self.api(self.emp2).get(reverse('training-my-detail', args=[a2.pk])).data['data']
        mat = next(x for x in out['materials'] if x['id'] == str(m.pk))
        self.assertEqual(mat['progress']['duration_seconds'], 216)

    def test_seeking_recovery_and_quality_switches_cannot_inflate_watched_time(self):
        m = self.material(hls_status='ready', duration_seconds=216)
        self.assign()
        a = TrainingAssignment.objects.get(employee=self.emp)
        t0 = timezone.now()
        # play 10 s, seek to 200 s, a stream reload reports 0 then 200 s again, a quality switch keeps 200 s.
        p = None
        for at, pos in [(0, 0), (10, 10), (20, 200), (31, 0), (42, 200), (53, 200), (64, 200)]:
            with mock.patch('apps.training.services.timezone.now', return_value=t0 + datetime.timedelta(seconds=at)):
                p = services.record_heartbeat(a, m, pos)
        self.assertLessEqual(p.watched_seconds, 64 + services.WATCH_TIME_SLACK_SECONDS)
        self.assertIsNone(p.completed_at)


# ── Optimized MP4 (CareerBuddy profile) ───────────────────────────────────────

@override_settings(**CONVERSION_SETTINGS, TRAINING_VIDEO_OUTPUT='mp4')
class OptimizedMp4Tests(MinioVideoFixture):
    def test_plan_and_command_follow_the_careerbuddy_profile(self):
        self.assertEqual(hls.plan_mp4(3840, 2160), {'name': '1080p', 'width': 1920, 'height': 1080})
        self.assertEqual(hls.plan_mp4(2160, 3840), {'name': '1080p', 'width': 1080, 'height': 1920})   # portrait
        self.assertEqual(hls.plan_mp4(1280, 720), {'name': '720p', 'width': 1280, 'height': 720})      # no upscale
        with self.assertRaises(hls.HlsError):
            hls.plan_mp4(0, 0)
        with mock.patch.object(hls, '_bin', return_value='ffmpeg'), override_settings(TRAINING_HLS_FFMPEG_THREADS=1):
            cmd = ' '.join(hls.build_mp4_command('in.mp4', 'out.mp4', hls.plan_mp4(3840, 2160), True))
            silent = ' '.join(hls.build_mp4_command('in.mp4', 'out.mp4', hls.plan_mp4(640, 360), False))
        for part in ('-filter_threads 1', '-threads 1', 'scale=1920:1080:flags=bicubic', 'fps=25', '-c:v libx264',
                     '-profile:v high', '-level 4.0', '-crf 28', '-maxrate 1000k', '-bufsize 2000k', '-g 250',
                     '-c:a aac', '-b:a 96k', '-movflags +faststart'):
            self.assertIn(part, cmd)
        self.assertIn('-an', silent)
        self.assertNotIn('-c:a', silent)

    @skipUnless(REAL_FFMPEG, 'ffmpeg / ffprobe not installed')
    def test_real_conversion_publishes_a_fast_start_mp4_and_keeps_the_hls_stream(self):
        m = self.material(self.real_video(seconds=7, size='640x360'))
        hls_prefix = self.ready(m)                                       # an existing HLS stream
        TrainingMaterial.objects.filter(pk=m.pk).update(hls_status='pending')
        self.assign()
        p = TrainingMaterialProgress.objects.create(assignment=TrainingAssignment.objects.get(employee=self.emp),
                                                    material=m, watched_seconds=30.0, last_position_seconds=35.0)
        original = self.s3.objects[m.video_object_key]
        hls_files = {k: v for k, v in self.s3.objects.items() if k.startswith(hls_prefix)}
        self.assertEqual(self.convert(m), 'ready')
        m.refresh_from_db()
        key = hls.mp4_key(m)
        self.assertTrue(key.startswith(f'{self.hprefix}{m.pk.hex}/') and key.endswith('/optimized.mp4'))
        self.assertEqual((m.optimized_mp4['name'], m.optimized_mp4['width'], m.optimized_mp4['height']),
                         ('360p', 640, 360))
        data, ctype = self.s3.objects[key]
        self.assertEqual(ctype, 'video/mp4')
        path = _os.path.join(self.tmp, 'check.mp4')
        with open(path, 'wb') as f:
            f.write(data)
        self.assertTrue(hls.moov_before_mdat(path))                     # fast start
        _os.remove(path)
        self.assertEqual({k: v for k, v in self.s3.objects.items() if k.startswith(hls_prefix)}, hls_files)
        self.assertEqual(m.hls_prefix, hls_prefix)                       # HLS kept and still published
        self.assertEqual(self.s3.objects[m.video_object_key], original)  # original untouched
        self.assertEqual((m.duration_seconds, m.detected_duration_seconds), (120, 7))   # entered length kept
        self.assertEqual(_os.listdir(self.tmp), [])
        p.refresh_from_db()
        self.assertEqual((p.watched_seconds, p.last_position_seconds, p.completed_at), (30.0, 35.0, None))
        for user in (self.hr, self.emp):                                  # HR preview and employee playback
            src = self.source(m, user)
            self.assertEqual(src['version'], 'mp4')
            self.assertIsNone(src['hls'])
            self.assertTrue(src['url'].startswith(f'https://storage.test/royalhrms-training/{key}?'))
            self.assertIn('X-Amz-Signature=', src['url'])

    def test_switching_formats_needs_no_reconversion(self):
        m = self.material()
        self.ready(m)
        key = self.mp4_ready(m) + 'optimized.mp4'
        self.assign()
        with mock.patch.object(hls, 'enqueue') as enq, mock.patch.object(hls, 'convert_material') as conv:
            src = self.source(m, self.emp)
            self.assertEqual((src['version'], src['hls']), ('mp4', None))
            self.assertIn(key, src['url'])
            with override_settings(TRAINING_VIDEO_OUTPUT='hls'):
                src = self.source(m, self.emp)
                self.assertEqual((src['version'], src['hls']), ('hls', {'qualities': ['360p', '480p']}))
                self.assertIn(key, src['url'])                            # HLS fallback is the optimized MP4
                self.assertEqual(self.playlist(m, self.emp).status_code, 200)
            self.assertEqual(self.playlist(m, self.emp).status_code, 404)  # MP4 preferred: no stream offered
            with override_settings(TRAINING_HLS_PLAYBACK=False):           # rollback: the original
                src = self.source(m, self.emp)
                self.assertEqual((src['version'], src['hls']), ('original', None))
                self.assertIn(m.video_object_key, src['url'])
        enq.assert_not_called()
        conv.assert_not_called()
        row = next(x for x in self.api(self.hr).get(reverse('training-course-detail', args=[self.course.pk]))
                   .data['data']['materials'] if x['id'] == str(m.pk))
        self.assertEqual((row['playback_version'], row['hls_qualities']), ('mp4', ['1080p']))

    def test_links_are_signed_per_request_with_the_configured_lifetime(self):
        m = self.material()
        self.mp4_ready(m)
        with override_settings(MINIO_SIGNED_URL_TTL_SECONDS=600):
            first, second = self.source(m)['url'], self.source(m)['url']
        self.assertIn('X-Amz-Expires=600', first)
        self.assertIn('X-Amz-Expires=600', second)                       # a fresh link on every request
        self.assertNotIn('test-secret', first)

    def test_running_or_failed_reconversion_keeps_the_published_copy_playing(self):
        m = self.material()
        key = self.mp4_ready(m) + 'optimized.mp4'
        for state in ('pending', 'processing'):
            TrainingMaterial.objects.filter(pk=m.pk).update(hls_status=state)
            self.assertIn(key, self.source(m)['url'])
        TrainingMaterial.objects.filter(pk=m.pk).update(hls_status='pending')
        info = hls.MediaInfo(duration=10, width=1280, height=720, has_audio=True)
        with mock.patch.object(hls, 'probe', return_value=info), mock.patch.object(hls, '_bin', return_value='ffmpeg'), \
                mock.patch.object(hls, 'run_ffmpeg', side_effect=hls.HlsError('bad', permanent=True)):
            self.assertEqual(hls.convert_material(m.pk, None), 'failed')
        m.refresh_from_db()
        self.assertEqual(m.hls_status, 'failed')
        self.assertIn(key, self.s3.objects)
        src = self.source(m)
        self.assertEqual(src['version'], 'mp4')
        self.assertIn(key, src['url'])
        row = next(x for x in self.api(self.hr).get(reverse('training-course-detail', args=[self.course.pk]))
                   .data['data']['materials'] if x['id'] == str(m.pk))
        self.assertEqual((row['hls_status'], row['playback_version']), ('failed', 'mp4'))

    def test_publishing_replaces_only_the_previous_copy_of_the_same_format(self):
        m = self.material()
        hls_prefix = self.ready(m)
        old_mp4 = self.mp4_ready(m)
        new_mp4 = f'{self.hprefix}{m.pk.hex}/{"f" * 32}/'
        self.s3.objects[new_mp4 + 'optimized.mp4'] = (b'new', 'video/mp4')
        TrainingMaterial.objects.filter(pk=m.pk).update(hls_status='processing')
        m.refresh_from_db()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(hls._publish(m, new_mp4, {'name': '1080p'}, 216, fmt='mp4'), 'ready')
        m.refresh_from_db()
        self.assertEqual(m.optimized_mp4['prefix'], new_mp4)
        self.assertNotIn(old_mp4 + 'optimized.mp4', self.s3.objects)       # older MP4 replaced
        self.assertIn(hls_prefix + 'master.m3u8', self.s3.objects)        # HLS never deleted by an MP4 publish
        self.assertEqual((m.hls_prefix, m.duration_seconds, m.detected_duration_seconds), (hls_prefix, 120, 216))

    def test_cleanup_keeps_both_published_copies(self):
        from django.core.management import call_command
        m = self.material()
        hls_prefix = self.ready(m)
        mp4_prefix = self.mp4_ready(m)
        leftover = f'{self.hprefix}{m.pk.hex}/{"3" * 32}/optimized.mp4'
        self.s3.objects[leftover] = (b'x', 'video/mp4')
        call_command('convert_training_videos_hls', '--schema', self.schema, '--cleanup-orphans', '--apply',
                     stdout=io.StringIO())
        self.assertNotIn(leftover, self.s3.objects)
        self.assertIn(hls_prefix + 'master.m3u8', self.s3.objects)
        self.assertIn(mp4_prefix + 'optimized.mp4', self.s3.objects)
        self.s3.objects[leftover] = (b'x', 'video/mp4')
        TrainingMaterial.objects.filter(pk=m.pk).update(hls_status='pending')
        with mock.patch.object(tstorage, 'download_video', side_effect=ConnectionError('x')):
            hls.convert_material(m.pk, None)                              # start of a conversion cleans up
        self.assertNotIn(leftover, self.s3.objects)
        self.assertIn(hls_prefix + 'master.m3u8', self.s3.objects)
        self.assertIn(mp4_prefix + 'optimized.mp4', self.s3.objects)

    def test_reconvert_command_adds_only_the_missing_format(self):
        from django.core.management import call_command
        hls_only = self.material()
        self.ready(hls_only)
        has_mp4 = self.material()
        self.mp4_ready(has_mp4)
        out = io.StringIO()
        call_command('convert_training_videos_hls', '--schema', self.schema, stdout=out)          # dry run
        self.assertIn('use --reconvert for mp4', out.getvalue())
        self.assertIn('already converted (mp4)', out.getvalue())
        with mock.patch.object(hls, 'tools_available', return_value=True), \
                mock.patch.object(hls, 'convert_material', return_value='ready') as conv:
            call_command('convert_training_videos_hls', '--schema', self.schema, '--apply', stdout=io.StringIO())
            conv.assert_not_called()                                      # no --reconvert: nothing to do
            call_command('convert_training_videos_hls', '--schema', self.schema, '--reconvert', '--apply',
                         stdout=io.StringIO())
        self.assertEqual([c.args[0] for c in conv.call_args_list], [hls_only.pk])
        hls_only.refresh_from_db()
        self.assertEqual(hls_only.hls_status, 'pending')                  # claimed for conversion
        self.assertTrue(hls_only.hls_prefix)                              # its HLS stream is still published

    def test_another_companys_optimized_copy_is_never_served(self):
        m = self.material()
        TrainingMaterial.objects.filter(pk=m.pk).update(
            hls_status='ready', optimized_mp4={'prefix': f'tenant_other/training/hls/{m.pk.hex}/{"e" * 32}/',
                                               'name': '1080p'})
        m.refresh_from_db()
        src = self.source(m)
        self.assertEqual(src['version'], 'original')
        self.assertIn(m.video_object_key, src['url'])
        own = f'{self.hprefix}{m.pk.hex}/{"e" * 32}/optimized.mp4'
        self.assertTrue(tstorage.owns_hls_key(own))
        self.assertFalse(tstorage.owns_hls_key(f'{self.hprefix}{m.pk.hex}/optimized.mp4'))
        self.assertFalse(tstorage.owns_hls_key(f'tenant_other/training/hls/{m.pk.hex}/{"e" * 32}/optimized.mp4'))

    @skipUnless(REAL_FFMPEG, 'ffmpeg / ffprobe not installed')
    def test_an_mp4_without_fast_start_is_rejected(self):
        path = _os.path.join(self.tmp, 'slow.mp4')
        _subprocess.run([_FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=25', '-t', '3',
                         '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', path], check=True, timeout=60)
        self.assertFalse(hls.moov_before_mdat(path))
        with self.assertRaises(hls.HlsError):
            hls.validate_mp4(path, {'name': '180p', 'width': 320, 'height': 180}, 3.0, False)
