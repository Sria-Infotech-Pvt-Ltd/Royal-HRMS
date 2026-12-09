"""
Dashboard "Latest Announcement" banner and the announcement detail endpoint
(used by the dashboard View modal) only return posts the user may see:
company-wide posts, or posts targeted at the user's own branch / department.
"""
from __future__ import annotations

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import Department
from apps.announcements.models import Announcement
from apps.branch.models import Branch, City, State
from config.test_runner import TEST_COMPANY_CODE

_BANNER = '/api/dashboard/announcement/'


def _login(client, email):
    resp = client.post(reverse('login'), {'company_code': TEST_COMPANY_CODE, 'email': email,
                                          'password': 'TestPass123!'}, format='json')
    assert resp.status_code == 200, resp.data


class AnnouncementVisibilityTests(TestCase):
    def setUp(self):
        cache.clear()
        state = State.objects.create(name='VisState', code='VS1')
        city = City.objects.create(name='VisCity', state=state)
        self.branch_a = Branch.objects.create(branch_code='VSA', branch_name='VisBranchA', status=Branch.STATUS_ACTIVE,
                                              state=state, city=city)
        self.branch_b = Branch.objects.create(branch_code='VSB', branch_name='VisBranchB', status=Branch.STATUS_ACTIVE,
                                              state=state, city=city)
        self.dept = Department.objects.create(name='VisDept')
        emp_role = make_role('vis_emp')
        self.emp_a = make_user('vis.a@test.com', role=emp_role, branch=self.branch_a.branch_name, department='Other')
        self.emp_b = make_user('vis.b@test.com', role=emp_role, branch=self.branch_b.branch_name,
                               department=self.dept.name)
        editor_role = make_role('vis_editor', permission_codenames=['announcements.edit'])
        self.editor = make_user('vis.ed@test.com', role=editor_role, branch=self.branch_a.branch_name)

    def _post(self, title, **over):
        fields = dict(title=title, body=f'{title} body\nsecond line', category=Announcement.CATEGORY_GENERAL,
                      visibility=Announcement.VISIBILITY_ALL)
        fields.update(over)
        return Announcement.objects.create(**fields)

    def _client(self, user):
        api = APIClient()
        _login(api, user.email)
        return api

    def test_banner_skips_posts_targeted_at_other_branches(self):
        everyone = self._post('Company-wide')
        self._post('Branch B only', visibility=Announcement.VISIBILITY_BRANCH, target_branch=self.branch_b)  # newest
        # Branch A employee: the newest post is for branch B, so they get the company-wide one.
        data = self._client(self.emp_a).get(_BANNER).data['data']
        self.assertEqual((data['id'], data['title']), (everyone.id, 'Company-wide'))
        # Branch B employee sees the branch post.
        self.assertEqual(self._client(self.emp_b).get(_BANNER).data['data']['title'], 'Branch B only')

    def test_banner_respects_department_targeting_and_editors_see_all(self):
        self._post('Company-wide')
        dept_post = self._post('Dept only', visibility=Announcement.VISIBILITY_DEPARTMENT, target_department=self.dept)
        self.assertEqual(self._client(self.emp_b).get(_BANNER).data['data']['id'], dept_post.id)
        self.assertEqual(self._client(self.emp_a).get(_BANNER).data['data']['title'], 'Company-wide')
        self.assertEqual(self._client(self.editor).get(_BANNER).data['data']['id'], dept_post.id)

    def test_banner_returns_none_when_nothing_is_visible(self):
        self._post('Branch B only', visibility=Announcement.VISIBILITY_BRANCH, target_branch=self.branch_b)
        resp = self._client(self.emp_a).get(_BANNER)
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn('id', resp.data['data'])          # empty payload ({}), as for "no announcements"

    def test_banner_response_shape_unchanged(self):
        post = self._post('Shape', is_pinned=True)
        data = self._client(self.emp_a).get(_BANNER).data['data']
        self.assertEqual(set(data), {'id', 'title', 'body', 'category', 'visibility', 'is_pinned', 'posted_by',
                                     'created_at'})
        self.assertEqual((data['id'], data['body'], data['is_pinned']), (post.id, 'Shape body\nsecond line', True))

    def test_detail_for_view_modal_returns_full_post_only_when_visible(self):
        own = self._post('Branch A post', visibility=Announcement.VISIBILITY_BRANCH, target_branch=self.branch_a)
        other = self._post('Branch B post', visibility=Announcement.VISIBILITY_BRANCH, target_branch=self.branch_b)
        api = self._client(self.emp_a)
        resp = api.get(reverse('announcement-detail', kwargs={'pk': own.pk}))
        self.assertEqual(resp.status_code, 200)
        data = resp.data['data']
        self.assertEqual((data['title'], data['body'], data['target_branch_name']),
                         ('Branch A post', 'Branch A post body\nsecond line', 'VisBranchA'))
        self.assertEqual(api.get(reverse('announcement-detail', kwargs={'pk': other.pk})).status_code, 404)
        self.assertEqual(api.get(reverse('announcement-detail', kwargs={'pk': 999999})).status_code, 404)


