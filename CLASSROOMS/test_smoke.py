"""System smoke test: every GET page of the site must survive for every user role.

Pages are discovered from the URLconf, so a page added later is covered
automatically. The database holds a record of every kind because some crashes only
appear when data exists (an empty table hid a serializer error in the upstream code).
"""
from datetime import date, time

from django.contrib.auth.models import User
from django.test import Client, TestCase

from accounts.models import Event
from activities.models import Activity, Enrolment, Preference
from booking.models import Booking
from classroom.models import Block, Classroom
from scripts.smoke_pages import crashes, crawl, url_paths
from timetable.models import Timetable


class SiteSmokeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student = User.objects.create(username='smoke_student')
        cls.teacher = User.objects.create(username='smoke_teacher', is_staff=True)
        cls.admin = User.objects.create(username='smoke_admin', is_staff=True, is_superuser=True)
        cls.student.studentprofile.year_group = 9
        cls.student.studentprofile.save()
        room = Classroom.objects.create(name='Smoke room', block=Block.objects.create(name='Smoke'), capacity=30)
        Timetable.objects.create(classroom=room, teacher=cls.teacher, day='Monday',
                                 start_time=time(9), end_time=time(10), subject_name='Smoke')
        Booking.objects.create(user=cls.student, classroom=room, date=date.today(),
                               start_time=time(11), end_time=time(12))
        Event.objects.create(title='Smoke', start_date='2030-01-01T10:00:00Z',
                             end_date='2030-01-01T11:00:00Z', created_by=cls.admin)
        activity = Activity.objects.create(name='Smoke club', day='Monday', start_time=time(15),
                                           end_time=time(16), capacity=1, classroom=room)
        Enrolment.objects.create(activity=activity, student=cls.student, status='waitlisted')
        Preference.objects.create(student=cls.student, activity=activity, rank=1)

    def clients(self):
        result = {}
        for role, user in (('student', self.student), ('teacher', self.teacher), ('admin', self.admin)):
            client = Client(raise_request_exception=False)
            client.force_login(user)
            result[role] = client
        return result

    def test_no_page_crashes_for_any_role(self):
        rows = crawl(self.clients())
        self.assertGreater(len(rows), 150)  # the crawl really covered the site
        self.assertEqual(crashes(rows), [])

    def test_the_new_activity_pages_are_part_of_the_crawl(self):
        paths = set(url_paths())
        for expected in ('/activities/', '/activities/mine/', '/activities/manage/',
                         '/activities/api/availability/', '/booking/create/'):
            self.assertIn(expected, paths)
