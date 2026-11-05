from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


class PublicViewsTests(TestCase):
    portal_url = '/public/student-portal/'

    def test_student_portal_redirects_anonymous_users_to_login(self):
        """The portal is login protected, so an anonymous visitor is redirected."""
        response = self.client.get(self.portal_url)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response['Location'].startswith('/login/'))

    def test_student_portal_loads_for_logged_in_student(self):
        User.objects.create_user(username='student', password='portal-pass-123')
        self.client.login(username='student', password='portal-pass-123')
        response = self.client.get(self.portal_url)
        self.assertEqual(response.status_code, 200)

    def test_public_classroom_api_is_open(self):
        response = self.client.get(reverse('public_views:public-api-classroom-list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])
