"""Performance Management & Appraisal Cycles — backend tests."""
from __future__ import annotations

import datetime
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, Permission, RolePermission
from apps.accounts.tests import _login
from apps.notifications.models import Notification
from apps.performance import services as svc
from apps.performance.models import Appraisal, AppraisalCycle, AppraisalEvent, Goal, GoalUpdate
from apps.performance.tasks import mark_overdue_goals, send_appraisal_reminders

ALL = ['performance.view', 'performance.manage_goals', 'performance.manage_feedback', 'performance.manage_templates',
       'performance.manage_cycles', 'performance.finalize', 'performance.view_reports']
TODAY = timezone.localdate()
D = lambda days: (TODAY + datetime.timedelta(days=days)).isoformat()  # noqa: E731
BANDS = [{'label': 'Unsatisfactory', 'min': 1, 'max': 1.49, 'achievement_from': 0},
         {'label': 'Needs Improvement', 'min': 1.5, 'max': 2.49, 'achievement_from': 60},
         {'label': 'Meets Expectations', 'min': 2.5, 'max': 3.49, 'achievement_from': 90},
         {'label': 'Exceeds Expectations', 'min': 3.5, 'max': 4.49, 'achievement_from': 100.01},
         {'label': 'Outstanding', 'min': 4.5, 'max': 5, 'achievement_from': 120}]
SECTIONS = [
    {'title': 'KPIs', 'weightage': 60, 'questions': [
        {'key': 'k1', 'text': 'Sales target', 'type': 'kpi', 'weightage': 50},
        {'key': 'k2', 'text': 'Quality', 'type': 'kpi', 'weightage': 50}]},
    {'title': 'Competencies', 'weightage': 40, 'questions': [
        {'key': 'c1', 'text': 'Teamwork', 'type': 'competency', 'weightage': 100},
        {'key': 't1', 'text': 'Comments', 'type': 'text', 'mandatory': False}]},
]


def only_modules(*on):
    return mock.patch('apps.tenants.models.Client.has_module', side_effect=lambda key: key in on)


