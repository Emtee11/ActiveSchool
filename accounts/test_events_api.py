"""Regression tests for the events API.

Before the fix, GET /admin-dashboard/api/events/ returned HTTP 500 as soon as one
event existed: the serializer listed a ``description`` field that Event lacks.
"""
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from accounts.models import Event
from accounts.serializers import EventSerializer


class EventSerializerTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(username='boss', password='x')
        self.event = Event.objects.create(
            title='Open evening', start_date='2030-01-01T10:00:00Z', end_date='2030-01-01T11:00:00Z',
            created_by=self.admin,
        )

    def test_serializer_output_has_exactly_the_model_fields(self):
        data = EventSerializer(self.event).data
        self.assertEqual(set(data), {'id', 'title', 'start_date', 'end_date', 'created_by'})
        self.assertEqual(data['title'], 'Open evening')

    def test_admin_can_list_events_when_events_exist(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('admin_dashboard:api-events'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([e['title'] for e in response.json()], ['Open evening'])

    def test_admin_can_create_an_event_through_the_api(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('admin_dashboard:api-event-create'),
            {'title': 'Sports day', 'start_date': '2030-06-01T09:00:00Z', 'end_date': '2030-06-01T15:00:00Z'},
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Event.objects.get(title='Sports day').created_by, self.admin)

    def test_non_admin_cannot_list_events(self):
        student = User.objects.create(username='pupil')
        self.client.force_login(student)
        self.assertIn(self.client.get(reverse('admin_dashboard:api-events')).status_code, (302, 403))