class BannerAndViewAllTests(TestCase):
    """Banner: latest eligible pinned post, else latest eligible post. View All: every eligible post."""

    def setUp(self):
        import datetime
        from django.utils import timezone
        cache.clear()
        state = State.objects.create(name='BAState', code='BA1')
        city = City.objects.create(name='BACity', state=state)
        self.sury = Branch.objects.create(branch_code='BAS', branch_name='Suryapet', status=Branch.STATUS_ACTIVE,
                                          state=state, city=city)
        self.hyd = Branch.objects.create(branch_code='BAH', branch_name='Hyderabad', status=Branch.STATUS_ACTIVE,
                                         state=state, city=city)
        role = make_role('ba_employee')                       # no announcement permissions at all
        self.emp = make_user('ba.emp@test.com', role=role, branch='Suryapet')
        self.other = make_user('ba.other@test.com', role=role, branch='Hyderabad')
        self.nobranch = make_user('ba.none@test.com', role=role, branch='')
        self._t0 = timezone.now() - datetime.timedelta(days=1)
        self._n = 0

    def _post(self, title, category=Announcement.CATEGORY_GENERAL, branch=None, pinned=False):
        import datetime
        a = Announcement.objects.create(
            title=title, body=f'{title} body', category=category, is_pinned=pinned,
            visibility=Announcement.VISIBILITY_BRANCH if branch else Announcement.VISIBILITY_ALL, target_branch=branch,
        )
        self._n += 1                                          # strictly increasing creation times
        Announcement.objects.filter(pk=a.pk).update(created_at=self._t0 + datetime.timedelta(minutes=self._n))
        return a

    def _api(self, user):
        api = APIClient()
        _login(api, user.email)
        return api

    def _titles(self, user, **params):
        data = self._api(user).get(reverse('announcement-list-create'), params).data['data']
        return [r['title'] for r in data['results']], data

    # ── Dashboard banner ────────────────────────────────────────────────────
    def test_latest_eligible_pinned_post_wins(self):
        self._post('Old pinned', pinned=True, branch=self.sury)
        self._post('Newer pinned', pinned=True)
        self._post('Newest unpinned', branch=self.sury)
        self.assertEqual(self._api(self.emp).get(_BANNER).data['data']['title'], 'Newer pinned')

    def test_latest_eligible_post_when_nothing_pinned(self):
        for cat in ('general', 'policy', 'event', 'celebration'):
            self._post(f'Suryapet {cat}', category=cat, branch=self.sury)
        self.assertEqual(self._api(self.emp).get(_BANNER).data['data']['title'], 'Suryapet celebration')
        self._post('Newest policy', category='policy', branch=self.sury)
        self.assertEqual(self._api(self.emp).get(_BANNER).data['data']['category'], 'policy')   # not category-bound

    def test_other_branch_pinned_post_never_shown(self):
        self._post('Company post')
        self._post('Hyderabad pinned', pinned=True, branch=self.hyd)
        self.assertEqual(self._api(self.emp).get(_BANNER).data['data']['title'], 'Company post')
        self.assertEqual(self._api(self.other).get(_BANNER).data['data']['title'], 'Hyderabad pinned')

    # ── View All (Announcements page list API) ─────────────────────────────
    def test_view_all_lists_every_eligible_post_in_all_categories(self):
        for cat in ('general', 'policy', 'event', 'celebration'):
            self._post(f'Suryapet {cat}', category=cat, branch=self.sury)
        self._post('Company pinned', pinned=True)
        self._post('Hyderabad only', branch=self.hyd)
        titles, data = self._titles(self.emp)
        self.assertEqual(titles, ['Company pinned', 'Suryapet celebration', 'Suryapet event', 'Suryapet policy',
                                  'Suryapet general'])                        # pinned first, then newest
        self.assertEqual(data['count'], 5)
        self.assertNotIn('Hyderabad only', titles)

    def test_view_all_category_filter_still_works(self):
        self._post('Suryapet policy', category='policy', branch=self.sury)
        self._post('Company event', category='event')
        titles, _ = self._titles(self.emp, category='policy')
        self.assertEqual(titles, ['Suryapet policy'])

    def test_missing_branch_sees_company_posts_only(self):
        self._post('Company post')
        self._post('Suryapet post', branch=self.sury)
        titles, _ = self._titles(self.nobranch)
        self.assertEqual(titles, ['Company post'])
        self.assertEqual(self._api(self.nobranch).get(_BANNER).data['data']['title'], 'Company post')

    # ── Read-only for employees ────────────────────────────────────────────
    def test_employee_cannot_publish_edit_or_delete(self):
        post = self._post('Suryapet post', branch=self.sury)
        api = self._api(self.emp)
        create = api.post(reverse('announcement-list-create'),
                          {'title': 'x', 'body': 'y', 'category': 'general', 'visibility': 'all'}, format='json')
        self.assertEqual(create.status_code, 403)
        detail = reverse('announcement-detail', kwargs={'pk': post.pk})
        self.assertEqual(api.put(detail, {'title': 'z', 'body': 'z', 'category': 'general'}, format='json').status_code, 403)
        self.assertEqual(api.delete(detail).status_code, 403)
        self.assertEqual(Announcement.objects.count(), 1)
        self.assertEqual(Announcement.objects.get().title, 'Suryapet post')


