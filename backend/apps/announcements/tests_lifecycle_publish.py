"""Publishing an announcement: who gets it, that nobody is notified twice, scheduling, expiry and archiving."""
from __future__ import annotations

import datetime
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import OrgUnit
from apps.announcements.lifecycle_test_support import api, bell_items, branch, draft, make_employee, make_poster, place, url, unique
from apps.announcements.models import Announcement, AnnouncementRecipient
from apps.announcements.services_feed import visible_feed
from apps.announcements.services_publish import LifecycleError, archive_announcement, publish_announcement
from apps.announcements.tasks import publish_due_announcements
from apps.notifications.models import Notification

HOUR = datetime.timedelta(hours=1)


def _titles(user) -> set[str]:
    return set(visible_feed(user).values_list('title', flat=True))


class DraftTests(TestCase):
    def test_a_draft_is_invisible_to_employees_and_notifies_nobody(self):
        employee = make_employee()
        announcement = draft(title='Not yet')
        self.assertEqual(_titles(employee), set())
        self.assertEqual(api(employee).get(url(announcement.id)).status_code, 404)
        self.assertFalse(Notification.objects.filter(module='announcement').exists())
        self.assertFalse(AnnouncementRecipient.objects.exists())

    def test_saving_a_draft_through_the_api_notifies_nobody(self):
        make_employee()
        response = api(make_poster()).post('/api/announcements/', {
            'title': 'Draft only', 'body': 'x', 'category': 'general', 'visibility': 'all', 'action': 'draft',
        }, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()['data']['status'], 'draft')
        self.assertFalse(Notification.objects.filter(module='announcement').exists())


class PublishTests(TestCase):
    def setUp(self):
        self.readers = [make_employee(), make_employee()]

    def test_one_notification_per_eligible_recipient(self):
        announcement = draft(title='Office closed')
        result = publish_announcement(announcement.id)
        eligible = AnnouncementRecipient.objects.filter(announcement=announcement).count()
        self.assertEqual((result['status'], result['changed']), ('published', True))
        self.assertEqual(result['recipients'], eligible)
        self.assertEqual(result['notified'], eligible)
        self.assertEqual(bell_items(announcement).count(), eligible)
        for reader in self.readers:
            self.assertEqual(bell_items(announcement).filter(user=reader).count(), 1)
            self.assertIn('Office closed', _titles(reader))
        self.assertFalse(AnnouncementRecipient.objects.filter(announcement=announcement, notified_at__isnull=True).exists())

    def test_publishing_twice_or_retrying_creates_no_duplicates(self):
        announcement = draft()
        first = publish_announcement(announcement.id)
        notifications = bell_items(announcement).count()
        for _ in range(3):
            again = publish_announcement(announcement.id)
            self.assertFalse(again['changed'])
            self.assertEqual((again['recipients'], again['notified']), (first['recipients'], first['notified']))
        self.assertEqual(bell_items(announcement).count(), notifications)
        self.assertEqual(AnnouncementRecipient.objects.filter(announcement=announcement).count(), first['recipients'])

    def test_a_double_click_on_publish_notifies_once(self):
        poster = make_poster()
        announcement = draft(posted_by=poster)
        client = api(poster)
        responses = [client.post(url(announcement.id, 'publish')) for _ in range(2)]
        self.assertEqual([r.status_code for r in responses], [200, 200])
        self.assertTrue(responses[0].json()['data']['publish_result']['changed'])
        self.assertFalse(responses[1].json()['data']['publish_result']['changed'])
        for reader in self.readers:
            self.assertEqual(bell_items(announcement).filter(user=reader).count(), 1)

    def test_without_in_app_notification_people_are_recorded_but_not_notified(self):
        announcement = draft(notify_in_app=False)
        result = publish_announcement(announcement.id)
        self.assertGreaterEqual(result['recipients'], 2)
        self.assertEqual(result['notified'], 0)
        self.assertFalse(bell_items(announcement).exists())

    def test_the_email_is_queued_only_when_asked_for_and_only_after_commit(self):
        with mock.patch('apps.announcements.tasks.send_announcement_email_task.apply_async') as queued:
            with self.captureOnCommitCallbacks(execute=True):
                publish_announcement(draft(send_email=False).id)
            queued.assert_not_called()
            with self.captureOnCommitCallbacks(execute=True) as callbacks:
                emailed = draft(send_email=True)
                publish_announcement(emailed.id)
                queued.assert_not_called()                    # not before the transaction commits
            self.assertTrue(callbacks)
            queued.assert_called_once_with(args=[emailed.id], retry=False, ignore_result=True)


