"""The lifecycle endpoints: create as draft / publish / schedule, edit, delete (drafts only), archive, read state, the management
list and who may use each of them."""
from __future__ import annotations

import datetime

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import AuditLog
from apps.announcements.attachment_test_support import FakeStorageMixin, upload_pdf
from apps.announcements.lifecycle_test_support import (
    LIST_URL, MANAGE_URL, api, bell_items, branch, draft, make_employee, make_poster, make_reader_with, url,
)
from apps.announcements.models import Announcement, AnnouncementRecipient
from apps.announcements.services_publish import publish_announcement

BASE = {'title': 'Town hall', 'body': 'Friday 4 pm.', 'category': 'event', 'visibility': 'all'}


def _published(**fields) -> Announcement:
    announcement = draft(**fields)
    publish_announcement(announcement.id)
    announcement.refresh_from_db()
    return announcement


class CreateTests(TestCase):
    def setUp(self):
        self.poster = make_poster()
        self.reader = make_employee()

    def test_publish_is_the_default_and_reports_how_many_people_it_reached(self):
        response = api(self.poster).post(LIST_URL, {**BASE, 'priority': 'urgent'}, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        body = response.json()
        result = body['data']['publish_result']
        self.assertEqual((body['data']['status'], body['data']['priority'], result['status']), ('published', 'urgent', 'published'))
        self.assertEqual(result['recipients'], AnnouncementRecipient.objects.count())
        self.assertIn('published to', body['message'])
        actions = list(AuditLog.objects.filter(module='announcements', object_id=str(body['data']['id'])).values_list('action', flat=True))
        self.assertCountEqual(actions, ['announcement_created', 'announcement_published'])

    def test_a_future_publish_time_schedules_it(self):
        later = (timezone.now() + datetime.timedelta(days=1)).isoformat()
        response = api(self.poster).post(LIST_URL, {**BASE, 'publish_at': later}, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()['data']['status'], 'scheduled')
        self.assertEqual(response.json()['data']['publish_result']['recipients'], 0)
        self.assertEqual(api(self.reader).get(LIST_URL).json()['data']['results'], [])

    def test_email_is_off_unless_asked_for(self):
        response = api(self.poster).post(LIST_URL, BASE, format='json')
        self.assertFalse(response.json()['data']['send_email'])
        self.assertTrue(response.json()['data']['notify_in_app'])

    def test_expiry_must_come_after_the_publish_time_and_title_and_body_are_required(self):
        soon = timezone.now() + datetime.timedelta(hours=2)
        bad = api(self.poster).post(LIST_URL, {**BASE, 'publish_at': soon.isoformat(), 'expires_at': (soon - datetime.timedelta(hours=1)).isoformat()}, format='json')
        self.assertEqual(bad.status_code, 400)
        self.assertIn('expires_at', bad.json()['data'])
        past = api(self.poster).post(LIST_URL, {**BASE, 'expires_at': (timezone.now() - datetime.timedelta(minutes=1)).isoformat()}, format='json')
        self.assertEqual(past.status_code, 400)
        blank = api(self.poster).post(LIST_URL, {**BASE, 'title': '  ', 'body': ''}, format='json')
        self.assertEqual(blank.status_code, 400)
        self.assertFalse(Announcement.objects.exists())


class EditTests(TestCase):
    def setUp(self):
        self.poster = make_poster()
        self.reader = make_employee()

    def test_editing_a_published_announcement_never_notifies_again(self):
        announcement = _published(posted_by=self.poster)
        before = bell_items(announcement).count()
        response = api(self.poster).patch(url(announcement.id), {'title': 'Corrected title', 'send_email': True, 'action': 'publish'}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(bell_items(announcement).count(), before)
        self.assertFalse(response.json()['data']['publish_result']['changed'])
        updated = AuditLog.objects.get(action='announcement_updated', object_id=str(announcement.id))
        self.assertEqual(updated.changes['title']['after'], 'Corrected title')

    def test_the_audience_of_a_published_announcement_cannot_change(self):
        announcement = _published(posted_by=self.poster)
        response = api(self.poster).patch(url(announcement.id), {'visibility': 'branch', 'target_branch': branch().id}, format='json')
        self.assertEqual(response.status_code, 409)
        announcement.refresh_from_db()
        self.assertEqual(announcement.visibility, 'all')

    def test_the_text_of_an_expired_announcement_can_still_be_corrected_but_not_given_a_past_expiry(self):
        announcement = _published(posted_by=self.poster)
        Announcement.objects.filter(pk=announcement.pk).update(expires_at=timezone.now() - datetime.timedelta(hours=1))
        fixed = api(self.poster).patch(url(announcement.id), {'title': 'Fixed typo'}, format='json')
        self.assertEqual(fixed.status_code, 200, fixed.content)
        self.assertEqual(fixed.json()['data']['status'], 'expired')
        moved = api(self.poster).patch(url(announcement.id), {'expires_at': (timezone.now() - datetime.timedelta(minutes=5)).isoformat()}, format='json')
        self.assertEqual(moved.status_code, 400)
        self.assertIn('expires_at', moved.json()['data'])

    def test_a_draft_can_be_edited_then_published_in_one_request(self):
        announcement = draft(posted_by=self.poster)
        response = api(self.poster).put(url(announcement.id), {**BASE, 'action': 'publish'}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['data']['status'], 'published')
        self.assertEqual(bell_items(announcement).filter(user=self.reader).count(), 1)

    def test_clearing_the_time_of_a_scheduled_announcement_makes_it_a_draft_again(self):
        announcement = draft(posted_by=self.poster, publish_at=timezone.now() + datetime.timedelta(days=2))
        publish_announcement(announcement.id)
        response = api(self.poster).patch(url(announcement.id), {'publish_at': None}, format='json')
        self.assertEqual(response.json()['data']['status'], 'draft')


class DeleteTests(FakeStorageMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.poster = make_poster()

    def test_only_drafts_and_scheduled_announcements_can_be_deleted(self):
        client = api(self.poster)
        published = _published(posted_by=self.poster)
        refused = client.delete(url(published.id))
        self.assertEqual(refused.status_code, 409)
        self.assertEqual(refused.json()['message'], 'Published announcements are archived, not deleted.')
        self.assertTrue(Announcement.objects.filter(pk=published.pk).exists())

        scheduled = draft(posted_by=self.poster, publish_at=timezone.now() + datetime.timedelta(days=1))
        publish_announcement(scheduled.id)
        self.assertEqual(client.delete(url(scheduled.id)).status_code, 200)
        a_draft = draft(posted_by=self.poster)
        self.assertEqual(client.delete(url(a_draft.id)).status_code, 200)
        self.assertEqual(AuditLog.objects.filter(action='announcement_draft_deleted').count(), 2)

    def test_archived_announcements_cannot_be_deleted_either(self):
        announcement = _published(posted_by=self.poster)
        self.assertEqual(api(self.poster).post(url(announcement.id, 'archive')).status_code, 200)
        self.assertEqual(api(self.poster).delete(url(announcement.id)).status_code, 409)


class ReadStateTests(TestCase):
    def setUp(self):
        self.reader = make_employee()
        self.first = _published(title='First')
        self.second = _published(title='Second')

    def test_the_feed_marks_unread_rows_and_filters_to_them(self):
        client = api(self.reader)
        feed = client.get(LIST_URL).json()['data']
        self.assertEqual(feed['unread_count'], 2)
        self.assertEqual({row['title']: row['is_read'] for row in feed['results']}, {'First': False, 'Second': False})

        read = client.post(url(self.first.id, 'read'))
        self.assertEqual(read.status_code, 200)
        self.assertEqual(read.json()['data']['unread_count'], 1)
        self.assertTrue(bell_items(self.first).get(user=self.reader).is_read)
        unread_only = client.get(LIST_URL, {'unread': '1'}).json()['data']
        self.assertEqual([row['title'] for row in unread_only['results']], ['Second'])
        self.assertEqual(unread_only['unread_count'], 1)

    def test_opening_through_the_view_endpoint_also_marks_it_read(self):
        api(self.reader).post(url(self.second.id, 'view'))
        self.assertIsNotNone(AnnouncementRecipient.objects.get(announcement=self.second, user=self.reader).read_at)

    def test_someone_who_joined_later_gets_a_row_when_they_read_it(self):
        newcomer = make_employee()
        self.assertFalse(AnnouncementRecipient.objects.filter(user=newcomer).exists())
        self.assertEqual(api(newcomer).get(LIST_URL).json()['data']['unread_count'], 2)
        api(newcomer).post(url(self.first.id, 'read'))
        self.assertIsNotNone(AnnouncementRecipient.objects.get(announcement=self.first, user=newcomer).read_at)

    def test_people_outside_the_audience_cannot_read_or_view_it(self):
        branch_a = branch()
        for_a = _published(visibility='branch', target_branch=branch_a)
        outsider = make_employee()
        self.assertEqual(api(outsider).post(url(for_a.id, 'read')).status_code, 404)
        self.assertEqual(api(outsider).post(url(for_a.id, 'view')).status_code, 404)
        for_a.refresh_from_db()
        self.assertEqual(for_a.views_count, 0)


class ManageListTests(TestCase):
    def setUp(self):
        self.poster = make_poster()
        self.readers = [make_employee(), make_employee()]

    def test_counts_and_status_filters(self):
        announcement = _published(title='Counted', posted_by=self.poster)
        draft(title='Still a draft', posted_by=self.poster)
        api(self.readers[0]).post(url(announcement.id, 'read'))
        client = api(self.poster)
        data = client.get(MANAGE_URL).json()['data']
        row = next(item for item in data['results'] if item['title'] == 'Counted')
        total = AnnouncementRecipient.objects.filter(announcement=announcement).count()
        self.assertEqual((row['recipients'], row['read'], row['unread']), (total, 1, total - 1))
        self.assertEqual((row['status'], row['can_archive'], row['can_delete']), ('published', True, False))
        self.assertEqual(data['status_counts']['draft'], 1)
        drafts = client.get(MANAGE_URL, {'status': 'draft'}).json()['data']['results']
        self.assertEqual([item['title'] for item in drafts], ['Still a draft'])
        self.assertTrue(drafts[0]['can_publish'] and drafts[0]['can_delete'])

    def test_expired_is_its_own_filter(self):
        announcement = _published(title='Gone', posted_by=self.poster)
        Announcement.objects.filter(pk=announcement.pk).update(expires_at=timezone.now() - datetime.timedelta(minutes=1))
        client = api(self.poster)
        self.assertEqual([r['title'] for r in client.get(MANAGE_URL, {'status': 'expired'}).json()['data']['results']], ['Gone'])
        self.assertEqual(client.get(MANAGE_URL, {'status': 'published'}).json()['data']['results'], [])

    def test_the_page_is_twenty_rows_with_no_query_per_row(self):
        for _ in range(23):
            draft(posted_by=self.poster)
        client = api(self.poster)
        client.get(MANAGE_URL)                               # warm up permission caches
        with self.assertNumQueries(self._queries_for_one_page(client)):
            data = client.get(MANAGE_URL).json()['data']
        self.assertEqual((len(data['results']), data['count'], data['total_pages']), (20, 23, 2))

    def _queries_for_one_page(self, client) -> int:
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as small:
            client.get(MANAGE_URL, {'page_size': 2})
        return len(small.captured_queries)                   # the same number of queries for 2 rows as for 20


class PermissionTests(TestCase):
    def setUp(self):
        self.employee = make_reader_with()
        self.announcement = _published(posted_by=make_poster())

    def test_a_plain_employee_cannot_create_publish_archive_delete_or_manage(self):
        client = api(self.employee)
        a_draft = draft()
        self.assertEqual(client.post(LIST_URL, BASE, format='json').status_code, 403)
        self.assertEqual(client.post(url(a_draft.id, 'publish')).status_code, 403)
        self.assertEqual(client.post(url(self.announcement.id, 'archive')).status_code, 403)
        self.assertEqual(client.delete(url(a_draft.id)).status_code, 403)
        self.assertEqual(client.get(MANAGE_URL).status_code, 403)
        a_draft.refresh_from_db()
        self.assertEqual(a_draft.status, 'draft')

    def test_posting_alone_does_not_allow_archiving_or_touching_someone_elses_draft(self):
        creator = make_reader_with('announcements.create')
        client = api(creator)
        self.assertEqual(client.post(url(self.announcement.id, 'archive')).status_code, 403)
        self.assertEqual(client.post(url(draft(posted_by=make_poster()).id, 'publish')).status_code, 404)
        self.assertEqual(client.get(MANAGE_URL).status_code, 200)

    def test_an_editor_cannot_archive_another_persons_post_without_settings_rights(self):
        editor = make_reader_with('announcements.edit')
        self.assertEqual(api(editor).post(url(self.announcement.id, 'archive')).status_code, 403)


class DraftAttachmentTests(FakeStorageMixin, TestCase):
    def test_attachments_of_a_draft_are_not_downloadable_by_employees_until_it_is_published(self):
        poster, employee = make_poster(), make_reader_with()
        response = api(poster).post(LIST_URL, {**BASE, 'action': 'draft', 'documents': [upload_pdf()]}, format='multipart')
        self.assertEqual(response.status_code, 201, response.content)
        data = response.json()['data']
        path = f"{LIST_URL}{data['id']}/attachments/{data['attachments'][0]['id']}/download/"
        self.assertEqual(api(employee).get(path).status_code, 404)
        self.assertEqual(api(poster).get(path).status_code, 302)          # the author can check the file before publishing
        self.assertEqual(api(poster).post(url(data['id'], 'publish')).status_code, 200)
        self.assertEqual(api(employee).get(path).status_code, 302)
