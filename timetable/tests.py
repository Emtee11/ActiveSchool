from datetime import time

from django.test import TestCase
from django.contrib.auth.models import User
from .models import Timetable
from classroom.models import Classroom, Block

class TimetableModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='teacher', password='12345', is_staff=True)
        self.block = Block.objects.create(name='A Block')
        self.classroom = Classroom.objects.create(name='CSE101', block=self.block)
        # Real time objects: a bare string such as '10:00' stays a string on the
        # in-memory instance, so str() would echo it back without seconds.
        self.timetable = Timetable.objects.create(
            classroom=self.classroom,
            teacher=self.user,
            day='Monday',
            start_time=time(10, 0),
            end_time=time(11, 0),
            subject_name='Math'
        )

    def test_timetable_str(self):
        self.assertEqual(str(self.timetable), 'CSE101 - Monday 10:00:00-11:00:00')

    def test_timetable_str_after_database_round_trip(self):
        """Regression: values loaded back from the database give the same text."""
        stored = Timetable.objects.get(pk=self.timetable.pk)
        self.assertEqual(stored.start_time, time(10, 0))
        self.assertEqual(str(stored), 'CSE101 - Monday 10:00:00-11:00:00')
