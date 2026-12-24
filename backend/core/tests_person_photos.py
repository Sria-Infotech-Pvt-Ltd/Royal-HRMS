from django.test import RequestFactory, TestCase

from apps.accounts.models import User
from core.person_photos import photo_url_of, photo_urls_for


class PersonPhotosTests(TestCase):
    def setUp(self):
        self.with_photo = User.objects.create_user(email='photo.one@example.com', password='x-Pass-12345', full_name='Photo One')
        User.objects.filter(pk=self.with_photo.pk).update(profile_photo='profile_photos/one.png')
        self.with_photo.refresh_from_db()
        self.without_photo = User.objects.create_user(email='photo.two@example.com', password='x-Pass-12345', full_name='Photo Two')

    def test_bulk_lookup_lists_only_people_who_have_a_photo(self):
        links = photo_urls_for([self.with_photo.pk, self.without_photo.pk, None])
        self.assertEqual(set(links), {self.with_photo.pk})
        self.assertIn('one.png', links[self.with_photo.pk])

    def test_bulk_lookup_is_one_query(self):
        with self.assertNumQueries(1):
            photo_urls_for([self.with_photo.pk, self.without_photo.pk])

    def test_empty_input_does_no_query(self):
        with self.assertNumQueries(0):
            self.assertEqual(photo_urls_for([]), {})

    def test_link_is_absolute_when_a_request_is_given(self):
        request = RequestFactory().get('/', HTTP_HOST='testserver')
        self.assertTrue(photo_urls_for([self.with_photo.pk], request)[self.with_photo.pk].startswith('http'))

    def test_single_user_helper(self):
        self.assertIn('one.png', photo_url_of(self.with_photo))
        self.assertIsNone(photo_url_of(self.without_photo))
        self.assertIsNone(photo_url_of(None))