class DashboardExpiryAndDismissTests(TestCase):
    """Dashboard card: events stay up through the day after they end, "show until"
    posts through that day; a user's × hides a post for that user only (server-side,
    so it survives refresh / re-login / other devices). The module list is unaffected."""

    def setUp(self):
        import datetime
        cache.clear()
        state = State.objects.create(name='ExState', code='EX1')
        city = City.objects.create(name='ExCity', state=state)
        self.branch_a = Branch.objects.create(branch_code='EXA', branch_name='ExBranchA', status=Branch.STATUS_ACTIVE,
                                              state=state, city=city)
        self.branch_b = Branch.objects.create(branch_code='EXB', branch_name='ExBranchB', status=Branch.STATUS_ACTIVE,
                                              state=state, city=city)
        role = make_role('ex_emp')
        self.emp = make_user('ex.a@test.com', role=role, branch='ExBranchA')
        self.emp2 = make_user('ex.b@test.com', role=role, branch='ExBranchA')
        self.other = make_user('ex.c@test.com', role=role, branch='ExBranchB')
        editor_role = make_role('ex_editor', permission_codenames=['announcements.create', 'announcements.edit'])
        self.editor = make_user('ex.ed@test.com', role=editor_role, branch='ExBranchA')
        self.nov = lambda d: datetime.date(2026, 11, d)
        self._n = 0

    def _post(self, title, **over):
        import datetime
        from django.utils import timezone
        fields = dict(title=title, body=f'{title} body', category=Announcement.CATEGORY_GENERAL,
                      visibility=Announcement.VISIBILITY_ALL)
        fields.update(over)
        a = Announcement.objects.create(**fields)
        self._n += 1
        Announcement.objects.filter(pk=a.pk).update(
            created_at=timezone.now() - datetime.timedelta(days=30) + datetime.timedelta(minutes=self._n))
        return a

    def _api(self, user):
        api = APIClient()
        _login(api, user.email)
        return api

    def _banner(self, user, today=None, api=None):
        from unittest import mock
        api = api or self._api(user)
        if today is None:
            return api.get(_BANNER).data['data'].get('title')
        with mock.patch('django.utils.timezone.localdate', return_value=today):
            return api.get(_BANNER).data['data'].get('title')

    # ── Automatic expiry ───────────────────────────────────────────────────
    def test_event_visible_day_after_end_and_hidden_from_second_day(self):
        self._post('Older general')
        self._post('Diwali', category=Announcement.CATEGORY_EVENT, event_end_date=self.nov(7))
        self.assertEqual(self._banner(self.emp, self.nov(7)), 'Diwali')
        self.assertEqual(self._banner(self.emp, self.nov(8)), 'Diwali')          # day after: still shown
        self.assertEqual(self._banner(self.emp, self.nov(9)), 'Older general')   # next eligible post

    def test_show_until_date_is_inclusive(self):
        self._post('Policy', category=Announcement.CATEGORY_POLICY, expiry_date=self.nov(10))
        self.assertEqual(self._banner(self.emp, self.nov(10)), 'Policy')
        self.assertIsNone(self._banner(self.emp, self.nov(11)))                 # nothing left → empty payload

    def test_no_dates_never_expires(self):
        self._post('Evergreen')
        self.assertEqual(self._banner(self.emp, datetime_date(2030, 1, 1)), 'Evergreen')

    def test_expired_pinned_post_skipped_for_next_eligible(self):
        self._post('Normal')
        self._post('Pinned event', category=Announcement.CATEGORY_CELEBRATION, is_pinned=True,
                   event_end_date=self.nov(1))
        self.assertEqual(self._banner(self.emp, self.nov(2)), 'Pinned event')
        self.assertEqual(self._banner(self.emp, self.nov(3)), 'Normal')

    def test_module_list_still_shows_expired_posts_with_flag(self):
        from unittest import mock
        self._post('Done event', category=Announcement.CATEGORY_EVENT, event_end_date=self.nov(1))
        self._post('Live')
        with mock.patch('django.utils.timezone.localdate', return_value=self.nov(20)):
            rows = self._api(self.emp).get(reverse('announcement-list-create')).data['data']['results']
        flags = {r['title']: (r['is_expired'], r['event_end_date'], r['expiry_date']) for r in rows}
        self.assertEqual(flags, {'Done event': (True, '2026-11-01', None), 'Live': (False, None, None)})

    # ── Per-user dismissal ─────────────────────────────────────────────────
    def test_dismiss_is_per_user_and_persists_across_logins(self):
        self._post('Older')
        newest = self._post('Newest')
        resp = self._api(self.emp).post(reverse('announcement-dismiss', kwargs={'pk': newest.pk}))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self._banner(self.emp), 'Older')        # fresh login / new client: still dismissed
        self.assertEqual(self._banner(self.emp2), 'Newest')      # other users unaffected
        self.assertEqual(self._banner(self.editor), 'Newest')
        # Idempotent
        self.assertEqual(self._api(self.emp).post(reverse('announcement-dismiss', kwargs={'pk': newest.pk})).status_code,
                         200)
        self.assertEqual(newest.dismissals.count(), 1)
        # Still listed in the module
        titles = [r['title'] for r in self._api(self.emp).get(reverse('announcement-list-create')).data['data']['results']]
        self.assertIn('Newest', titles)

    def test_dismissing_last_post_empties_card_and_new_post_reappears(self):
        only = self._post('Only one')
        api = self._api(self.emp)
        api.post(reverse('announcement-dismiss', kwargs={'pk': only.pk}))
        self.assertIsNone(self._banner(self.emp, api=api))
        self._post('Brand new')
        self.assertEqual(self._banner(self.emp, api=api), 'Brand new')

    def test_cannot_dismiss_invisible_post(self):
        hidden = self._post('Branch B', visibility=Announcement.VISIBILITY_BRANCH, target_branch=self.branch_b)
        self.assertEqual(self._api(self.emp).post(reverse('announcement-dismiss', kwargs={'pk': hidden.pk})).status_code,
                         404)
        self.assertEqual(hidden.dismissals.count(), 0)
        self.assertEqual(self._banner(self.other), 'Branch B')

    def test_dismiss_requires_login(self):
        post = self._post('Any')
        self.assertIn(APIClient().post(reverse('announcement-dismiss', kwargs={'pk': post.pk})).status_code, (401, 403))

    # ── Form validation / saving ───────────────────────────────────────────
    def test_create_saves_date_for_category_and_drops_the_other(self):
        from django.utils import timezone
        import datetime
        today = timezone.localdate()
        api = self._api(self.editor)
        url = reverse('announcement-list-create')
        resp = api.post(url, {'title': 'Fest', 'body': 'b', 'category': 'event', 'visibility': 'all',
                              'event_end_date': str(today + datetime.timedelta(days=3)),
                              'expiry_date': str(today + datetime.timedelta(days=9))}, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        a = Announcement.objects.get(title='Fest')
        self.assertEqual((a.event_end_date, a.expiry_date), (today + datetime.timedelta(days=3), None))
        resp = api.post(url, {'title': 'Rule', 'body': 'b', 'category': 'policy', 'visibility': 'all',
                              'event_end_date': str(today), 'expiry_date': str(today)}, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        a = Announcement.objects.get(title='Rule')
        self.assertEqual((a.event_end_date, a.expiry_date), (None, today))
        resp = api.post(url, {'title': 'Plain', 'body': 'b', 'category': 'general', 'visibility': 'all'}, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        a = Announcement.objects.get(title='Plain')
        self.assertEqual((a.event_end_date, a.expiry_date), (None, None))      # optional

    def test_dates_before_posting_date_rejected(self):
        from django.utils import timezone
        import datetime
        yesterday = str(timezone.localdate() - datetime.timedelta(days=1))
        api = self._api(self.editor)
        url = reverse('announcement-list-create')
        resp = api.post(url, {'title': 'X', 'body': 'b', 'category': 'event', 'visibility': 'all',
                              'event_end_date': yesterday}, format='json')
        self.assertEqual(resp.status_code, 400)
        resp = api.post(url, {'title': 'Y', 'body': 'b', 'category': 'general', 'visibility': 'all',
                              'expiry_date': yesterday}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(Announcement.objects.filter(title__in=['X', 'Y']).exists())

    def test_edit_existing_post_can_set_end_date_from_its_posting_date(self):
        # Diwali posted 30 days ago: HR can now set an end date after the posting date (even in the past).
        post = self._post('Diwali', category=Announcement.CATEGORY_EVENT, posted_by=self.editor)
        posted = post.__class__.objects.get(pk=post.pk).created_at
        from django.utils import timezone
        import datetime
        end = timezone.localtime(posted).date() + datetime.timedelta(days=1)
        detail = reverse('announcement-detail', kwargs={'pk': post.pk})
        api = self._api(self.editor)
        resp = api.put(detail, {'title': 'Diwali', 'body': 'b', 'category': 'event', 'visibility': 'all',
                                'event_end_date': str(end)}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        post.refresh_from_db()
        self.assertEqual(post.event_end_date, end)
        self.assertIsNone(self._banner(self.emp))                               # now expired on the dashboard
        too_early = str(timezone.localtime(posted).date() - datetime.timedelta(days=1))
        self.assertEqual(api.patch(detail, {'event_end_date': too_early}, format='json').status_code, 400)
        # Changing category to policy clears the event end date.
        self.assertEqual(api.patch(detail, {'category': 'policy'}, format='json').status_code, 200)
        post.refresh_from_db()
        self.assertEqual((post.category, post.event_end_date, post.expiry_date), ('policy', None, None))

    def test_employee_cannot_set_dates(self):
        post = self._post('Any')
        resp = self._api(self.emp).patch(reverse('announcement-detail', kwargs={'pk': post.pk}),
                                         {'expiry_date': '2030-01-01'}, format='json')
        self.assertEqual(resp.status_code, 403)
        post.refresh_from_db()
        self.assertIsNone(post.expiry_date)


def datetime_date(y, m, d):
    import datetime
    return datetime.date(y, m, d)