class Base(TestCase):
    def setUp(self):
        cache.clear()
        # A --keepdb test company may predate these modules; switch every module on here and
        # let individual tests switch modules off with only_modules().
        p = mock.patch('apps.tenants.models.Client.has_module', side_effect=lambda key: True)
        p.start()
        self.addCleanup(p.stop)
        kw = {'onboarding_status': 'complete'}
        hr_role = make_role('pf_hr', permission_codenames=ALL)
        branch_role = make_role('pf_branch', permission_codenames=['performance.view', 'performance.manage_cycles',
                                                                   'performance.finalize', 'performance.manage_goals'])
        branch_role.can_manage_branch = True
        branch_role.save()
        mgr_role = make_role('pf_mgr', can_manage_team=True)
        emp_role = make_role('pf_emp')
        self.hr = make_user('pf.hr@test.com', role=hr_role, full_name='HR North', branch='North', employee_id='PH', **kw)
        self.badmin = make_user('pf.ba@test.com', role=branch_role, full_name='BA South', branch='South',
                                employee_id='PB', **kw)
        self.mgr = make_user('pf.mgr@test.com', role=mgr_role, full_name='Manager', branch='North', employee_id='PM', **kw)
        self.approver = make_user('pf.apr@test.com', role=mgr_role, full_name='Approver', branch='North',
                                  employee_id='PA', **kw)
        self.emp = make_user('pf.emp@test.com', role=emp_role, full_name='Asha', branch='North', department='Sales',
                             employee_id='PE1', reporting_manager=self.mgr, reporting_approver=self.approver, **kw)
        self.emp2 = make_user('pf.emp2@test.com', role=emp_role, full_name='Ravi', branch='North', department='Ops',
                              employee_id='PE2', reporting_manager=self.mgr, **kw)
        self.south = make_user('pf.south@test.com', role=emp_role, full_name='Kiran', branch='South',
                               department='Sales', employee_id='PE3', **kw)
        self.outsider = make_user('pf.out@test.com', role=emp_role, full_name='Other', branch='North',
                                  employee_id='PE4', **kw)
        self.clients = {}

    def api(self, user):
        if user.pk not in self.clients:
            cl = APIClient()
            _login(cl, user.email)
            self.clients[user.pk] = cl
        return self.clients[user.pk]

    # ── helpers ──
    def scale(self):
        r = self.api(self.hr).post(reverse('appraisal-scales'), {'name': '5 point', 'min_value': 1, 'max_value': 5,
                                                                 'bands': BANDS}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        return r.data['data']['id']

    def template(self, sections=None):
        r = self.api(self.hr).post(reverse('appraisal-templates'), {
            'name': 'Annual review', 'rating_scale': self.scale(), 'sections': sections or SECTIONS}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        return r.data['data']['id']

    def cycle(self, user=None, **extra):
        body = {'name': 'FY26', 'cycle_type': 'annual', 'period_start': D(-300), 'period_end': D(60),
                'template': self.template(), 'self_review_deadline': D(5), 'manager_review_deadline': D(10),
                'final_review_deadline': D(15), 'score_weights': {'evaluation': 60, 'competencies': 40, 'goals': 0},
                'branches': ['North']} | extra
        r = self.api(user or self.hr).post(reverse('appraisal-cycles'), body, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        return r.data['data']['id']

    def launch(self, cid, user=None):
        r = self.api(user or self.hr).post(reverse('appraisal-cycle-action', args=[cid, 'launch']), format='json')
        self.assertEqual(r.status_code, 200, r.data)
        return r

    def appraisal(self, cid, emp):
        return Appraisal.objects.get(cycle_id=cid, employee=emp)

    def act(self, user, a, action, body=None):
        return self.api(user).post(reverse('appraisal-record-action', args=[a.pk, action]), body or {}, format='json')

    def answers(self, **ratings):
        return [{'question_key': k, 'rating': v, 'comment': 'ok'} for k, v in ratings.items()]


# ══ Goals ════════════════════════════════════════════════════════════════════

class GoalTests(Base):
    def goal_body(self, **extra):
        return {'title': 'Close 10 deals', 'start_date': D(-10), 'due_date': D(30), 'measurement_type': 'numeric',
                'target_value': 10, 'weightage': 40, 'category': 'Sales'} | extra

    def test_manager_assigns_goal_to_reportee(self):
        r = self.api(self.mgr).post(reverse('performance-goals'), self.goal_body(employee_ids=[str(self.emp.pk)]),
                                    format='json')
        self.assertEqual(r.status_code, 201, r.data)
        g = Goal.objects.get(employee=self.emp)
        self.assertEqual(g.assigned_by, self.mgr)
        self.assertTrue(Notification.objects.filter(user=self.emp, module='performance', reference_id=str(g.pk)).exists())
        self.assertTrue(AuditLog.objects.filter(module='performance', action='goal_assigned', object_id=str(g.pk)).exists())

    def test_bulk_assign_by_department_within_scope(self):
        r = self.api(self.hr).post(reverse('performance-goals'), self.goal_body(departments=['Sales']), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        # HR (not branch-restricted) reaches both Sales employees; never itself.
        self.assertEqual(set(Goal.objects.values_list('employee__employee_id', flat=True)), {'PE1', 'PE3'})

    def test_branch_admin_bulk_assign_stays_in_branch(self):
        r = self.api(self.badmin).post(reverse('performance-goals'), self.goal_body(departments=['Sales']),
                                       format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(list(Goal.objects.values_list('employee__employee_id', flat=True)), ['PE3'])

    def test_unauthorized_assignment_denied(self):
        for user, target in ((self.emp, self.emp), (self.emp, self.emp2), (self.mgr, self.south),
                             (self.badmin, self.emp)):
            r = self.api(user).post(reverse('performance-goals'), self.goal_body(employee_ids=[str(target.pk)]),
                                    format='json')
            self.assertEqual(r.status_code, 403, (user.email, target.email))
        self.assertFalse(Goal.objects.exists())

    def test_goal_validation(self):
        cl, ids = self.api(self.mgr), [str(self.emp.pk)]
        cases = [self.goal_body(due_date=D(-20)), self.goal_body(weightage=120),
                 self.goal_body(measurement_type='percentage', target_value=150), self.goal_body(target_value=0),
                 self.goal_body(title='')]
        for body in cases:
            r = cl.post(reverse('performance-goals'), body | {'employee_ids': ids}, format='json')
            self.assertEqual(r.status_code, 400, body)

    def test_cycle_goal_weightage_cannot_exceed_100(self):
        cid = self.cycle(score_weights={'evaluation': 50, 'competencies': 0, 'goals': 50})
        cl, ids = self.api(self.mgr), [str(self.emp.pk)]
        self.assertEqual(cl.post(reverse('performance-goals'), self.goal_body(cycle=cid, weightage=70,
                                                                               employee_ids=ids), format='json').status_code, 201)
        r = cl.post(reverse('performance-goals'), self.goal_body(cycle=cid, weightage=40, employee_ids=ids), format='json')
        self.assertEqual(r.status_code, 400)

    def test_employee_updates_progress_but_not_targets(self):
        g = Goal.objects.create(employee=self.emp, title='G', start_date=TODAY, due_date=TODAY, target_value=10,
                                weightage=50, assigned_by=self.mgr)
        cl = self.api(self.emp)
        self.assertEqual(cl.patch(reverse('performance-goal-detail', args=[g.pk]), {'target_value': 1,
                                                                                    'weightage': 100}, format='json').status_code, 403)
        self.assertEqual(cl.post(reverse('performance-goal-progress', args=[g.pk]), {'progress': 130},
                                 format='json').status_code, 400)
        r = cl.post(reverse('performance-goal-progress', args=[g.pk]), {'progress': 100, 'actual_value': 12,
                                                                        'comment': 'Done'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        g.refresh_from_db()
        self.assertEqual((g.status, g.target_value, g.weightage), (Goal.STATUS_COMPLETED, Decimal('10'), Decimal('50')))
        self.assertEqual(r.data['data']['achievement'], '120.00')          # over-achievement allowed
        self.assertEqual(GoalUpdate.objects.filter(goal=g).count(), 1)

    def test_goal_visibility(self):
        g = Goal.objects.create(employee=self.emp, title='G', start_date=TODAY, due_date=TODAY, target_value=1)
        self.assertEqual(self.api(self.outsider).get(reverse('performance-goal-detail', args=[g.pk])).status_code, 403)
        self.assertEqual(self.api(self.badmin).get(reverse('performance-goal-detail', args=[g.pk])).status_code, 403)
        self.assertEqual(self.api(self.mgr).get(reverse('performance-goal-detail', args=[g.pk])).status_code, 200)
        mine = self.api(self.emp2).get(reverse('performance-my')).data['data']['goals']
        self.assertEqual(mine, [])

    def test_hr_lists_every_goal_in_scope(self):
        # Regression: HR's company-wide scope (an empty Q) was dropped when OR-ed with
        # "own / own reportees", so HR's goal list came back empty.
        for e in (self.emp, self.emp2, self.south):
            Goal.objects.create(employee=e, title=f'G {e.employee_id}', start_date=TODAY, due_date=TODAY, target_value=1)
        rows = self.api(self.hr).get(reverse('performance-goals')).data['data']
        self.assertEqual(rows['count'], 3)
        branch = self.api(self.badmin).get(reverse('performance-goals')).data['data']
        self.assertEqual([r['employee']['employee_id'] for r in branch['results']], ['PE3'])
        page = self.api(self.hr).get(reverse('performance-goals') + '?page_size=2&page=2').data['data']
        self.assertEqual((page['count'], len(page['results'])), (3, 1))
        self.assertEqual(self.api(self.hr).get(reverse('performance-goals') + '?search=PE2').data['data']['count'], 1)

    def test_hr_feedback_scope_all(self):
        from apps.performance.models import PerformanceFeedback
        PerformanceFeedback.objects.create(recipient=self.south, given_by=self.badmin, text='x')
        rows = self.api(self.hr).get(reverse('performance-feedback') + '?scope=all').data['data']['results']
        self.assertEqual(len(rows), 1)

    def test_overdue_task_marks_and_notifies_once(self):
        g = Goal.objects.create(employee=self.emp, title='Late', start_date=D(-20), due_date=D(-1), target_value=1)
        self.assertEqual(mark_overdue_goals()['overdue'], 1)
        g.refresh_from_db()
        self.assertEqual(g.status, Goal.STATUS_OVERDUE)
        self.assertEqual(mark_overdue_goals()['overdue'], 0)
        self.assertEqual(Notification.objects.filter(reference_id=str(g.pk)).count(), 1)

    def test_feedback_rules(self):
        url = reverse('performance-feedback')
        self.assertEqual(self.api(self.mgr).post(url, {'recipient': str(self.emp.pk), 'text': 'Great quarter',
                                                       'feedback_type': 'appreciation'}, format='json').status_code, 201)
        self.assertEqual(self.api(self.emp).post(url, {'recipient': str(self.emp2.pk), 'text': 'x'},
                                                 format='json').status_code, 403)
        self.assertEqual(self.api(self.emp).post(url, {'recipient': str(self.emp.pk), 'text': 'x'},
                                                 format='json').status_code, 400)
        received = self.api(self.emp).get(url + '?scope=received').data['data']['results']
        self.assertEqual(len(received), 1)


# ══ Templates and cycles ═════════════════════════════════════════════════════

class TemplateCycleTests(Base):
    def test_template_weightage_must_total_100(self):
        sid = self.scale()
        bad_sections = [dict(SECTIONS[0], weightage=50), SECTIONS[1]]
        bad_questions = [dict(SECTIONS[0], questions=[dict(SECTIONS[0]['questions'][0], weightage=70),
                                                     SECTIONS[0]['questions'][1]]), SECTIONS[1]]
        for sections in (bad_sections, bad_questions, []):
            r = self.api(self.hr).post(reverse('appraisal-templates'), {'name': 'X', 'rating_scale': sid,
                                                                        'sections': sections}, format='json')
            self.assertEqual(r.status_code, 400, sections)

    def test_overlapping_rating_bands_rejected(self):
        r = self.api(self.hr).post(reverse('appraisal-scales'), {'name': 'Bad', 'min_value': 1, 'max_value': 5,
                                   'bands': [{'label': 'A', 'min': 1, 'max': 3}, {'label': 'B', 'min': 2, 'max': 5}]},
                                   format='json')
        self.assertEqual(r.status_code, 400)

    def test_only_template_managers_can_create(self):
        r = self.api(self.badmin).post(reverse('appraisal-scales'), {'name': 'S', 'bands': BANDS}, format='json')
        self.assertEqual(r.status_code, 403)

    def test_launch_creates_one_appraisal_per_eligible_employee(self):
        cid = self.cycle()
        self.launch(cid)
        north = {'PH', 'PM', 'PA', 'PE1', 'PE2', 'PE4'}
        self.assertEqual(set(Appraisal.objects.filter(cycle_id=cid).values_list('employee__employee_id', flat=True)),
                         north)
        a = self.appraisal(cid, self.emp)
        self.assertEqual((a.manager, a.final_reviewer, a.stage), (self.mgr, self.approver, Appraisal.STAGE_SELF))
        # Relaunch is refused and duplicates are impossible.
        r = self.api(self.hr).post(reverse('appraisal-cycle-action', args=[cid, 'launch']), format='json')
        self.assertEqual(r.status_code, 400)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Appraisal.objects.create(cycle_id=cid, employee=self.emp, stage=Appraisal.STAGE_SELF)

    def test_template_edit_after_launch_keeps_cycle_snapshot(self):
        cid = self.cycle()
        self.launch(cid)
        c = AppraisalCycle.objects.get(pk=cid)
        new = [dict(SECTIONS[0], title='Renamed'), SECTIONS[1]]
        r = self.api(self.hr).patch(reverse('appraisal-template-detail', args=[c.template_id]), {'sections': new},
                                    format='json')
        self.assertEqual(r.status_code, 200, r.data)
        c.refresh_from_db()
        self.assertEqual(c.template_snapshot['sections'][0]['title'], 'KPIs')

    def test_launched_cycle_edit_rules(self):
        cid = self.cycle()
        self.launch(cid)
        url, cl = reverse('appraisal-cycle-detail', args=[cid]), self.api(self.hr)
        self.assertEqual(cl.patch(url, {'score_weights': {'evaluation': 100}}, format='json').status_code, 400)
        self.assertEqual(cl.patch(url, {'branches': []}, format='json').status_code, 400)
        self.assertEqual(cl.patch(url, {'self_review_deadline': D(4)}, format='json').status_code, 400)   # earlier
        self.assertEqual(cl.patch(url, {'self_review_deadline': D(7)}, format='json').status_code, 200)   # extended

    def test_weights_and_deadline_validation(self):
        cl = self.api(self.hr)
        base = {'name': 'C', 'period_start': D(-10), 'period_end': D(10), 'template': self.template()}
        for extra in ({'score_weights': {'evaluation': 50, 'competencies': 20}},
                      {'self_review_deadline': D(9), 'manager_review_deadline': D(3)},
                      {'period_end': D(-20)}):
            self.assertEqual(cl.post(reverse('appraisal-cycles'), base | extra, format='json').status_code, 400, extra)

    def test_cancel_requires_reason_and_keeps_records(self):
        cid = self.cycle()
        self.launch(cid)
        url = reverse('appraisal-cycle-action', args=[cid, 'cancel'])
        self.assertEqual(self.api(self.hr).post(url, {}, format='json').status_code, 400)
        self.assertEqual(self.api(self.hr).post(url, {'reason': 'Restructure'}, format='json').status_code, 200)
        self.assertEqual(Appraisal.objects.filter(cycle_id=cid, stage=Appraisal.STAGE_CANCELLED).count(), 6)
        self.assertTrue(AuditLog.objects.filter(module='appraisal', action='cycle_cancel').exists())

    def test_branch_admin_cycle_limited_to_own_branch(self):
        cid = self.cycle(user=self.badmin, branches=['North', 'South'])
        self.assertEqual(AppraisalCycle.objects.get(pk=cid).branches, ['South'])

    # ── deleting rating scales / review templates ──
    def _del(self, kind, pk, user=None):
        return self.api(user or self.hr).delete(reverse(f'appraisal-{kind}-detail', args=[pk]))

    def test_unused_template_and_scale_can_be_deleted_with_audit(self):
        from apps.performance.models import RatingScale, ReviewTemplate
        tid = self.template()
        sid = ReviewTemplate.objects.get(pk=tid).rating_scale_id
        r = self._del('template', tid)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertFalse(ReviewTemplate.objects.filter(pk=tid).exists())
        r = self._del('scale', sid)                         # no template uses it any more
        self.assertEqual(r.status_code, 200, r.data)
        self.assertFalse(RatingScale.objects.filter(pk=sid).exists())
        for action, pk in (('template_deleted', tid), ('scale_deleted', sid)):
            log = AuditLog.objects.get(module='appraisal', action=action, object_id=str(pk))
            self.assertEqual((log.user, log.changes['name']), (self.hr, 'Annual review' if 'template' in action
                                                               else '5 point'))
        names = {s['id'] for s in self.api(self.hr).get(reverse('appraisal-scales')).data['data']}
        self.assertNotIn(str(sid), names)

    def test_scale_used_by_a_template_cannot_be_deleted_but_can_be_deactivated(self):
        from apps.performance.models import RatingScale, ReviewTemplate
        tid = self.template()
        sid = ReviewTemplate.objects.get(pk=tid).rating_scale_id
        r = self._del('scale', sid)
        self.assertEqual(r.status_code, 409)
        self.assertTrue(r.data['data']['in_use'])
        self.assertEqual(r.data['data']['templates'], 1)
        self.assertIn('Deactivate', r.data['message'])
        self.assertTrue(RatingScale.objects.filter(pk=sid).exists())
        self.assertFalse(AuditLog.objects.filter(action='scale_deleted').exists())
        r = self.api(self.hr).patch(reverse('appraisal-scale-detail', args=[sid]), {'is_active': False}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertFalse(RatingScale.objects.get(pk=sid).is_active)
        self.assertEqual(ReviewTemplate.objects.get(pk=tid).rating_scale_id, sid)   # association kept

    def test_template_used_by_a_draft_cycle_cannot_be_deleted(self):
        from apps.performance.models import ReviewTemplate
        cid = self.cycle()
        tid = AppraisalCycle.objects.get(pk=cid).template_id
        r = self._del('template', tid)
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.data['data']['cycles'], 1)
        self.assertTrue(ReviewTemplate.objects.filter(pk=tid).exists())
        self.assertEqual(AppraisalCycle.objects.get(pk=cid).template_id, tid)
        r = self.api(self.hr).patch(reverse('appraisal-template-detail', args=[tid]), {'is_active': False},
                                    format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertFalse(ReviewTemplate.objects.get(pk=tid).is_active)

    def test_launched_cycle_snapshot_protects_its_scale_and_records(self):
        """A launched cycle's frozen snapshot still counts as a use of its scale, even after the
        template moved to another scale; appraisals and the snapshot stay untouched."""
        from apps.performance.models import RatingScale
        cid = self.cycle()
        self.launch(cid)
        c = AppraisalCycle.objects.get(pk=cid)
        old_scale, snapshot = c.template.rating_scale_id, c.template_snapshot
        appraisals = Appraisal.objects.filter(cycle_id=cid).count()
        r = self.api(self.hr).patch(reverse('appraisal-template-detail', args=[c.template_id]),
                                    {'rating_scale': self.scale()}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        r = self._del('scale', old_scale)
        self.assertEqual(r.status_code, 409)
        self.assertEqual((r.data['data']['templates'], r.data['data']['cycles']), (0, 1))
        self.assertEqual(self._del('template', c.template_id).status_code, 409)
        self.assertTrue(RatingScale.objects.filter(pk=old_scale).exists())
        c.refresh_from_db()
        self.assertEqual(c.template_snapshot, snapshot)
        self.assertEqual(Appraisal.objects.filter(cycle_id=cid).count(), appraisals)

    def test_only_template_managers_can_delete(self):
        from apps.performance.models import RatingScale, ReviewTemplate
        tid = self.template()
        sid = ReviewTemplate.objects.get(pk=tid).rating_scale_id
        spare = self.scale()
        for user in (self.badmin, self.emp, self.mgr):
            self.assertEqual(self._del('template', tid, user).status_code, 403, user.email)
            self.assertEqual(self._del('scale', spare, user).status_code, 403, user.email)
        self.assertIn(APIClient().delete(reverse('appraisal-scale-detail', args=[spare])).status_code, (401, 403))
        self.assertTrue(ReviewTemplate.objects.filter(pk=tid).exists())
        self.assertTrue(RatingScale.objects.filter(pk__in=[sid, spare]).count() == 2)

    def test_deleting_a_missing_record_is_404(self):
        import uuid as _uuid
        self.assertEqual(self._del('scale', _uuid.uuid4()).status_code, 404)
        self.assertEqual(self._del('template', _uuid.uuid4()).status_code, 404)


class SetupTenantIsolationTests(Base):
    """Rating scales and review templates belong to one company: another company can neither see nor
    delete them (a second company schema is created and migrated here, as in the accounts tests)."""

    OTHER_CODE = 'PFISOB'
    OTHER_SCHEMA = 'tenant_pfisob_test'

    @classmethod
    def setUpClass(cls):
        from django_tenants.utils import get_public_schema_name, schema_context
        from apps.performance.models import RatingScale, ReviewTemplate
        from apps.tenants.models import ALL_MODULES, Client as ClientModel
        with schema_context(get_public_schema_name()):
            stale = ClientModel.objects.filter(company_code=cls.OTHER_CODE).first()
            if stale:                       # left over from an interrupted --keepdb run
                stale.delete(force_drop=True)
            cls.other = ClientModel(schema_name=cls.OTHER_SCHEMA, company_code=cls.OTHER_CODE,
                                    company_name='Appraisal Isolation Co', enabled_modules=list(ALL_MODULES),
                                    is_active=True)
            cls.other.save()
        try:
            with cls.other:
                s = RatingScale.objects.create(name='Other company scale', bands=BANDS)
                cls.other_scale = s.pk
                cls.other_template = ReviewTemplate.objects.create(name='Other company template', rating_scale=s,
                                                                   sections=SECTIONS).pk
            super().setUpClass()
        except Exception:
            cls._drop_other()
            raise

    @classmethod
    def tearDownClass(cls):
        try:
            super().tearDownClass()
        finally:
            cls._drop_other()

    @classmethod
    def _drop_other(cls):
        from django_tenants.utils import get_public_schema_name, schema_context
        with schema_context(get_public_schema_name()):
            cls.other.delete(force_drop=True)

    def test_other_companys_setup_is_invisible_and_cannot_be_deleted(self):
        from apps.performance.models import RatingScale, ReviewTemplate
        cl = self.api(self.hr)
        self.assertNotIn(str(self.other_scale), {s['id'] for s in cl.get(reverse('appraisal-scales')).data['data']})
        self.assertNotIn(str(self.other_template),
                         {t['id'] for t in cl.get(reverse('appraisal-templates')).data['data']})
        self.assertEqual(cl.delete(reverse('appraisal-template-detail', args=[self.other_template])).status_code, 404)
        self.assertEqual(cl.delete(reverse('appraisal-scale-detail', args=[self.other_scale])).status_code, 404)
        with self.other:
            self.assertTrue(ReviewTemplate.objects.filter(pk=self.other_template).exists())
            self.assertTrue(RatingScale.objects.filter(pk=self.other_scale).exists())


# ══ Workflow ═════════════════════════════════════════════════════════════════

class WorkflowTests(Base):
    def setUp(self):
        super().setUp()
        self.cid = self.cycle()
        self.launch(self.cid)
        self.a = self.appraisal(self.cid, self.emp)

    def test_full_workflow_scores_and_notifications(self):
        # Mandatory questions are enforced.
        self.assertEqual(self.act(self.emp, self.a, 'submit', {'answers': self.answers(k1=4)}).status_code, 400)
        r = self.act(self.emp, self.a, 'submit', {'answers': self.answers(k1=4, k2=4, c1=4)})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['data']['stage'], Appraisal.STAGE_MANAGER)
        self.assertTrue(Notification.objects.filter(user=self.mgr, notification_type='appraisal_self_submitted').exists())

        # The browser's score is ignored; the backend calculates.
        r = self.act(self.mgr, self.a, 'submit', {'answers': self.answers(k1=4, k2=5, c1=3), 'final_score': 5})
        self.assertEqual(r.status_code, 200, r.data)
        self.a.refresh_from_db()
        self.assertEqual((self.a.stage, self.a.evaluation_score, self.a.competency_score, self.a.final_score),
                         (Appraisal.STAGE_FINAL, Decimal('4.50'), Decimal('3.00'), Decimal('3.90')))
        self.assertTrue(Notification.objects.filter(user=self.approver,
                                                    notification_type='appraisal_final_pending').exists())

        # Employee cannot see manager ratings or scores before finalization.
        d = self.api(self.emp).get(reverse('appraisal-record-detail', args=[self.a.pk])).data['data']
        self.assertIsNone(d['scores'])
        self.assertEqual({x['role'] for x in d['answers']}, {'self'})

        r = self.act(self.approver, self.a, 'submit', {'answers': [{'question_key': 'c1', 'rating': 4}]})
        self.assertEqual(r.status_code, 200, r.data)
        self.a.refresh_from_db()
        self.assertEqual((self.a.stage, self.a.final_score, self.a.final_label),
                         (Appraisal.STAGE_FINALIZED, Decimal('4.30'), 'Exceeds Expectations'))
        self.assertTrue(Notification.objects.filter(user=self.emp, notification_type='appraisal_finalized').exists())

        r = self.act(self.emp, self.a, 'acknowledge', {'comment': 'Thanks'})
        self.assertEqual(r.status_code, 200, r.data)
        self.a.refresh_from_db()
        self.assertEqual(self.a.stage, Appraisal.STAGE_ACKNOWLEDGED)
        self.assertEqual(list(self.a.events.values_list('action', flat=True)),
                         ['launched', 'self_submitted', 'manager_submitted', 'finalized', 'acknowledged'])
        self.assertTrue(AuditLog.objects.filter(module='appraisal', action='appraisal_submit',
                                                object_id=str(self.a.pk)).exists())

    def test_invalid_transitions(self):
        self.assertEqual(self.act(self.mgr, self.a, 'submit', {'answers': self.answers(k1=1, k2=1, c1=1)}).status_code, 403)
        self.assertEqual(self.act(self.emp, self.a, 'acknowledge').status_code, 400)
        self.act(self.emp, self.a, 'submit', {'answers': self.answers(k1=3, k2=3, c1=3)})
        self.assertEqual(self.act(self.emp, self.a, 'submit').status_code, 403)          # no double submit
        self.assertEqual(self.act(self.emp, self.a, 'save', {'answers': self.answers(k1=5)}).status_code, 403)
        self.assertEqual(self.act(self.approver, self.a, 'submit').status_code, 403)     # not their stage yet
        self.assertEqual(self.act(self.outsider, self.a, 'submit').status_code, 403)
        self.assertEqual(self.act(self.emp, self.a, 'save', {'answers': self.answers(k1=9)}).status_code, 403)

    def test_rating_out_of_scale_rejected(self):
        self.assertEqual(self.act(self.emp, self.a, 'save', {'answers': self.answers(k1=9)}).status_code, 400)

    def test_return_needs_comment_and_goes_back(self):
        self.act(self.emp, self.a, 'submit', {'answers': self.answers(k1=3, k2=3, c1=3)})
        self.assertEqual(self.act(self.mgr, self.a, 'return', {'comment': ' '}).status_code, 400)
        r = self.act(self.mgr, self.a, 'return', {'comment': 'Add evidence for K1'})
        self.assertEqual(r.status_code, 200, r.data)
        self.a.refresh_from_db()
        self.assertEqual(self.a.stage, Appraisal.STAGE_SELF)
        self.assertTrue(Notification.objects.filter(user=self.emp, notification_type='appraisal_returned').exists())

    def test_no_self_review_at_manager_or_hr_stage(self):
        own = self.appraisal(self.cid, self.hr)          # HR is in the cycle too
        self.act(self.hr, own, 'submit', {'answers': self.answers(k1=3, k2=3, c1=3)})
        own.refresh_from_db()
        own.stage = Appraisal.STAGE_FINAL
        own.save()
        self.assertEqual(self.act(self.hr, own, 'submit').status_code, 403)
        self.assertEqual(svc.actor_role(self.hr, own), None)

    def test_reporting_approver_missing_falls_back_to_hr(self):
        a2 = self.appraisal(self.cid, self.emp2)           # no reporting approver
        self.assertIsNone(a2.final_reviewer)
        self.act(self.emp2, a2, 'submit', {'answers': self.answers(k1=3, k2=3, c1=3)})
        self.act(self.mgr, a2, 'submit', {'answers': self.answers(k1=3, k2=3, c1=3)})
        self.assertTrue(Notification.objects.filter(user=self.hr, notification_type='appraisal_final_pending').exists())
        self.assertEqual(self.act(self.approver, a2, 'submit').status_code, 403)
        self.assertEqual(self.act(self.hr, a2, 'submit').status_code, 200)

    def test_hr_covers_missing_manager(self):
        a = self.appraisal(self.cid, self.outsider)        # no reporting manager
        self.act(self.outsider, a, 'submit', {'answers': self.answers(k1=3, k2=3, c1=3)})
        self.assertEqual(self.act(self.mgr, a, 'submit').status_code, 403)
        self.assertEqual(self.act(self.hr, a, 'submit', {'answers': self.answers(k1=3, k2=3, c1=3)}).status_code, 200)

    def _finalize(self):
        self.act(self.emp, self.a, 'submit', {'answers': self.answers(k1=4, k2=4, c1=4)})
        self.act(self.mgr, self.a, 'submit', {'answers': self.answers(k1=4, k2=4, c1=4)})
        self.act(self.approver, self.a, 'submit')
        self.a.refresh_from_db()

    def test_finalized_is_protected_and_reopen_keeps_history(self):
        self._finalize()
        self.assertEqual(self.a.final_score, Decimal('4.00'))
        self.assertEqual(self.act(self.mgr, self.a, 'save', {'answers': self.answers(k1=1)}).status_code, 403)
        self.assertEqual(self.act(self.emp, self.a, 'reopen', {'reason': 'x'}).status_code, 403)
        self.assertEqual(self.act(self.approver, self.a, 'reopen', {'reason': 'x'}).status_code, 403)
        self.assertEqual(self.act(self.hr, self.a, 'reopen', {}).status_code, 400)
        r = self.act(self.hr, self.a, 'reopen', {'reason': 'Rating dispute upheld'})
        self.assertEqual(r.status_code, 200, r.data)
        self.a.refresh_from_db()
        self.assertEqual((self.a.stage, self.a.reopen_count), (Appraisal.STAGE_FINAL, 1))
        ev = AppraisalEvent.objects.get(appraisal=self.a, action='reopened')
        self.assertEqual(ev.comment, 'Rating dispute upheld')
        self.assertEqual(ev.data['previous']['final_score'], '4.00')
        self.assertEqual(len(ev.data['previous']['answers']), 6)

    def test_scope_branch_admin_and_managers(self):
        self.assertEqual(self.api(self.badmin).get(reverse('appraisal-record-detail', args=[self.a.pk])).status_code, 403)
        rows = self.api(self.badmin).get(reverse('appraisal-records')).data['data']['results']
        self.assertEqual(rows, [])                       # South has nobody in this North cycle
        self.assertEqual(self.api(self.outsider).get(reverse('appraisal-record-detail', args=[self.a.pk])).status_code, 403)
        self.assertEqual(self.api(self.emp2).get(reverse('appraisal-record-detail', args=[self.a.pk])).status_code, 403)
        self.assertEqual(self.api(self.mgr).get(reverse('appraisal-records')).status_code, 403)   # not HR
        mine = self.api(self.mgr).get(reverse('appraisal-my')).data['data']
        self.assertEqual({r['employee']['employee_id'] for r in mine['team']}, {'PE1', 'PE2'})

    def test_reminders_once_per_stage(self):
        AppraisalCycle.objects.filter(pk=self.cid).update(self_review_deadline=TODAY + datetime.timedelta(days=1))
        first = send_appraisal_reminders()['reminded']
        self.assertGreater(first, 0)
        self.assertEqual(send_appraisal_reminders()['reminded'], 0)


# ══ Rating calculation ═══════════════════════════════════════════════════════

class RatingTests(Base):
    def test_goal_component_capped_and_separate(self):
        cid = self.cycle(score_weights={'evaluation': 50, 'competencies': 0, 'goals': 50},
                         goal_achievement_cap=120, self_review_enabled=False)
        self.launch(cid)
        Goal.objects.create(employee=self.emp, cycle_id=cid, title='Revenue', start_date=TODAY, due_date=TODAY,
                            target_value=100, actual_value=150, weightage=100, evidence='Signed orders',
                            verification_status=Goal.VERIFY_VERIFIED, verified_value=150, verified_by=self.mgr)
        a = self.appraisal(cid, self.emp)
        self.act(self.mgr, a, 'submit', {'answers': self.answers(k1=3, k2=3, c1=3)})
        a.refresh_from_db()
        self.assertEqual((a.goal_achievement, a.goal_score, a.evaluation_score, a.final_score),
                         (Decimal('120.00'), Decimal('5.00'), Decimal('3.00'), Decimal('4.00')))

    def test_label_boundaries(self):
        scale = {'bands': BANDS}
        self.assertEqual(svc.label_for(Decimal('4.50'), scale), 'Outstanding')
        self.assertEqual(svc.label_for(Decimal('3.49'), scale), 'Meets Expectations')
        self.assertEqual(svc.label_for(None, scale), '')


# ══ Modules, permissions, tenants ════════════════════════════════════════════

class ModuleAndTenantTests(Base):
    def test_each_module_is_independent(self):
        with only_modules('appraisal'):
            self.assertEqual(self.api(self.emp).get(reverse('performance-my')).status_code, 403)
            self.assertEqual(self.api(self.emp).get(reverse('appraisal-my')).status_code, 200)
        with only_modules('performance'):
            self.assertEqual(self.api(self.emp).get(reverse('performance-my')).status_code, 200)
            self.assertEqual(self.api(self.emp).get(reverse('appraisal-my')).status_code, 403)
        with only_modules():
            self.assertEqual(self.api(self.emp).get(reverse('performance-my')).status_code, 403)
            self.assertEqual(self.api(self.emp).get(reverse('appraisal-my')).status_code, 403)

    def test_appraisals_without_performance_module(self):
        with only_modules('appraisal'):
            r = self.api(self.hr).post(reverse('appraisal-cycles'), {
                'name': 'Q1', 'period_start': D(-10), 'period_end': D(10), 'template': self.template(),
                'score_weights': {'evaluation': 50, 'goals': 50}}, format='json')
            self.assertEqual(r.status_code, 400)          # goals need Performance Management
            cid = self.cycle(self_review_enabled=False)
            self.launch(cid)
            a = self.appraisal(cid, self.emp)
            d = self.api(self.mgr).get(reverse('appraisal-record-detail', args=[a.pk])).data['data']
            self.assertEqual(d['goals'], [])

    def test_disabling_module_keeps_records(self):
        g = Goal.objects.create(employee=self.emp, title='Kept', start_date=TODAY, due_date=TODAY, target_value=1)
        with only_modules():
            self.assertEqual(self.api(self.emp).get(reverse('performance-goal-detail', args=[g.pk])).status_code, 403)
        self.assertTrue(Goal.objects.filter(pk=g.pk).exists())
        self.assertEqual(self.api(self.emp).get(reverse('performance-goal-detail', args=[g.pk])).status_code, 200)

    def test_token_for_another_company_is_rejected(self):
        from rest_framework_simplejwt.tokens import AccessToken

        class _Rollback(Exception):
            pass

        token = AccessToken.for_user(self.emp)
        token['company_schema'] = 'tenant_othercompany'
        cl = APIClient()
        cl.cookies['royal_access_token'] = str(token)
        resp = None
        try:
            with transaction.atomic():
                resp = cl.get(reverse('appraisal-my'))
                raise _Rollback
        except _Rollback:
            pass
        self.assertEqual(resp.status_code, 401)

    def test_permissions_seeded_without_role_grants(self):
        self.assertEqual(Permission.objects.filter(codename__in=ALL).count(), len(ALL))
        granted = RolePermission.objects.filter(permission__codename__in=ALL).exclude(
            role__name__in=['pf_hr', 'pf_branch']).count()
        self.assertEqual(granted, 0)

    def test_plain_employee_has_no_hr_access(self):
        cl = self.api(self.emp)
        for name in ('appraisal-cycles', 'appraisal-records', 'appraisal-dashboard', 'appraisal-reports',
                     'appraisal-templates', 'performance-dashboard', 'performance-reports'):
            self.assertEqual(cl.get(reverse(name)).status_code, 403, name)

    def test_reports_csv_export(self):
        cid = self.cycle()
        self.launch(cid)
        r = self.api(self.hr).get(reverse('appraisal-reports') + '?export=csv')
        self.assertEqual(r.status_code, 200)
        self.assertIn('text/csv', r['Content-Type'])
        self.assertIn(b'Asha', r.content)


# ══ Achievement validation, verification, locking, rating mapping ════════════

class AchievementTests(Base):
    def setUp(self):
        super().setUp()
        self.g = Goal.objects.create(employee=self.emp, title='Deals', start_date=D(-5), due_date=D(30),
                                     target_value=10, weightage=100, assigned_by=self.mgr)

    def progress(self, user, goal=None, **body):
        return self.api(user).post(reverse('performance-goal-progress', args=[(goal or self.g).pk]), body, format='json')

    def verify(self, user, goal=None, **body):
        return self.api(user).post(reverse('performance-goal-verify', args=[(goal or self.g).pk]), body, format='json')

    def test_progress_is_calculated_from_actual(self):
        r = self.progress(self.emp, actual_value=5)
        self.assertEqual((r.data['data']['progress'], r.data['data']['achievement']), ('50.00', '50.00'))
        r = self.progress(self.emp, actual_value=12, progress=3)          # a typed progress is ignored
        d = r.data['data']
        self.assertEqual((d['progress'], d['achievement'], d['status']), ('100.00', '120.00', 'completed'))

    def test_upper_limit_and_review_threshold_boundaries(self):
        self.assertEqual(self.progress(self.emp, actual_value=50.01, comment='x').status_code, 400)   # > 500%
        self.assertEqual(self.progress(self.emp, actual_value=15).status_code, 200)                  # = 150%: no evidence
        self.assertEqual(self.progress(self.emp, actual_value=15.01).status_code, 400)               # > 150% needs evidence
        r = self.progress(self.emp, actual_value=50, comment='Signed contracts attached')            # = 500%
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['data']['achievement'], '500.00')

    def test_invalid_values(self):
        for value in (-1, 'abc', '1.234', '1e20', None, ''):
            self.assertEqual(self.progress(self.emp, actual_value=value).status_code, 400, value)
        no_target = Goal.objects.create(employee=self.emp, title='No target', start_date=TODAY, due_date=TODAY)
        self.assertEqual(self.progress(self.emp, no_target, actual_value=1).status_code, 400)

    def test_percentage_milestone_and_yes_no(self):
        pct = Goal.objects.create(employee=self.emp, title='CSAT', start_date=TODAY, due_date=D(9),
                                  measurement_type='percentage', target_value=80)
        self.assertEqual(self.progress(self.emp, pct, actual_value=101).status_code, 400)
        self.assertEqual(self.progress(self.emp, pct, actual_value=100).data['data']['achievement'], '125.00')
        ms = Goal.objects.create(employee=self.emp, title='Launch', start_date=TODAY, due_date=D(9),
                                 measurement_type='milestone')
        self.assertEqual(self.progress(self.emp, ms, progress=120).status_code, 400)
        self.assertEqual(self.progress(self.emp, ms, progress=40).data['data']['progress'], '40.00')
        yn = Goal.objects.create(employee=self.emp, title='Certified', start_date=TODAY, due_date=D(9),
                                 measurement_type='yes_no')
        self.assertEqual(self.progress(self.emp, yn, progress=50).status_code, 400)
        self.assertEqual(self.progress(self.emp, yn, progress=100).data['data']['status'], 'completed')

    def test_verification_rules(self):
        self.progress(self.emp, actual_value=8)
        self.assertEqual(self.verify(self.emp).status_code, 403)                       # not their own
        self.assertEqual(self.verify(self.outsider).status_code, 403)
        self.assertEqual(self.verify(self.mgr, verified_value=7).status_code, 400)     # correction needs a reason
        r = self.verify(self.mgr, verified_value=7, note='Two deals not closed yet')
        self.assertEqual(r.status_code, 200, r.data)
        d = r.data['data']
        self.assertEqual((d['verification_status'], d['reported_value'], d['verified_value'],
                          d['verified_achievement'], d['counted_achievement']),
                         ('verified', '8.00', '7.00', '70.00', '70.00'))
        self.assertTrue(AuditLog.objects.filter(module='performance', action='goal_verified').exists())
        # The employee changes the value: the verification is invalidated.
        d = self.progress(self.emp, actual_value=9).data['data']
        self.assertEqual((d['verification_status'], d['verified_value']), ('pending', None))
        # Confirming the reported value needs no reason; above the review threshold it needs evidence.
        self.assertEqual(self.verify(self.mgr).data['data']['verified_value'], '9.00')
        self.assertEqual(self.verify(self.mgr, verified_value=20, note='').status_code, 400)
        self.assertEqual(self.verify(self.mgr, verified_value=20, note='Audited by finance').status_code, 200)

    def test_company_settings(self):
        url = reverse('performance-settings')
        d = self.api(self.emp).get(url).data['data']
        self.assertEqual((d['review_threshold'], d['upper_limit'], d['scoring_cap']), ('150.00', '500.00', '120.00'))
        self.assertEqual(self.api(self.emp).patch(url, {'upper_limit': 300}, format='json').status_code, 403)
        self.assertEqual(self.api(self.badmin).patch(url, {'upper_limit': 300}, format='json').status_code, 403)
        for bad in ({'review_threshold': 400, 'upper_limit': 300}, {'scoring_cap': 600}, {'scoring_cap': 90},
                    {'upper_limit': 'x'}):
            self.assertEqual(self.api(self.hr).patch(url, bad, format='json').status_code, 400, bad)
        self.assertEqual(self.api(self.hr).patch(url, {'upper_limit': 200}, format='json').status_code, 200)
        # A goal outside any cycle uses the company default.
        self.assertEqual(self.progress(self.emp, actual_value=21, comment='x').status_code, 400)   # 210% > 200%
        self.assertEqual(self.progress(self.emp, actual_value=20, comment='x').status_code, 200)

    def test_cycle_override_thresholds(self):
        cid = self.cycle(upper_limit=300, score_weights={'evaluation': 50, 'competencies': 0, 'goals': 50})
        r = self.api(self.hr).post(reverse('appraisal-cycles'), {
            'name': 'Bad', 'period_start': D(-10), 'period_end': D(10), 'template': self.template(),
            'review_threshold': 400, 'upper_limit': 300}, format='json')
        self.assertEqual(r.status_code, 400)
        self.g.cycle_id = cid
        self.g.save()
        self.assertEqual(self.progress(self.emp, actual_value=31, comment='x').status_code, 400)   # 310% > 300%
        self.assertEqual(self.progress(self.emp, actual_value=30, comment='x').status_code, 200)

    def test_scale_achievement_ranges_validation(self):
        url = reverse('appraisal-scales')
        partial = [dict(BANDS[0]), {k: v for k, v in BANDS[1].items() if k != 'achievement_from'}] + BANDS[2:]
        not_zero = [dict(BANDS[0], achievement_from=10)] + BANDS[1:]
        decreasing = BANDS[:2] + [dict(BANDS[2], achievement_from=50)] + BANDS[3:]
        for bands in (partial, not_zero, decreasing):
            r = self.api(self.hr).post(url, {'name': 'S', 'bands': bands}, format='json')
            self.assertEqual(r.status_code, 400, bands)

    def test_rating_mapping_defaults(self):
        scale = {'min': '1', 'max': '5', 'bands': [{k: str(v) for k, v in b.items()} for b in BANDS]}
        cases = {59.99: 'Unsatisfactory', 60: 'Needs Improvement', 89.99: 'Needs Improvement',
                 90: 'Meets Expectations', 100: 'Meets Expectations', 110: 'Exceeds Expectations',
                 119.99: 'Exceeds Expectations', 120: 'Outstanding'}
        for ach, label in cases.items():
            score = svc.goal_score_for(Decimal(str(ach)), scale)
            self.assertEqual(svc.label_for(score, scale), label, (ach, score))
        self.assertEqual(svc.goal_score_for(Decimal('120'), scale), Decimal('5.00'))

    def test_launch_requires_achievement_ranges_when_goals_count(self):
        sid = self.api(self.hr).post(reverse('appraisal-scales'), {
            'name': 'Plain', 'bands': [{k: v for k, v in b.items() if k != 'achievement_from'} for b in BANDS]},
            format='json').data['data']['id']
        tid = self.api(self.hr).post(reverse('appraisal-templates'), {'name': 'T', 'rating_scale': sid,
                                     'sections': SECTIONS}, format='json').data['data']['id']
        cid = self.api(self.hr).post(reverse('appraisal-cycles'), {
            'name': 'C', 'period_start': D(-10), 'period_end': D(10), 'template': tid, 'self_review_deadline': D(3),
            'score_weights': {'evaluation': 50, 'goals': 50}, 'branches': ['North']}, format='json').data['data']['id']
        r = self.api(self.hr).post(reverse('appraisal-cycle-action', args=[cid, 'launch']), format='json')
        self.assertEqual(r.status_code, 400)


class GoalAppraisalTests(Base):
    """Locking, verification before review, verified-only scoring, freezing and reopening."""

    def setUp(self):
        super().setUp()
        self.cid = self.cycle(score_weights={'evaluation': 50, 'competencies': 0, 'goals': 50})
        self.g = Goal.objects.create(employee=self.emp, cycle_id=self.cid, title='Deals', start_date=D(-5),
                                     due_date=D(30), target_value=10, weightage=100, assigned_by=self.mgr)
        self.launch(self.cid)
        self.a = self.appraisal(self.cid, self.emp)

    def progress(self, user, **body):
        return self.api(user).post(reverse('performance-goal-progress', args=[self.g.pk]), body, format='json')

    def verify(self, user, **body):
        return self.api(user).post(reverse('performance-goal-verify', args=[self.g.pk]), body, format='json')

    def test_lock_after_self_submission(self):
        self.assertEqual(self.progress(self.emp, actual_value=40, comment='Big quarter').status_code, 200)
        self.act(self.emp, self.a, 'submit', {'answers': self.answers(k1=4, k2=4, c1=4)})
        self.assertEqual(self.progress(self.emp, actual_value=45, comment='more').status_code, 403)
        self.assertEqual(self.progress(self.mgr, actual_value=10).status_code, 400)           # reason required
        self.assertEqual(self.api(self.mgr).patch(reverse('performance-goal-detail', args=[self.g.pk]),
                                                  {'target_value': 20}, format='json').status_code, 400)
        self.assertEqual(self.progress(self.mgr, actual_value=10, comment='Corrected from CRM').status_code, 200)

    def test_only_verified_values_count_and_are_frozen(self):
        # Employee reports 400% (with evidence); the manager verifies 100%.
        self.progress(self.emp, actual_value=40, comment='Includes pipeline deals')
        self.act(self.emp, self.a, 'submit', {'answers': self.answers(k1=3, k2=3, c1=3)})
        r = self.act(self.mgr, self.a, 'submit', {'answers': self.answers(k1=3, k2=3, c1=3)})
        self.assertEqual(r.status_code, 400)                                     # goal not verified yet
        self.assertIn('verification', r.data['message'])
        self.assertEqual(self.verify(self.mgr, verified_value=10, note='Only closed deals count').status_code, 200)
        r = self.act(self.mgr, self.a, 'submit', {'answers': self.answers(k1=3, k2=3, c1=3)})
        self.assertEqual(r.status_code, 200, r.data)
        self.a.refresh_from_db()
        # 100% achievement -> Meets Expectations band (2.5–3.49); not the top rating.
        self.assertEqual((self.a.goal_achievement, self.a.evaluation_score), (Decimal('100.00'), Decimal('3.00')))
        self.assertEqual(self.a.goal_score, Decimal('3.49'))
        self.act(self.approver, self.a, 'submit')
        self.a.refresh_from_db()
        self.assertEqual(self.a.stage, Appraisal.STAGE_FINALIZED)
        snap = self.a.goal_snapshot[0]
        self.assertEqual((snap['reported_value'], snap['verified_value'], snap['counted_achievement']),
                         ('40.00', '10.00', '100.00'))
        # Frozen: no more changes to the goal or its verification.
        self.assertEqual(self.progress(self.mgr, actual_value=12, comment='late').status_code, 400)
        self.assertEqual(self.verify(self.mgr, verified_value=12, note='late').status_code, 400)
        d = self.api(self.emp).get(reverse('appraisal-record-detail', args=[self.a.pk])).data['data']
        self.assertTrue(d['goals_frozen'])
        self.assertEqual(d['goals'][0]['verified_value'], '10.00')

    def test_reopen_keeps_previous_snapshot(self):
        self.progress(self.emp, actual_value=10)
        self.verify(self.mgr)
        self.act(self.emp, self.a, 'submit', {'answers': self.answers(k1=3, k2=3, c1=3)})
        self.act(self.mgr, self.a, 'submit', {'answers': self.answers(k1=3, k2=3, c1=3)})
        self.act(self.approver, self.a, 'submit')
        self.assertEqual(self.act(self.hr, self.a, 'reopen', {'reason': 'Recount'}).status_code, 200)
        ev = AppraisalEvent.objects.get(appraisal=self.a, action='reopened')
        self.assertEqual(ev.data['previous']['goals'][0]['verified_value'], '10.00')
        # Reopened: the goal can be corrected again (by the manager, with a reason) and re-verified.
        self.assertEqual(self.progress(self.mgr, actual_value=12, comment='Recounted').status_code, 200)
        self.g.refresh_from_db()
        self.assertEqual(self.g.verification_status, Goal.VERIFY_PENDING)
        self.assertEqual(self.act(self.approver, self.a, 'submit').status_code, 400)   # needs verification again
        self.verify(self.mgr)
        self.assertEqual(self.act(self.approver, self.a, 'submit').status_code, 200)
        self.a.refresh_from_db()
        self.assertEqual(self.a.goal_snapshot[0]['verified_value'], '12.00')
        self.assertEqual(AppraisalEvent.objects.filter(appraisal=self.a, action='finalized').count(), 2)

    def test_goal_values_respect_module_and_tenant_rules(self):
        with only_modules('appraisal'):
            self.assertEqual(self.verify(self.mgr).status_code, 403)                 # Performance module off
            self.assertEqual(self.api(self.hr).get(reverse('performance-settings')).status_code, 403)
        self.assertEqual(self.verify(self.badmin, verified_value=1, note='x').status_code, 403)   # other branch
