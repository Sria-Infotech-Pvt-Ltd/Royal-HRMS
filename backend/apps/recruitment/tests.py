"""Regression tests for the bugs fixed in the 2026-07-22 engineering audit."""
from __future__ import annotations

from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.recruitment.models import Candidate, ReferralBonus
from config.test_runner import TEST_COMPANY_CODE


def _login(client: APIClient, email: str, password: str = 'TestPass123!'):
    resp = client.post(
        reverse('login'),
        {'company_code': TEST_COMPANY_CODE, 'email': email, 'password': password},
        format='json',
    )
    assert resp.status_code == 200, resp.data
    return resp


class ReferralBonusDecimalTests(TestCase):
    """Regression test: ReferralBonusDetailView/ApproveView assigned a raw
    float(request.data['bonus_amount']) onto a DecimalField. Confirms the
    fix stores a proper Decimal instead of a float.
    """

    def setUp(self):
        cache.clear()  # avoid cross-test-class login-throttle pollution
        self.client = APIClient()
        hr_role = make_role('hr', permission_codenames=['recruitment.edit', 'recruitment.view'])
        self.hr_user = make_user('hrrecruit@test.com', role=hr_role, password='TestPass123!')
        self.referrer = make_user('referrer@test.com', role=make_role('employee'), password='TestPass123!')

        self.candidate = Candidate.objects.create(
            name='Jane Candidate', email='jane@candidate.test',
            position_applied='Backend Engineer',
            referral_by=self.referrer,
        )
        self.bonus = ReferralBonus.objects.create(
            candidate=self.candidate, referrer=self.referrer,
        )
        _login(self.client, 'hrrecruit@test.com')

    def test_patch_bonus_amount_as_json_float_stores_decimal(self):
        resp = self.client.patch(
            reverse('referral-bonus-detail', kwargs={'pk': self.bonus.pk}),
            {'bonus_amount': 5000.50},
            format='json',
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.bonus.refresh_from_db()
        self.assertEqual(self.bonus.bonus_amount, Decimal('5000.50'))
        self.assertIsInstance(self.bonus.bonus_amount, Decimal)

    def test_approve_with_bonus_amount_as_json_float_stores_decimal(self):
        resp = self.client.post(
            reverse('referral-bonus-approve', kwargs={'pk': self.bonus.pk}),
            {'bonus_amount': 3333.33},
            format='json',
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.bonus.refresh_from_db()
        self.assertEqual(self.bonus.bonus_amount, Decimal('3333.33'))
        self.assertEqual(self.bonus.status, ReferralBonus.STATUS_APPROVED)

    def test_negative_bonus_amount_rejected(self):
        resp = self.client.patch(
            reverse('referral-bonus-detail', kwargs={'pk': self.bonus.pk}),
            {'bonus_amount': -100},
            format='json',
        )
        self.assertEqual(resp.status_code, 400)


class HRDecisionAssessmentAssignmentTests(TestCase):
    """Regression test: CandidateHRDecisionView.patch() referenced
    AssessmentItem.pass_score, a field removed by migration
    0006_assessment_pass_percentage_remove_item_pass_score — every approval
    of a selected candidate with a linked portal account and an active
    default assessment crashed with a FieldError partway through (after
    hr_approved was already saved and the welcome email already sent).
    """

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        hr_role = make_role('hr', permission_codenames=['recruitment.approve', 'recruitment.view'])
        self.hr_user = make_user('hrdecision@test.com', role=hr_role, password='TestPass123!')
        portal_user = make_user('selectedcandidate@test.com', role=None, password='TestPass123!')

        self.candidate = Candidate.objects.create(
            name='Selected Candidate', email='selectedcandidate@test.com',
            position_applied='Engineer', status=Candidate.STATUS_SELECTED,
            portal_user=portal_user,
        )

        from apps.assessments.models import Assessment, AssessmentItem
        assessment = Assessment.objects.create(
            title='Default Screening', is_active=True, is_default=True,
        )
        AssessmentItem.objects.create(
            assessment=assessment, item_type=AssessmentItem.TYPE_QUIZ,
            title='Q1', question='2+2?', option_a='3', option_b='4',
            correct_option='b',
        )
        AssessmentItem.objects.create(
            assessment=assessment, item_type=AssessmentItem.TYPE_QUIZ,
            title='Q2', question='3+3?', option_a='6', option_b='7',
            correct_option='a',
        )
        _login(self.client, 'hrdecision@test.com')

    def test_approve_selected_candidate_assigns_assessment_without_crashing(self):
        resp = self.client.patch(
            reverse('candidate-hr-decision', kwargs={'pk': self.candidate.pk}),
            {'decision': 'approve'},
            format='json',
        )
        self.assertEqual(resp.status_code, 200, resp.data)

        from apps.assessments.models import CandidateAssignment
        assignment = CandidateAssignment.objects.get(candidate=self.candidate)
        self.assertEqual(assignment.max_score, 2)


# ─── Phase 1 workflow fixes ───────────────────────────────────────────────────

import datetime  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402
from unittest import mock  # noqa: E402

from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.utils import timezone  # noqa: E402

from apps.accounts.models import User  # noqa: E402
from apps.recruitment.models import CandidateEmail, CandidateInterview, CandidateLog  # noqa: E402

REC_PERMS = ['recruitment.view', 'recruitment.create', 'recruitment.edit', 'recruitment.delete',
             'recruitment.approve']


class RecruitmentPhase1Base(TestCase):
    def setUp(self):
        cache.clear()
        from apps.branch.models import Branch, City, State
        state = State.objects.create(name='RecState', code='RS1')
        city = City.objects.create(name='RecCity', state=state)
        self.north = Branch.objects.create(branch_code='RNORTH', branch_name='Rec North', state=state, city=city,
                                           status=Branch.STATUS_ACTIVE)
        self.south = Branch.objects.create(branch_code='RSOUTH', branch_name='Rec South', state=state, city=city,
                                           status=Branch.STATUS_ACTIVE)
        hr_role = make_role('rec_hr', permission_codenames=REC_PERMS)
        admin_role = make_role('rec_admin', permission_codenames=REC_PERMS + ['settings.edit'])
        ba_role = make_role('rec_branch_admin', permission_codenames=REC_PERMS + ['settings.edit'])
        ba_role.can_manage_branch = True
        ba_role.save()
        self.hr = make_user('rec.hr@test.com', role=hr_role, branch='Rec North', employee_id='RH1')
        self.admin = make_user('rec.admin@test.com', role=admin_role, employee_id='RA1')
        self.ba = make_user('rec.ba@test.com', role=ba_role, branch='Rec North', employee_id='RB1')
        self.c_north = Candidate.objects.create(name='Nora North', email='nora@cand.test', position_applied='Engineer',
                                                branch=self.north, status=Candidate.STATUS_SCREENING)
        self.c_south = Candidate.objects.create(name='Sam South', email='sam@cand.test', position_applied='Engineer',
                                                branch=self.south, status=Candidate.STATUS_SCREENING)

    def api(self, user):
        cl = APIClient()
        _login(cl, user.email)
        return cl


class BranchScopeTests(RecruitmentPhase1Base):
    """Branch Admins and branch HR reach only their own branch's candidates on every endpoint."""

    def test_branch_users_cannot_act_on_another_branch(self):
        pk = self.c_south.pk
        for user in (self.hr, self.ba):
            cl = self.api(user)
            self.assertEqual(cl.get(reverse('candidate-status', args=[pk])).status_code, 403)
            self.assertEqual(cl.delete(reverse('candidate-status', args=[pk])).status_code, 403)
            self.assertEqual(cl.get(reverse('candidate-hr-decision', args=[pk])).status_code, 403)
            self.assertEqual(cl.delete(reverse('candidate-hr-decision', args=[pk])).status_code, 403)
            self.assertEqual(cl.get(reverse('candidate-send-portal-login', args=[pk])).status_code, 403)
            self.assertEqual(cl.get(reverse('candidate-resend-portal-login', args=[pk])).status_code, 403)
            self.assertEqual(cl.delete(reverse('candidate-send-portal-login', args=[pk])).status_code, 403)
            self.assertEqual(cl.post(reverse('candidate-send-email', args=[pk]),
                                     {'template_name': 'candidate_selected'}, format='json').status_code, 403)
            self.assertEqual(cl.delete(reverse('candidate-list-create'), {'ids': [pk]}, format='json').status_code,
                             403)
        self.assertTrue(Candidate.objects.filter(pk=pk, status=Candidate.STATUS_SCREENING).exists())

    def test_lists_and_stats_are_branch_scoped(self):
        CandidateEmail.objects.create(candidate=self.c_south, template_used='x', subject='s', to_email='sam@cand.test')
        CandidateEmail.objects.create(candidate=self.c_north, template_used='x', subject='s', to_email='nora@cand.test')
        for user in (self.hr, self.ba):
            cl = self.api(user)
            stats = cl.get(reverse('candidate-stats')).data['data']
            self.assertEqual(stats['total'], 1)
            logs = cl.get(reverse('candidate-email-logs')).data['data']
            emails = {r['to_email'] for r in (logs['results'] if isinstance(logs, dict) else logs)}
            self.assertEqual(emails, {'nora@cand.test'})
        self.assertEqual(self.api(self.admin).get(reverse('candidate-stats')).data['data']['total'], 2)

    def test_own_branch_still_works(self):
        cl = self.api(self.ba)
        self.assertEqual(cl.get(reverse('candidate-status', args=[self.c_north.pk])).status_code, 200)
        self.assertEqual(cl.delete(reverse('candidate-list-create'), {'ids': [self.c_north.pk]},
                                   format='json').status_code, 200)

    def test_status_filter_accepts_every_status(self):
        Candidate.objects.filter(pk=self.c_north.pk).update(status=Candidate.STATUS_INTERVIEW_DONE)
        rows = self.api(self.admin).get(reverse('candidate-list-create'), {'status': 'interview_done'}).data['data']
        rows = rows['results'] if isinstance(rows, dict) else rows
        self.assertEqual([r['id'] for r in rows], [self.c_north.pk])


class BulkImportScopeTests(RecruitmentPhase1Base):
    def _import(self, user, rows):
        header = 'name,email,phone,position_applied,branch_name,interview_date,interview_mode,notes\n'
        body = header + ''.join(','.join(r) + '\n' for r in rows)
        upload = SimpleUploadedFile('c.csv', body.encode(), content_type='text/csv')
        return self.api(user).post(reverse('candidate-bulk-import'), {'file': upload}, format='multipart')

    def test_branch_user_imports_only_into_own_branch(self):
        future = (timezone.localdate() + datetime.timedelta(days=3)).isoformat()
        self._import(self.hr, [
            ['Own Branch', 'own@cand.test', '', 'Engineer', 'Rec North', future, '', ''],
            ['Other Branch', 'other@cand.test', '', 'Engineer', 'Rec South', future, '', ''],
        ])
        self.assertEqual(Candidate.objects.get(email='own@cand.test').branch, self.north)
        self.assertFalse(Candidate.objects.filter(email='other@cand.test').exists())

    def test_admin_imports_any_branch_and_past_dates_are_refused(self):
        past = (timezone.localdate() - datetime.timedelta(days=2)).isoformat()
        future = (timezone.localdate() + datetime.timedelta(days=2)).isoformat()
        self._import(self.admin, [
            ['South Row', 'southrow@cand.test', '', 'Engineer', 'Rec South', future, '', ''],
            ['Past Row', 'pastrow@cand.test', '', 'Engineer', 'Rec South', past, '', ''],
        ])
        self.assertEqual(Candidate.objects.get(email='southrow@cand.test').branch, self.south)
        self.assertFalse(Candidate.objects.filter(email='pastrow@cand.test').exists())


class StatusAndInterviewEmailTests(RecruitmentPhase1Base):
    def test_same_status_is_refused_so_no_duplicate_email(self):
        # Selection needs an interview that has taken place.
        Candidate.objects.filter(pk=self.c_north.pk).update(
            interview_date=timezone.localdate() - datetime.timedelta(days=1))
        cl = self.api(self.admin)
        url = reverse('candidate-status', args=[self.c_north.pk])
        with mock.patch('apps.recruitment.views._send_candidate_email',
                        return_value=CandidateEmail.STATUS_SENT) as send:
            self.assertEqual(cl.patch(url, {'status': 'selected'}, format='json').status_code, 200)
            self.assertEqual(cl.patch(url, {'status': 'selected'}, format='json').status_code, 400)
        self.assertEqual(send.call_count, 1)

    def test_client_template_name_is_ignored(self):
        cl = self.api(self.admin)
        with mock.patch('apps.recruitment.views._send_candidate_email',
                        return_value=CandidateEmail.STATUS_SENT) as send:
            cl.patch(reverse('candidate-status', args=[self.c_north.pk]),
                     {'status': 'rejected', 'template_name': 'portal_invite'}, format='json')
        self.assertEqual(send.call_args.args[1], 'candidate_rejected')

    def _edit_date(self, candidate, new_date):
        cl = self.api(self.admin)
        with mock.patch('apps.recruitment.tasks.send_interview_scheduled_emails_task.apply_async') as queued, \
                self.captureOnCommitCallbacks(execute=True):
            resp = cl.patch(reverse('candidate-detail', args=[candidate.pk]),
                            {'name': candidate.name, 'position_applied': 'Engineer', 'interview_date': new_date},
                            format='json')
        return resp, queued

    def test_no_interview_invitation_after_a_decision(self):
        future = (timezone.localdate() + datetime.timedelta(days=5)).isoformat()
        for st in (Candidate.STATUS_SELECTED, Candidate.STATUS_REJECTED, Candidate.STATUS_OFFER_SENT):
            Candidate.objects.filter(pk=self.c_north.pk).update(status=st)
            self.c_north.refresh_from_db()
            resp, queued = self._edit_date(self.c_north, future)
            self.assertEqual(resp.status_code, 200, resp.data)
            queued.assert_not_called()

    def test_invitation_still_sent_before_a_decision(self):
        future = (timezone.localdate() + datetime.timedelta(days=5)).isoformat()
        resp, queued = self._edit_date(self.c_north, future)
        self.assertEqual(resp.status_code, 200, resp.data)
        queued.assert_called_once()

    def test_candidate_with_past_interview_can_still_be_corrected(self):
        past = timezone.localdate() - datetime.timedelta(days=3)
        Candidate.objects.filter(pk=self.c_north.pk).update(interview_date=past)
        self.c_north.refresh_from_db()
        cl = self.api(self.admin)
        resp = cl.patch(reverse('candidate-detail', args=[self.c_north.pk]),
                        {'name': 'Nora Corrected', 'position_applied': 'Engineer', 'interview_date': past.isoformat()},
                        format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.c_north.refresh_from_db()
        self.assertEqual(self.c_north.name, 'Nora Corrected')
        # An existing schedule may be corrected to when the interview actually happened.
        other_past = (past - datetime.timedelta(days=1)).isoformat()
        resp = cl.patch(reverse('candidate-detail', args=[self.c_north.pk]),
                        {'name': 'Nora Corrected', 'position_applied': 'Engineer', 'interview_date': other_past},
                        format='json')
        self.assertEqual(resp.status_code, 200, resp.data)

    def test_new_interview_cannot_be_scheduled_in_the_past(self):
        past = (timezone.localdate() - datetime.timedelta(days=1)).isoformat()
        resp, queued = self._edit_date(self.c_north, past)
        self.assertGreaterEqual(resp.status_code, 400)
        self.c_north.refresh_from_db()
        self.assertIsNone(self.c_north.interview_date)
        queued.assert_not_called()

    def test_correcting_to_a_past_schedule_sends_no_invitation(self):
        Candidate.objects.filter(pk=self.c_north.pk).update(
            interview_date=timezone.localdate() + datetime.timedelta(days=3))
        self.c_north.refresh_from_db()
        past = (timezone.localdate() - datetime.timedelta(days=1)).isoformat()
        resp, queued = self._edit_date(self.c_north, past)
        self.assertEqual(resp.status_code, 200, resp.data)
        queued.assert_not_called()
        self.c_north.refresh_from_db()
        self.assertEqual(self.c_north.status, Candidate.STATUS_SCREENING)  # status is not changed by the edit


class InterviewNotYetHeldTests(RecruitmentPhase1Base):
    """Interview Done / Selected need an interview that has taken place (IST)."""

    # 2026-03-10 12:00 IST
    NOW = datetime.datetime(2026, 3, 10, 6, 30, tzinfo=datetime.timezone.utc)
    TODAY = datetime.date(2026, 3, 10)

    def _set(self, status, date=None, time=None):
        url = reverse('candidate-status', args=[self.c_north.pk])
        Candidate.objects.filter(pk=self.c_north.pk).update(interview_date=date, interview_time=time)
        cl = self.api(self.admin)
        now_ist = self.NOW.astimezone(ZoneInfo('Asia/Kolkata'))
        with mock.patch('apps.recruitment.views._interview_now', return_value=now_ist), \
                mock.patch('apps.recruitment.views._send_candidate_email',
                           return_value=CandidateEmail.STATUS_SENT) as send:
            resp = cl.patch(url, {'status': status}, format='json')
        return resp, send

    def _assert_blocked(self, resp, send):
        self.assertEqual(resp.status_code, 400, resp.data)
        self.assertEqual(resp.data['data']['code'], 'interview_not_yet_held')
        send.assert_not_called()
        self.c_north.refresh_from_db()
        self.assertEqual(self.c_north.status, Candidate.STATUS_SCREENING)
        self.assertFalse(CandidateLog.objects.filter(candidate=self.c_north).exists())

    def test_future_or_missing_schedule_blocks_done_and_selected(self):
        cases = [
            (None, None),                                          # nothing recorded
            (self.TODAY + datetime.timedelta(days=1), None),       # tomorrow
            (self.TODAY, datetime.time(12, 30)),                   # later today (IST)
        ]
        for date, time in cases:
            for status in (Candidate.STATUS_INTERVIEW_DONE, Candidate.STATUS_SELECTED):
                with self.subTest(date=date, time=time, status=status):
                    self._assert_blocked(*self._set(status, date, time))

    def test_error_carries_only_the_candidates_own_schedule(self):
        resp, _ = self._set(Candidate.STATUS_INTERVIEW_DONE, self.TODAY + datetime.timedelta(days=2),
                            datetime.time(15, 0))
        self.assertEqual(resp.data['data'], {'code': 'interview_not_yet_held',
                                             'interview_date': '2026-03-12', 'interview_time': '15:00'})

    def test_held_interview_allows_done_and_selected(self):
        cases = [
            (self.TODAY, datetime.time(11, 0)),                    # earlier today (IST)
            (self.TODAY, datetime.time(12, 0)),                    # exactly now
            (self.TODAY, None),                                    # today, no time recorded
            (self.TODAY - datetime.timedelta(days=1), None),       # yesterday
        ]
        for date, time in cases:
            for status in (Candidate.STATUS_INTERVIEW_DONE, Candidate.STATUS_SELECTED):
                with self.subTest(date=date, time=time, status=status):
                    Candidate.objects.filter(pk=self.c_north.pk).update(status=Candidate.STATUS_SCREENING)
                    resp, _ = self._set(status, date, time)
                    self.assertEqual(resp.status_code, 200, resp.data)

    def test_utc_date_differs_from_ist_date(self):
        # 2026-03-10 20:00 UTC is already 2026-03-11 01:30 IST: an interview on the 11th at 01:00 has happened.
        self.NOW = datetime.datetime(2026, 3, 10, 20, 0, tzinfo=datetime.timezone.utc)
        resp, _ = self._set(Candidate.STATUS_INTERVIEW_DONE, datetime.date(2026, 3, 11), datetime.time(1, 0))
        self.assertEqual(resp.status_code, 200, resp.data)

    def test_other_statuses_ignore_the_schedule(self):
        # Interview Scheduled no longer goes back to Pending / Screening (StatusTransitionTests),
        # so each target starts from a status it may be reached from.
        for start, status in ((Candidate.STATUS_INTERVIEW_SCHEDULED, Candidate.STATUS_REJECTED),
                              (Candidate.STATUS_SCREENING, Candidate.STATUS_PENDING),
                              (Candidate.STATUS_PENDING, Candidate.STATUS_SCREENING)):
            with self.subTest(status=status):
                Candidate.objects.filter(pk=self.c_north.pk).update(status=start)
                resp, _ = self._set(status, self.TODAY + datetime.timedelta(days=5), None)
                self.assertEqual(resp.status_code, 200, resp.data)

    def test_branch_scope_is_checked_before_the_schedule(self):
        url = reverse('candidate-status', args=[self.c_south.pk])
        resp = self.api(self.hr).patch(url, {'status': Candidate.STATUS_INTERVIEW_DONE}, format='json')
        self.assertEqual(resp.status_code, 403)


class InterviewRoundsTests(RecruitmentPhase1Base):
    """Several interview rounds on one candidate; earlier rounds are never overwritten."""
    QUEUE = 'apps.recruitment.tasks.send_interview_scheduled_emails_task.apply_async'

    def setUp(self):
        super().setUp()
        self.cl = self.api(self.admin)
        self.past = timezone.localdate() - datetime.timedelta(days=1)
        self.future = timezone.localdate() + datetime.timedelta(days=4)

    def _call(self, method, url, body):
        with mock.patch(self.QUEUE) as queued, self.captureOnCommitCallbacks(execute=True):
            resp = getattr(self.cl, method)(url, body, format='json')
        return resp, queued

    def _schedule_first_round_and_mark_done(self):
        resp, _ = self._call('patch', reverse('candidate-detail', args=[self.c_north.pk]),
                             {'interview_date': self.future.isoformat(), 'interview_time': '10:00'})
        self.assertEqual(resp.status_code, 200, resp.data)
        # The interview has taken place.
        Candidate.objects.filter(pk=self.c_north.pk).update(interview_date=self.past,
                                                            status=Candidate.STATUS_INTERVIEW_DONE)
        CandidateInterview.objects.filter(candidate=self.c_north).update(interview_date=self.past)

    def _next(self, **body):
        body.setdefault('interview_date', self.future.isoformat())
        return self._call('post', reverse('candidate-interviews', args=[self.c_north.pk]), body)

    def test_first_schedule_starts_round_one_and_reschedule_updates_it(self):
        resp, queued = self._call('patch', reverse('candidate-detail', args=[self.c_north.pk]),
                                  {'interview_date': self.future.isoformat(), 'interview_time': '10:00'})
        self.assertEqual(resp.status_code, 200, resp.data)
        queued.assert_called_once()
        rnd = CandidateInterview.objects.get(candidate=self.c_north)
        self.assertEqual((rnd.round_no, rnd.interview_date, rnd.created_by), (1, self.future, self.admin))

        later = self.future + datetime.timedelta(days=1)
        resp, queued = self._call('patch', reverse('candidate-detail', args=[self.c_north.pk]),
                                  {'interview_date': later.isoformat()})
        queued.assert_called_once()                      # one invitation for the new date
        self.assertEqual(CandidateInterview.objects.filter(candidate=self.c_north).count(), 1)
        self.assertEqual(CandidateInterview.objects.get(candidate=self.c_north).interview_date, later)
        self.assertTrue(CandidateLog.objects.filter(candidate=self.c_north, title='Interview rescheduled').exists())

    def test_next_round_needs_interview_done(self):
        resp, queued = self._next()
        self.assertEqual(resp.status_code, 400)
        queued.assert_not_called()

    def test_schedule_next_interview_keeps_the_previous_round(self):
        self._schedule_first_round_and_mark_done()
        resp, queued = self._next(interview_time='15:30', interview_mode='video_call',
                                  meeting_link='https://meet.example.test/r2',
                                  previous_result='passed', previous_feedback='Strong basics',
                                  previous_remarks='Move to technical round')
        self.assertEqual(resp.status_code, 200, resp.data)
        queued.assert_called_once()                      # exactly one invitation for round 2

        r1, r2 = CandidateInterview.objects.filter(candidate=self.c_north).order_by('round_no')
        self.assertEqual((r1.interview_date, r1.result, r1.feedback, r1.remarks, r1.is_closed),
                         (self.past, 'passed', 'Strong basics', 'Move to technical round', True))
        self.assertEqual((r2.round_no, r2.interview_date, r2.interview_mode, r2.is_closed),
                         (2, self.future, 'video_call', False))
        self.c_north.refresh_from_db()
        self.assertEqual(self.c_north.status, Candidate.STATUS_INTERVIEW_SCHEDULED)
        self.assertEqual(len(resp.data['data']['interviews']), 2)
        self.assertEqual(Candidate.objects.filter(email__iexact='nora@cand.test').count(), 1)

        # Editing now changes round 2 only.
        self._call('patch', reverse('candidate-detail', args=[self.c_north.pk]),
                   {'interview_time': '16:00'})
        r1.refresh_from_db()
        r2.refresh_from_db()
        self.assertEqual((r1.interview_date, r1.interview_time), (self.past, datetime.time(10, 0)))
        self.assertEqual(r2.interview_time, datetime.time(16, 0))

    def test_next_round_cannot_be_in_the_past_and_branch_scope_applies(self):
        self._schedule_first_round_and_mark_done()
        resp, queued = self._next(interview_date=(self.past - datetime.timedelta(days=1)).isoformat())
        self.assertGreaterEqual(resp.status_code, 400)
        queued.assert_not_called()
        south = reverse('candidate-interviews', args=[self.c_south.pk])
        self.assertEqual(self.api(self.hr).post(south, {'interview_date': self.future.isoformat()},
                                                format='json').status_code, 403)
        self.assertEqual(self.api(self.hr).get(south).status_code, 403)

    def test_round_outcome_can_be_recorded(self):
        self._schedule_first_round_and_mark_done()
        rnd = CandidateInterview.objects.get(candidate=self.c_north)
        url = reverse('candidate-interview-round', args=[self.c_north.pk, rnd.pk])
        resp = self.cl.patch(url, {'result': 'on_hold', 'feedback': 'Good', 'remarks': 'Check notice period'},
                             format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        rnd.refresh_from_db()
        self.assertEqual((rnd.result, rnd.feedback, rnd.remarks), ('on_hold', 'Good', 'Check notice period'))
        self.assertEqual(self.cl.patch(url, {'result': 'excellent'}, format='json').status_code, 422)
        other = reverse('candidate-interview-round', args=[self.c_south.pk, rnd.pk])
        self.assertEqual(self.cl.patch(other, {'result': 'passed'}, format='json').status_code, 404)

    def test_interview_done_check_still_applies_to_the_new_round(self):
        self._schedule_first_round_and_mark_done()
        self._next()
        url = reverse('candidate-status', args=[self.c_north.pk])
        resp = self.cl.patch(url, {'status': 'interview_done'}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data['data']['code'], 'interview_not_yet_held')

    def test_migration_copies_existing_interviews_without_inventing_outcomes(self):
        import importlib
        from django.apps import apps as django_apps
        migration = importlib.import_module('apps.recruitment.migrations.0015_candidate_interview_rounds')
        Candidate.objects.filter(pk=self.c_north.pk).update(interview_date=self.past, interviewer=self.hr,
                                                            status=Candidate.STATUS_INTERVIEW_DONE)
        migration.copy_existing_interviews(django_apps, mock.Mock())
        rnd = CandidateInterview.objects.get(candidate=self.c_north)
        self.assertEqual((rnd.round_no, rnd.interview_date, rnd.interviewer, rnd.position_applied),
                         (1, self.past, self.hr, 'Engineer'))
        self.assertEqual((rnd.result, rnd.feedback, rnd.remarks, rnd.created_by, rnd.is_closed),
                         ('', '', '', None, False))
        self.assertFalse(CandidateInterview.objects.filter(candidate=self.c_south).exists())  # no date, no round


class ReopenCandidateTests(RecruitmentPhase1Base):
    QUEUE = 'apps.recruitment.tasks.send_interview_scheduled_emails_task.apply_async'

    def setUp(self):
        super().setUp()
        self.past = timezone.localdate() - datetime.timedelta(days=2)
        Candidate.objects.filter(pk=self.c_north.pk).update(status=Candidate.STATUS_REJECTED,
                                                            interview_date=self.past)
        CandidateInterview.objects.create(candidate=self.c_north, round_no=1, position_applied='Engineer',
                                          interview_date=self.past, result='failed')
        self.url = reverse('candidate-reopen', args=[self.c_north.pk])

    def test_reopen_starts_a_new_application_and_keeps_history(self):
        resp = self.api(self.admin).post(self.url, {'position_applied': 'Analyst', 'branch': self.south.pk,
                                                    'remarks': 'Applied again'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.c_north.refresh_from_db()
        self.assertEqual((self.c_north.status, self.c_north.position_applied, self.c_north.branch,
                          self.c_north.interview_date),
                         (Candidate.STATUS_PENDING, 'Analyst', self.south, None))
        r1 = CandidateInterview.objects.get(candidate=self.c_north)
        self.assertEqual((r1.is_closed, r1.result, r1.position_applied, r1.interview_date),
                         (True, 'failed', 'Engineer', self.past))
        log = CandidateLog.objects.get(candidate=self.c_north, title='Application reopened')
        self.assertIn('Engineer (Rec North), Rejected', log.description)
        self.assertIn('Analyst (Rec South)', log.description)
        self.assertEqual(Candidate.objects.filter(email__iexact='nora@cand.test').count(), 1)

        # Scheduling the new application starts round 2 and invites once; round 1 stays as it was.
        future = (timezone.localdate() + datetime.timedelta(days=3)).isoformat()
        cl = self.api(self.admin)
        with mock.patch(self.QUEUE) as queued, self.captureOnCommitCallbacks(execute=True):
            resp = cl.patch(reverse('candidate-detail', args=[self.c_north.pk]),
                            {'interview_date': future}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        queued.assert_called_once()
        self.assertEqual(list(CandidateInterview.objects.filter(candidate=self.c_north)
                              .order_by('round_no').values_list('round_no', 'is_closed', 'position_applied')),
                         [(1, True, 'Engineer'), (2, False, 'Analyst')])
        # A new application's first interview cannot be in the past.
        Candidate.objects.filter(pk=self.c_north.pk).update(interview_date=None)
        CandidateInterview.objects.filter(candidate=self.c_north, round_no=2).delete()
        resp = cl.patch(reverse('candidate-detail', args=[self.c_north.pk]),
                        {'interview_date': self.past.isoformat()}, format='json')
        self.assertGreaterEqual(resp.status_code, 400)

    def test_branch_user_reopens_only_in_own_branch(self):
        resp = self.api(self.hr).post(self.url, {'position_applied': 'Analyst', 'branch': self.south.pk},
                                      format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.c_north.refresh_from_db()
        self.assertEqual(self.c_north.branch, self.north)       # branch cannot be moved by branch HR
        Candidate.objects.filter(pk=self.c_south.pk).update(status=Candidate.STATUS_REJECTED)
        self.assertEqual(self.api(self.hr).post(reverse('candidate-reopen', args=[self.c_south.pk]), {},
                                                format='json').status_code, 403)

    def test_only_rejected_without_portal_login(self):
        Candidate.objects.filter(pk=self.c_north.pk).update(status=Candidate.STATUS_INTERVIEW_DONE)
        self.assertEqual(self.api(self.admin).post(self.url, {}, format='json').status_code, 400)
        portal = make_user('nora.portal@cand.test', onboarding_status=User.ONBOARDING_PENDING)
        Candidate.objects.filter(pk=self.c_north.pk).update(status=Candidate.STATUS_REJECTED, portal_user=portal)
        resp = self.api(self.admin).post(self.url, {}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.c_north.refresh_from_db()
        self.assertEqual(self.c_north.status, Candidate.STATUS_REJECTED)

    def test_needs_recruitment_edit(self):
        viewer = make_user('rec.viewer@test.com', role=make_role('rec_viewer', permission_codenames=['recruitment.view']),
                           employee_id='RV1')
        self.assertEqual(self.api(viewer).post(self.url, {}, format='json').status_code, 403)


class DuplicateEmailTests(RecruitmentPhase1Base):
    def _add(self, user, email):
        return self.api(user).post(reverse('candidate-list-create'), {
            'name': 'Second Entry', 'email': email, 'position_applied': 'Engineer', 'branch': self.south.pk,
        }, format='json')

    def test_message_names_no_one_and_link_only_with_access(self):
        resp = self._add(self.hr, 'SAM@Cand.Test')                # case-insensitive match, other branch
        self.assertEqual(resp.status_code, 400)
        text = str(resp.data)
        for leaked in ('Sam South', 'Screening', 'Engineer (', 'Rec South'):
            self.assertNotIn(leaked, text)
        self.assertEqual(resp.data['data']['code'], 'duplicate_email')
        self.assertNotIn('existing_candidate_id', resp.data['data'])

        resp = self._add(self.admin, 'sam@cand.test')
        self.assertEqual(resp.data['data']['existing_candidate_id'], self.c_south.pk)
        self.assertEqual(Candidate.objects.filter(email__iexact='sam@cand.test').count(), 1)

    def test_referral_reveals_nothing(self):
        employee = make_user('plain.employee@test.com', role=make_role('plain_emp', permission_codenames=[]),
                             employee_id='PE1')
        resp = self.api(employee).post(reverse('referral-list-create'), {
            'name': 'Sam Again', 'email': 'Sam@cand.test', 'position_applied': 'Engineer',
        }, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertNotIn('Sam South', str(resp.data))
        self.assertNotIn('Screening', str(resp.data))
        self.assertEqual(Candidate.objects.filter(email__iexact='sam@cand.test').count(), 1)

    def test_bulk_import_is_case_insensitive_and_starts_round_one(self):
        Candidate.objects.filter(pk=self.c_south.pk).update(email='Sam@Cand.Test')   # legacy mixed case
        future = (timezone.localdate() + datetime.timedelta(days=3)).isoformat()
        header = 'name,email,phone,position_applied,branch_name,interview_date,interview_mode,notes\n'
        body = header + f'Sam Dup,sam@cand.test,,Engineer,Rec South,{future},,\n' \
                        f'New Person,new.person@cand.test,,Engineer,Rec South,{future},,\n'
        upload = SimpleUploadedFile('c.csv', body.encode(), content_type='text/csv')
        resp = self.api(self.admin).post(reverse('candidate-bulk-import'), {'file': upload}, format='multipart')
        self.assertEqual(resp.data['data']['skipped'], 1, resp.data)
        self.assertEqual(Candidate.objects.filter(email__iexact='sam@cand.test').count(), 1)
        new = Candidate.objects.get(email='new.person@cand.test')
        self.assertEqual(CandidateInterview.objects.get(candidate=new).round_no, 1)


@override_settings(FRONTEND_URL='https://hrms.example.test')
class OnboardingPortalLinkTests(RecruitmentPhase1Base):
    """Login credentials always carry a working link to the right company's portal."""
    SEND = 'apps.recruitment.views.send_template_email'

    def setUp(self):
        super().setUp()
        Candidate.objects.filter(pk=self.c_north.pk).update(status=Candidate.STATUS_SELECTED)
        self.cl = self.api(self.admin)

    def _send(self, name='candidate-send-portal-login'):
        with mock.patch(self.SEND) as sent:
            resp = self.cl.post(reverse(name, args=[self.c_north.pk]), {}, format='json')
        return resp, sent

    def test_blank_company_portal_url_falls_back_to_the_company_login_page(self):
        resp, sent = self._send()
        self.assertEqual(resp.status_code, 200, resp.data)
        url = sent.call_args.kwargs['context']['portal_url']
        self.assertEqual(url, f'https://hrms.example.test/login?company_code={TEST_COMPANY_CODE}')
        self.assertNotIn('nora', url)                                   # no personal data in the link

    def _company(self, portal_url):
        from apps.accounts.models import Company
        Company.objects.update_or_create(pk=Company.objects.values_list('pk', flat=True).first(), defaults={
            'company_name': 'Test Co', 'gstin': '', 'cin': '', 'pan': '', 'tan': '', 'address': 'A',
            'city': 'C', 'state': 'S', 'pin_code': '560001', 'portal_url': portal_url})

    def test_company_portal_url_wins_when_set(self):
        self._company('https://careers.example.test/portal/')
        resp, sent = self._send()
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(sent.call_args.kwargs['context']['portal_url'], 'https://careers.example.test/portal')

    @override_settings(FRONTEND_URL='http://localhost:3000')
    def test_no_usable_link_refuses_and_creates_nothing(self):
        resp, sent = self._send()
        self.assertEqual(resp.status_code, 400)
        self.assertIn('portal link is not configured', resp.data['message'])
        sent.assert_not_called()
        self.assertFalse(User.objects.filter(email__iexact='nora@cand.test').exists())
        self.c_north.refresh_from_db()
        self.assertEqual((self.c_north.status, self.c_north.portal_credentials_sent),
                         (Candidate.STATUS_SELECTED, False))

    def test_resend_without_usable_link_keeps_the_current_password(self):
        resp, _ = self._send()
        self.assertEqual(resp.status_code, 200, resp.data)
        portal_user = User.objects.get(email__iexact='nora@cand.test')
        old_hash = portal_user.password
        with override_settings(FRONTEND_URL='http://127.0.0.1:3000'):
            resp, sent = self._send('candidate-resend-portal-login')
        self.assertEqual(resp.status_code, 400)
        sent.assert_not_called()
        portal_user.refresh_from_db()
        self.assertEqual(portal_user.password, old_hash)

    def test_link_helper_paths_and_unusable_values(self):
        from core.template_context import onboarding_portal_url
        self.assertEqual(onboarding_portal_url(path='/onboarding/assessments'),
                         'https://hrms.example.test/onboarding/assessments')
        self._company('http://localhost:3000')                           # unusable custom value -> fallback
        self.assertTrue(onboarding_portal_url().startswith('https://hrms.example.test/login?company_code='))
        with override_settings(FRONTEND_URL=''):
            self.assertEqual(onboarding_portal_url(), '')

    def test_template_migration_links_only_the_default_cell(self):
        import importlib
        from apps.accounts.models import EmailTemplate
        mig = importlib.import_module('apps.accounts.migrations.0109_portal_invite_clickable_link')
        from django.apps import apps as django_apps
        tpl, _ = EmailTemplate.objects.update_or_create(name='portal_invite', defaults={
            'display_name': 'Portal Login Invitation', 'subject': 'S', 'is_active': True,
            'body': f'<table><tr>{mig.PLAIN_CELL}</tr></table>'})
        mig.make_link(django_apps, mock.Mock())
        tpl.refresh_from_db()
        self.assertIn('<a href="{portal_url}"', tpl.body)
        mig.make_link(django_apps, mock.Mock())                       # idempotent
        tpl.refresh_from_db()
        self.assertEqual(tpl.body.count('<a href="{portal_url}"'), 1)
        custom = '<p>Visit {portal_url} to start.</p>'
        EmailTemplate.objects.filter(pk=tpl.pk).update(body=custom)
        mig.make_link(django_apps, mock.Mock())                       # customised: untouched
        tpl.refresh_from_db()
        self.assertEqual(tpl.body, custom)


# Production has FRONTEND_URL set to its public address; local .env files usually point at localhost.
@override_settings(FRONTEND_URL='https://hrms.example.test')
class PortalLoginTests(RecruitmentPhase1Base):
    SEND = 'apps.recruitment.views.send_template_email'

    def setUp(self):
        super().setUp()
        Candidate.objects.filter(pk=self.c_north.pk).update(status=Candidate.STATUS_SELECTED)
        self.c_north.refresh_from_db()
        self.cl = self.api(self.admin)

    def send(self):
        return self.cl.post(reverse('candidate-send-portal-login', args=[self.c_north.pk]), {}, format='json')

    def resend(self, body=None):
        return self.cl.post(reverse('candidate-resend-portal-login', args=[self.c_north.pk]), body or {}, format='json')

    def test_send_login_only_for_selected(self):
        Candidate.objects.filter(pk=self.c_north.pk).update(status=Candidate.STATUS_INTERVIEW_DONE)
        with mock.patch(self.SEND) as sent:
            resp = self.send()
        self.assertEqual(resp.status_code, 400)
        sent.assert_not_called()
        self.assertFalse(User.objects.filter(email='nora@cand.test').exists())

    def test_send_login_success(self):
        with mock.patch(self.SEND) as sent:
            resp = self.send()
        self.assertEqual(resp.status_code, 200, resp.data)
        sent.assert_called_once()
        self.c_north.refresh_from_db()
        self.assertEqual(self.c_north.status, Candidate.STATUS_OFFER_SENT)
        self.assertTrue(self.c_north.portal_credentials_sent)
        self.assertEqual(self.c_north.portal_user.email, 'nora@cand.test')

    def test_failed_email_creates_nothing_and_can_be_retried(self):
        with mock.patch(self.SEND, side_effect=RuntimeError('SMTP is not configured.')):
            resp = self.send()
        self.assertEqual(resp.status_code, 400)
        self.assertIn('no portal account was created', resp.data['message'])
        self.assertFalse(User.objects.filter(email='nora@cand.test').exists())
        self.c_north.refresh_from_db()
        self.assertEqual(self.c_north.status, Candidate.STATUS_SELECTED)
        self.assertFalse(self.c_north.portal_credentials_sent)
        self.assertTrue(CandidateEmail.objects.filter(candidate=self.c_north, status=CandidateEmail.STATUS_FAILED)
                        .exists())
        with mock.patch(self.SEND):
            self.assertEqual(self.send().status_code, 200)          # retry works

    def test_existing_employee_email_gets_a_clear_message(self):
        make_user('nora@cand.test', role=make_role('employee'), employee_id='EMP777')
        with mock.patch(self.SEND) as sent:
            resp = self.send()
        self.assertEqual(resp.status_code, 409)
        self.assertIn('existing employee', resp.data['message'])
        self.assertIn('EMP777', resp.data['message'])
        sent.assert_not_called()
        self.assertEqual(User.objects.filter(email__iexact='nora@cand.test').count(), 1)

    def test_email_used_by_another_candidates_portal_login(self):
        other_user = User.objects.create_user(email='nora@cand.test', password='x' * 12, full_name='Other')
        Candidate.objects.filter(pk=self.c_south.pk).update(portal_user=other_user)
        resp = self.send()
        self.assertEqual(resp.status_code, 409)
        self.assertIn('another candidate', resp.data['message'])

    def test_own_existing_account_points_to_resend(self):
        with mock.patch(self.SEND):
            self.send()
        # Access revoked, then the candidate is (via the API) back at Selected.
        self.cl.delete(reverse('candidate-send-portal-login', args=[self.c_north.pk]))
        Candidate.objects.filter(pk=self.c_north.pk).update(status=Candidate.STATUS_SELECTED)
        resp = self.send()
        self.assertEqual(resp.status_code, 409)
        self.assertTrue(resp.data['data']['resend_available'])
        self.assertEqual(User.objects.filter(email__iexact='nora@cand.test').count(), 1)

    def _sent_account(self):
        with mock.patch(self.SEND):
            self.send()
        self.c_north.refresh_from_db()
        user = self.c_north.portal_user
        user.set_password('OldPass123!')
        user.onboarding_status = User.ONBOARDING_DRAFT
        user.save()
        return user

    def test_resend_with_bad_link_changes_nothing(self):
        user = self._sent_account()
        with mock.patch(self.SEND) as sent:
            resp = self.resend({'portal_url': 'ftp://bad'})
        self.assertEqual(resp.status_code, 400)
        sent.assert_not_called()
        user.refresh_from_db()
        self.assertTrue(user.check_password('OldPass123!'))

    def test_resend_email_failure_keeps_old_password(self):
        user = self._sent_account()
        with mock.patch(self.SEND, side_effect=RuntimeError('SMTP is not configured.')):
            resp = self.resend()
        self.assertEqual(resp.status_code, 400)
        user.refresh_from_db()
        self.assertTrue(user.check_password('OldPass123!'))

    def test_resend_issues_new_password_and_keeps_onboarding_progress(self):
        user = self._sent_account()
        with mock.patch(self.SEND) as sent:
            resp = self.resend()
        self.assertEqual(resp.status_code, 200, resp.data)
        sent.assert_called_once()
        user.refresh_from_db()
        self.assertFalse(user.check_password('OldPass123!'))
        self.assertTrue(user.must_change_password)
        self.assertEqual(user.onboarding_status, User.ONBOARDING_DRAFT)

    def test_resend_restores_a_revoked_login(self):
        user = self._sent_account()
        self.cl.delete(reverse('candidate-send-portal-login', args=[self.c_north.pk]))
        user.refresh_from_db()
        self.assertFalse(user.is_active)
        with mock.patch(self.SEND):
            resp = self.resend()
        self.assertEqual(resp.status_code, 200, resp.data)
        user.refresh_from_db()
        self.c_north.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertTrue(self.c_north.portal_credentials_sent)
        self.assertEqual(user.onboarding_status, User.ONBOARDING_DRAFT)
        self.assertTrue(CandidateLog.objects.filter(candidate=self.c_north, title='Portal access restored').exists())

    def test_resend_refused_after_onboarding_complete(self):
        user = self._sent_account()
        User.objects.filter(pk=user.pk).update(onboarding_status=User.ONBOARDING_COMPLETE)
        with mock.patch(self.SEND) as sent:
            resp = self.resend()
        self.assertEqual(resp.status_code, 400)
        sent.assert_not_called()
    def test_revoke_refused_once_the_login_is_an_employee_account(self):
        user = self._sent_account()
        User.objects.filter(pk=user.pk).update(employee_id='EMP900')
        resp = self.cl.delete(reverse('candidate-send-portal-login', args=[self.c_north.pk]))
        self.assertEqual(resp.status_code, 400)
        user.refresh_from_db()
        self.assertTrue(user.is_active)

    def test_revoke_still_works_for_candidate_logins(self):
        user = self._sent_account()
        resp = self.cl.delete(reverse('candidate-send-portal-login', args=[self.c_north.pk]))
        self.assertEqual(resp.status_code, 200)
        user.refresh_from_db()
        self.assertFalse(user.is_active)


class StatusTransitionTests(RecruitmentPhase1Base):
    """Interview Scheduled needs interview details; no going back once an interview is scheduled.
    Same rules for every candidate, whatever their source."""
    QUEUE = 'apps.recruitment.tasks.send_interview_scheduled_emails_task.apply_async'

    def setUp(self):
        super().setUp()
        self.cl = self.api(self.admin)
        self.public = Candidate.objects.create(
            name='Asha Rao', email='asha@cand.test', position_applied='Engineer', branch=self.north,
            source=Candidate.SOURCE_PUBLIC_LINK)

    def _status(self, cand, new_status):
        return self.cl.patch(reverse('candidate-status', args=[cand.pk]), {'status': new_status}, format='json')

    def _schedule(self, cand, date):
        with mock.patch(self.QUEUE) as queued, self.captureOnCommitCallbacks(execute=True):
            resp = self.cl.patch(reverse('candidate-detail', args=[cand.pk]),
                                 {'name': cand.name, 'position_applied': 'Engineer', 'interview_date': date},
                                 format='json')
        return resp, queued

    def test_screening_persists_for_every_source(self):
        manual = Candidate.objects.create(name='Hand Added', email='hand@cand.test', position_applied='Engineer',
                                          branch=self.north, source=Candidate.SOURCE_MANUAL)
        for cand in (self.public, manual):
            self.assertEqual(self._status(cand, 'screening').status_code, 200)
            cand.refresh_from_db()
            self.assertEqual(cand.status, Candidate.STATUS_SCREENING)
            listed = self.cl.get(reverse('candidate-list-create'), {'search': cand.email}).data['data']['results']
            self.assertEqual([c['status'] for c in listed], ['screening'])

    def test_interview_scheduled_needs_interview_details(self):
        for cand in (self.public, self.c_north):          # pending and screening
            resp = self._status(cand, 'interview_scheduled')
            self.assertEqual(resp.status_code, 400)
            self.assertEqual(resp.data['data']['code'], 'interview_details_required')
            before = cand.status
            cand.refresh_from_db()
            self.assertEqual(cand.status, before)
            self.assertIsNone(cand.interview_date)

    def test_saving_interview_details_schedules_and_invites_once(self):
        future = (timezone.localdate() + datetime.timedelta(days=5)).isoformat()
        for cand in (self.public, self.c_north):          # from pending and from screening
            resp, queued = self._schedule(cand, future)
            self.assertEqual(resp.status_code, 200, resp.data)
            cand.refresh_from_db()
            self.assertEqual(cand.status, Candidate.STATUS_INTERVIEW_SCHEDULED)
            self.assertEqual(queued.call_count, 1)
            # Saving the same details again sends no second invitation.
            _resp, queued = self._schedule(cand, future)
            self.assertEqual(queued.call_count, 0)

    def test_no_going_back_once_an_interview_is_scheduled(self):
        future = (timezone.localdate() + datetime.timedelta(days=5)).isoformat()
        self._schedule(self.public, future)
        for back in ('pending', 'screening'):
            resp = self._status(self.public, back)
            self.assertEqual(resp.status_code, 400)
            self.assertEqual(resp.data['data']['code'], 'invalid_transition')
        self.public.refresh_from_db()
        self.assertEqual(self.public.status, Candidate.STATUS_INTERVIEW_SCHEDULED)
        # Rejecting is still possible.
        with mock.patch('apps.recruitment.views._send_candidate_email', return_value=CandidateEmail.STATUS_SENT):
            self.assertEqual(self._status(self.public, 'rejected').status_code, 200)


class InterviewerEmailTests(RecruitmentPhase1Base):
    """Interviewer invitations, updates, replacement and cancellations — after commit, once each,
    for manually added and public-application candidates alike."""
    SCHEDULED = 'apps.recruitment.tasks.send_interview_scheduled_emails_task.apply_async'
    CANCELLED = 'apps.recruitment.tasks.send_interview_cancelled_emails_task.apply_async'
    SEND = 'apps.recruitment.views.send_template_email'

    def setUp(self):
        super().setUp()
        self.cl = self.api(self.admin)
        self.other = make_user('rec.int2@test.com', role=self.hr.role, branch='Rec North', employee_id='RI2',
                               full_name='Second Interviewer')
        self.public = Candidate.objects.create(
            name='Asha Rao', email='asha@cand.test', position_applied='Engineer', branch=self.north,
            source=Candidate.SOURCE_PUBLIC_LINK)
        self.future = (timezone.localdate() + datetime.timedelta(days=5)).isoformat()

    def _edit(self, cand, **changes):
        body = {'name': cand.name, 'position_applied': 'Engineer', **changes}
        with mock.patch(self.SCHEDULED) as scheduled, mock.patch(self.CANCELLED) as cancelled, \
                self.captureOnCommitCallbacks(execute=True):
            resp = self.cl.patch(reverse('candidate-detail', args=[cand.pk]), body, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        return scheduled, cancelled

    def _deliver(self, queued, fn):
        """Run what was queued, as the worker would, with SMTP replaced; return (template, to, context)."""
        with mock.patch(self.SEND) as send:
            for call in queued.call_args_list:
                fn(call.kwargs['args'][1], **call.kwargs['kwargs'])
        return [(c.kwargs['template_name'], c.kwargs['recipient_email'], c.kwargs['context'])
                for c in send.call_args_list]

    def _deliver_invites(self, queued):
        from apps.recruitment.views import _deliver_interview_emails
        return self._deliver(queued, _deliver_interview_emails)

    def _deliver_cancellations(self, queued):
        from apps.recruitment.views import _deliver_interview_cancellation
        return self._deliver(queued, _deliver_interview_cancellation)

    def _schedule(self, cand, interviewer):
        scheduled, cancelled = self._edit(cand, interview_date=self.future, interview_time='11:30',
                                          interviewer=interviewer.pk, interview_mode='video_call',
                                          meeting_link='https://meet.example.com/abc')
        cancelled.assert_not_called()
        return self._deliver_invites(scheduled)

    def test_scheduling_invites_candidate_and_interviewer_for_every_source(self):
        for cand in (self.c_north, self.public):
            sent = self._schedule(cand, self.hr)
            self.assertEqual([(t, to) for t, to, _ in sent],
                             [('interview_scheduled_candidate', cand.email),
                              ('interview_scheduled_interviewer', self.hr.email)])
            ctx = sent[1][2]
            self.assertEqual((ctx['candidate_name'], ctx['position_applied'], ctx['interview_time_display'],
                              ctx['interview_mode_display'], ctx['location_details']),
                             (cand.name, 'Engineer', '11:30 AM', 'Video Call', 'https://meet.example.com/abc'))
            self.assertTrue(ctx['interview_date_display'])
            self.assertIn('assigned', ctx['interview_notice'])
            logged = set(CandidateEmail.objects.filter(candidate=cand).values_list('template_used', 'to_email'))
            self.assertEqual(logged, {('interview_scheduled_candidate', cand.email),
                                      ('interview_scheduled_interviewer', self.hr.email)})

    def test_detail_changes_update_candidate_and_interviewer(self):
        self._schedule(self.c_north, self.hr)
        for change in ({'interview_time': '15:00'}, {'interview_mode': 'in_person', 'meeting_link': ''},
                       {'branch': self.south.pk}):   # in person: the branch is the venue
            with self.subTest(change=change):
                scheduled, cancelled = self._edit(self.c_north, **change)
                cancelled.assert_not_called()
                sent = self._deliver_invites(scheduled)
                self.assertEqual([to for _, to, _ in sent], [self.c_north.email, self.hr.email])
                self.assertIn('updated', sent[1][2]['interview_notice'])

    def test_unrelated_edits_send_nothing(self):
        self._schedule(self.c_north, self.hr)
        for change in ({'notes': 'Strong profile'}, {'phone': '9876543210'}, {}):
            with self.subTest(change=change):
                scheduled, cancelled = self._edit(self.c_north, **change)
                scheduled.assert_not_called()
                cancelled.assert_not_called()

    def test_replacing_the_interviewer(self):
        self._schedule(self.public, self.hr)
        scheduled, cancelled = self._edit(self.public, interviewer=self.other.pk)
        invites = self._deliver_invites(scheduled)
        self.assertEqual([(t, to) for t, to, _ in invites],
                         [('interview_scheduled_interviewer', self.other.email)])   # candidate not emailed
        released = self._deliver_cancellations(cancelled)
        self.assertEqual([(t, to) for t, to, _ in released],
                         [('interview_cancelled_interviewer', self.hr.email)])
        self.assertIn('another interviewer', released[0][2]['interview_notice'])
        self.assertEqual(released[0][2]['interviewer_name'], self.hr.full_name)

    def test_reject_then_reopen_cancels_once(self):
        self._schedule(self.c_north, self.hr)
        with mock.patch(self.CANCELLED) as cancelled, self.captureOnCommitCallbacks(execute=True), \
                mock.patch('apps.recruitment.views._send_candidate_email', return_value=CandidateEmail.STATUS_SENT):
            resp = self.cl.patch(reverse('candidate-status', args=[self.c_north.pk]), {'status': 'rejected'},
                                 format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        sent = self._deliver_cancellations(cancelled)
        self.assertEqual([(t, to) for t, to, _ in sent],
                         [('interview_cancelled_candidate', self.c_north.email),
                          ('interview_cancelled_interviewer', self.hr.email)])
        self.assertIn('cancelled', sent[1][2]['interview_notice'])
        self.assertEqual(self._deliver_cancellations(cancelled), [])     # a repeat delivery sends nothing

        with mock.patch(self.CANCELLED) as cancelled, self.captureOnCommitCallbacks(execute=True):
            resp = self.cl.post(reverse('candidate-reopen', args=[self.c_north.pk]),
                                {'position_applied': 'Analyst'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(cancelled.call_args.kwargs['kwargs']['interview']['position_applied'], 'Engineer')
        self.assertEqual(self._deliver_cancellations(cancelled), [])     # already told on Reject

    def test_reopen_cancels_when_reject_did_not(self):
        self._schedule(self.c_north, self.hr)
        # Rejected before cancellation emails existed: nobody has been told yet.
        Candidate.objects.filter(pk=self.c_north.pk).update(status=Candidate.STATUS_REJECTED)
        with mock.patch(self.CANCELLED) as cancelled, self.captureOnCommitCallbacks(execute=True):
            self.cl.post(reverse('candidate-reopen', args=[self.c_north.pk]), {}, format='json')
        self.assertEqual([to for _, to, _ in self._deliver_cancellations(cancelled)],
                         [self.c_north.email, self.hr.email])

    def test_no_cancellation_for_past_or_never_notified_interviews(self):
        past = timezone.localdate() - datetime.timedelta(days=1)
        # Scheduled before this change (no invitation in Email Logs).
        Candidate.objects.filter(pk=self.c_north.pk).update(interview_date=self.future, interviewer=self.hr)
        Candidate.objects.filter(pk=self.public.pk).update(interview_date=past, interviewer=self.hr,
                                                            status=Candidate.STATUS_INTERVIEW_DONE)
        with mock.patch(self.CANCELLED) as cancelled, self.captureOnCommitCallbacks(execute=True), \
                mock.patch('apps.recruitment.views._send_candidate_email', return_value=CandidateEmail.STATUS_SENT):
            for cand in (self.c_north, self.public):
                self.cl.patch(reverse('candidate-status', args=[cand.pk]), {'status': 'rejected'}, format='json')
        self.assertEqual(cancelled.call_count, 1)                        # the past interview queues nothing
        self.assertEqual(self._deliver_cancellations(cancelled), [])

    def test_interviewer_skipped_when_no_longer_assigned_or_decided(self):
        from apps.recruitment.views import _deliver_interview_emails
        Candidate.objects.filter(pk=self.c_north.pk).update(interview_date=self.future, interviewer=self.other)
        with mock.patch(self.SEND) as send:
            _deliver_interview_emails(self.c_north.pk, interviewer_id=self.hr.pk)   # replaced meanwhile
            Candidate.objects.filter(pk=self.c_north.pk).update(status=Candidate.STATUS_REJECTED)
            _deliver_interview_emails(self.c_north.pk, notify_candidate=False, interviewer_id=self.other.pk)
            _deliver_interview_emails(self.c_north.pk)                                # tasks queued before deploy
        self.assertEqual([c.kwargs['recipient_email'] for c in send.call_args_list],
                         [self.c_north.email, self.c_north.email])
