"""Regression tests: each one pins down a specific defect that was found and fixed."""
from io import StringIO
from types import SimpleNamespace
from unittest import mock

from django.contrib.admin.sites import AdminSite
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import RequestFactory, TestCase

from activities.admin import ActivityAdmin
from activities.models import Activity, Enrolment
from activities.services import booking

from .helpers import confirmed, make_activity, make_student


class MigrationRegressionTests(TestCase):
    def test_every_model_change_has_a_committed_migration(self):
        """The upstream .gitignore excluded migrations, so a fresh clone had no tables at all."""
        out = StringIO()
        try:
            call_command('makemigrations', '--check', '--dry-run', stdout=out)
        except SystemExit:
            self.fail(f'Models have changes with no migration:\n{out.getvalue()}')


class AdminLostUpdateTests(TestCase):
    """Saving an activity in the admin must never overwrite the live seat counter."""

    def setUp(self):
        self.model_admin = ActivityAdmin(Activity, AdminSite())
        self.request = RequestFactory().post('/')
        self.activity = make_activity(capacity=3)

    def save(self, stale, changed):
        with mock.patch.object(self.model_admin, 'message_user') as message:
            self.model_admin.save_model(self.request, stale, SimpleNamespace(changed_data=changed), change=True)
        return message

    def test_a_stale_form_does_not_reset_the_counter(self):
        stale = Activity.objects.get(pk=self.activity.pk)       # staff open the edit form...
        booking.book(make_student('a'), self.activity.pk)       # ...a student books meanwhile...
        stale.name = 'Renamed'
        self.save(stale, ['name'])                              # ...and staff press save.

        fresh = Activity.objects.get(pk=self.activity.pk)
        self.assertEqual(fresh.name, 'Renamed')
        self.assertEqual(fresh.seats_taken, 1)
        self.assertEqual(booking.audit_seats(), [])

    def test_capacity_cannot_be_lowered_below_taken_places_by_a_stale_form(self):
        stale = Activity.objects.get(pk=self.activity.pk)
        for name in ('a', 'b', 'c'):
            booking.book(make_student(name), self.activity.pk)
        stale.capacity = 2
        message = self.save(stale, ['capacity'])

        self.assertEqual(Activity.objects.get(pk=self.activity.pk).capacity, 3)
        self.assertIn('Capacity not changed', message.call_args[0][1])

    def test_raising_capacity_in_the_admin_lets_waiting_students_in(self):
        for name in ('a', 'b', 'c', 'd'):
            booking.book(make_student(name), self.activity.pk)  # capacity 3: one waits
        activity = Activity.objects.get(pk=self.activity.pk)
        activity.capacity = 4
        message = self.save(activity, ['capacity'])

        self.assertEqual(confirmed(self.activity).count(), 4)
        self.assertIn('1 waiting student(s) promoted', message.call_args[0][1])

    def test_creating_an_activity_still_works(self):
        new = Activity(name='New', day='Friday', start_time='15:00', end_time='16:00', capacity=5)
        self.model_admin.save_model(self.request, new, SimpleNamespace(changed_data=[]), change=False)
        self.assertTrue(Activity.objects.filter(name='New').exists())


class SignalRegressionTests(TestCase):
    """accounts.signals is imported only for its side effect; a lint clean-up must not remove it."""

    def test_new_users_get_the_right_profile(self):
        student = User.objects.create(username='s')
        teacher = User.objects.create(username='t', is_staff=True)
        self.assertTrue(hasattr(student, 'studentprofile'))
        self.assertTrue(hasattr(teacher, 'teacherprofile'))
        self.assertFalse(hasattr(student, 'teacherprofile'))


class SeatCounterRegressionTests(TestCase):
    def test_counter_matches_confirmed_places_after_a_busy_sequence(self):
        activity = make_activity(capacity=2)
        students = [make_student(f's{i}') for i in range(6)]
        placed = [booking.book(s, activity.pk) for s in students]
        booking.cancel(placed[0].pk)
        booking.cancel(placed[3].pk)  # a waiting student leaving must not touch the counter
        booking.cancel(placed[1].pk)
        self.assertEqual(Activity.objects.get(pk=activity.pk).seats_taken, 2)
        self.assertEqual(confirmed(activity).count(), 2)
        self.assertEqual(Enrolment.objects.filter(status='waitlisted', activity=activity).count(), 1)
        self.assertEqual(booking.audit_seats(), [])