class EligibilityTests(TestCase):
    def test_disabled_departed_and_not_onboarded_people_get_nothing(self):
        active = make_employee()
        disabled = make_employee(login_disabled=True)
        departed = make_employee(is_active=False)
        never_activated = make_employee(account_activated_at=None)
        onboarding = make_employee()
        type(onboarding).objects.filter(pk=onboarding.pk).update(onboarding_status='submitted')
        announcement = draft()
        publish_announcement(announcement.id)
        recipients = set(AnnouncementRecipient.objects.filter(announcement=announcement).values_list('user_id', flat=True))
        self.assertIn(active.id, recipients)
        for person in (disabled, departed, never_activated, onboarding):
            self.assertNotIn(person.id, recipients)
            self.assertFalse(bell_items(announcement).filter(user=person).exists())

    def test_disabled_people_get_no_email_either(self):
        from apps.announcements.services_recipients import email_recipients
        allowed, switched_off = make_employee(), make_employee(login_disabled=True)
        type(allowed).objects.filter(pk=allowed.pk).update(email='on@example.com')
        type(allowed).objects.filter(pk=switched_off.pk).update(email='off@example.com')
        announcement = draft()
        publish_announcement(announcement.id)
        addresses = email_recipients(announcement)
        self.assertIn('on@example.com', addresses)
        self.assertNotIn('off@example.com', addresses)


class AudienceTests(TestCase):
    def test_a_branch_announcement_reaches_that_branch_only(self):
        branch_a, branch_b = branch(), branch()
        in_a, in_b = make_employee(branch=branch_a.branch_name), make_employee(branch=branch_b.branch_name)
        announcement = draft(visibility='branch', target_branch=branch_a, title='Branch A notice')
        publish_announcement(announcement.id)
        self.assertTrue(bell_items(announcement).filter(user=in_a).exists())
        self.assertFalse(bell_items(announcement).filter(user=in_b).exists())
        self.assertIn('Branch A notice', _titles(in_a))
        self.assertNotIn('Branch A notice', _titles(in_b))

    def test_a_department_announcement_reaches_the_unit_and_its_sub_units(self):
        parent = OrgUnit.objects.create(name=unique('Dept'))
        child = OrgUnit.objects.create(name=unique('Team'), parent=parent)
        other = OrgUnit.objects.create(name=unique('Other'))
        in_child, in_other = make_employee(), make_employee()
        place(in_child, child)
        place(in_other, other)
        announcement = draft(visibility='department', target_org_unit=parent)
        publish_announcement(announcement.id)
        recipients = set(AnnouncementRecipient.objects.filter(announcement=announcement).values_list('user_id', flat=True))
        self.assertEqual(recipients, {in_child.id})


class ScheduleTests(TestCase):
    def test_a_future_publish_time_schedules_it_and_the_task_publishes_it_when_due(self):
        reader = make_employee()
        announcement = draft(publish_at=timezone.now() + HOUR, title='Later')
        result = publish_announcement(announcement.id)
        self.assertEqual((result['status'], result['recipients'], result['notified']), ('scheduled', 0, 0))
        self.assertEqual(publish_due_announcements()['published'], 0)           # not before its time
        self.assertNotIn('Later', _titles(reader))
        self.assertFalse(bell_items(announcement).exists())

        Announcement.objects.filter(pk=announcement.pk).update(publish_at=timezone.now() - datetime.timedelta(seconds=5))
        self.assertEqual(publish_due_announcements()['published'], 1)
        announcement.refresh_from_db()
        self.assertEqual(announcement.status, 'published')
        self.assertIn('Later', _titles(reader))
        self.assertEqual(bell_items(announcement).filter(user=reader).count(), 1)
        self.assertEqual(publish_due_announcements()['due'], 0)                  # a second run finds nothing to do
        self.assertEqual(bell_items(announcement).filter(user=reader).count(), 1)


class ExpiryAndArchiveTests(TestCase):
    def setUp(self):
        self.reader = make_employee()

    def test_an_expired_announcement_is_hidden_from_employees(self):
        announcement = draft(title='Old news')
        publish_announcement(announcement.id)
        Announcement.objects.filter(pk=announcement.pk).update(expires_at=timezone.now() - datetime.timedelta(minutes=1))
        announcement.refresh_from_db()
        self.assertEqual(announcement.effective_status(), 'expired')
        self.assertNotIn('Old news', _titles(self.reader))
        self.assertEqual(api(self.reader).get(url(announcement.id)).status_code, 404)

    def test_archiving_hides_it_and_clears_its_bell_items(self):
        poster = make_poster()
        announcement = draft(title='Archive me', posted_by=poster)
        publish_announcement(announcement.id)
        archive_announcement(announcement.id, actor=poster)
        announcement.refresh_from_db()
        self.assertEqual(announcement.status, 'archived')
        self.assertIsNotNone(announcement.archived_at)
        self.assertNotIn('Archive me', _titles(self.reader))
        self.assertFalse(bell_items(announcement).filter(is_read=False).exists())
        archive_announcement(announcement.id, actor=poster)                      # archiving again is harmless

    def test_a_draft_cannot_be_archived(self):
        with self.assertRaises(LifecycleError):
            archive_announcement(draft().id, actor=make_poster())
