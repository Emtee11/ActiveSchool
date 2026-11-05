"""Unit tests for the activities models and the guarantees the database itself enforces."""
from datetime import time

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from activities.models import Activity, Enrolment, Preference

from .helpers import make_activity, make_student


class ActivityModelTests(TestCase):
    def test_free_seats_and_is_full(self):
        activity = make_activity(capacity=2)
        self.assertEqual(activity.free_seats, 2)
        self.assertFalse(activity.is_full)
        Activity.objects.filter(pk=activity.pk).update(seats_taken=2)
        activity.refresh_from_db()
        self.assertEqual(activity.free_seats, 0)
        self.assertTrue(activity.is_full)

    def test_database_refuses_overbooking(self):
        activity = make_activity(capacity=2)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Activity.objects.filter(pk=activity.pk).update(seats_taken=3)

    def test_database_refuses_zero_capacity(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_activity(capacity=0)

    def test_database_refuses_end_before_start(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_activity(start=(17, 0), end=(16, 0))

    def test_database_refuses_inverted_year_range(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_activity(min_year=11, max_year=8)

    def test_clean_rejects_end_before_start(self):
        activity = Activity(name='X', day='Monday', start_time=time(17), end_time=time(16), capacity=3)
        with self.assertRaisesMessage(ValidationError, 'end time must be after'):
            activity.clean()

    def test_clean_rejects_inverted_year_range(self):
        activity = Activity(name='X', day='Monday', start_time=time(15), end_time=time(16), capacity=3,
                            min_year=10, max_year=8)
        with self.assertRaisesMessage(ValidationError, 'minimum year'):
            activity.clean()

    def test_clean_rejects_capacity_below_places_taken(self):
        activity = make_activity(capacity=5)
        Activity.objects.filter(pk=activity.pk).update(seats_taken=4)
        activity.refresh_from_db()
        activity.capacity = 3
        with self.assertRaisesMessage(ValidationError, 'already taken'):
            activity.clean()

    def test_accepts_year_is_inclusive(self):
        activity = make_activity(min_year=8, max_year=10)
        self.assertFalse(activity.accepts_year(7))
        self.assertTrue(activity.accepts_year(8))
        self.assertTrue(activity.accepts_year(10))
        self.assertFalse(activity.accepts_year(11))

    def test_overlaps(self):
        base = make_activity(name='A', start=(15, 0), end=(16, 0))
        inside = make_activity(name='B', start=(15, 30), end=(16, 30))
        adjacent = make_activity(name='C', start=(16, 0), end=(17, 0))
        other_day = make_activity(name='D', day='Tuesday', start=(15, 0), end=(16, 0))
        self.assertTrue(base.overlaps(inside))
        self.assertTrue(inside.overlaps(base))
        self.assertFalse(base.overlaps(adjacent))  # touching is not overlapping
        self.assertFalse(base.overlaps(other_day))

    def test_str(self):
        self.assertEqual(str(make_activity(name='Chess')), 'Chess (Monday 15:30-16:30)')

    def test_waitlist_length_counts_only_waiting_students(self):
        activity = make_activity(capacity=1)
        Enrolment.objects.create(activity=activity, student=make_student('a'), status='confirmed')
        Enrolment.objects.create(activity=activity, student=make_student('b'), status='waitlisted')
        Enrolment.objects.create(activity=activity, student=make_student('c'), status='cancelled')
        self.assertEqual(activity.waitlist_length, 1)


class EnrolmentModelTests(TestCase):
    def setUp(self):
        self.activity = make_activity(capacity=5)
        self.student = make_student('learner')

    def test_one_live_enrolment_per_student_and_activity(self):
        Enrolment.objects.create(activity=self.activity, student=self.student, status='waitlisted')
        with self.assertRaises(IntegrityError), transaction.atomic():
            Enrolment.objects.create(activity=self.activity, student=self.student, status='confirmed')

    def test_cancelled_history_does_not_block_rejoining(self):
        Enrolment.objects.create(activity=self.activity, student=self.student, status='cancelled')
        Enrolment.objects.create(activity=self.activity, student=self.student, status='waitlisted')
        self.assertEqual(Enrolment.objects.filter(student=self.student).count(), 2)

    def test_waitlist_position_follows_arrival_order(self):
        rows = [
            Enrolment.objects.create(activity=self.activity, student=make_student(f'w{i}'), status='waitlisted')
            for i in range(3)
        ]
        self.assertEqual([r.waitlist_position for r in rows], [1, 2, 3])

    def test_waitlist_position_is_none_unless_waiting(self):
        confirmed = Enrolment.objects.create(activity=self.activity, student=self.student, status='confirmed')
        self.assertIsNone(confirmed.waitlist_position)

    def test_str(self):
        enrolment = Enrolment.objects.create(activity=self.activity, student=self.student, status='confirmed')
        self.assertEqual(str(enrolment), 'learner on Chess club (confirmed)')


class PreferenceModelTests(TestCase):
    def setUp(self):
        self.student = make_student('chooser')
        self.first = make_activity(name='First')
        self.second = make_activity(name='Second')

    def test_rank_must_be_unique_per_student(self):
        Preference.objects.create(student=self.student, activity=self.first, rank=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Preference.objects.create(student=self.student, activity=self.second, rank=1)

    def test_activity_can_only_be_ranked_once(self):
        Preference.objects.create(student=self.student, activity=self.first, rank=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Preference.objects.create(student=self.student, activity=self.first, rank=2)

    def test_preferences_are_ordered_by_rank(self):
        Preference.objects.create(student=self.student, activity=self.second, rank=2)
        Preference.objects.create(student=self.student, activity=self.first, rank=1)
        ranks = list(Preference.objects.filter(student=self.student).values_list('rank', flat=True))
        self.assertEqual(ranks, [1, 2])
