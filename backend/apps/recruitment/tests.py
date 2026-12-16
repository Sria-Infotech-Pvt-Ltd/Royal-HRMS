"""Regression tests for the bugs fixed in the 2026-07-22 engineering audit."""
from __future__ import annotations

from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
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
from apps.recruitment.models import CandidateEmail, CandidateLog  # noqa: E402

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
        for status in (Candidate.STATUS_REJECTED, Candidate.STATUS_PENDING, Candidate.STATUS_SCREENING):
            with self.subTest(status=status):
                Candidate.objects.filter(pk=self.c_north.pk).update(status=Candidate.STATUS_INTERVIEW_SCHEDULED)
                resp, _ = self._set(status, self.TODAY + datetime.timedelta(days=5), None)
                self.assertEqual(resp.status_code, 200, resp.data)

    def test_branch_scope_is_checked_before_the_schedule(self):
        url = reverse('candidate-status', args=[self.c_south.pk])
        resp = self.api(self.hr).patch(url, {'status': Candidate.STATUS_INTERVIEW_DONE}, format='json')
        self.assertEqual(resp.status_code, 403)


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
